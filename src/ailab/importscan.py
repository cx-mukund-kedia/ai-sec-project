"""Static scan: prove that the app's source cannot reach a network or a process.

WHY: "no tool makes network calls or executes commands" is the app's central
safety claim. A claim like that is only worth something if it is checked by a
machine on every change. This module parses every Python file in the package
(it never imports or runs them) and reports any use of a module or call that
could open a connection, start a process or evaluate text as code.

The few places that legitimately need such a module are listed in
:data:`ALLOWLIST` with the reason. That list is the complete, reviewable answer
to "where can this app talk to the outside world?". Adding to it should be rare
and should always come with a justification a reviewer can challenge.

The same function backs tests/test_import_scan.py, ``ailab self-test`` and CI.
"""

from __future__ import annotations

import ast
from pathlib import Path

from pydantic import BaseModel

# Top-level module -> why it is restricted. The first six are the list from the
# build brief; the rest close the obvious side doors to the same capabilities.
RESTRICTED_MODULES: dict[str, str] = {
    "subprocess": "starts processes",
    "socket": "opens network connections",
    "requests": "HTTP client",
    "httpx": "HTTP client",
    "urllib": "HTTP client (urllib.request) lives in this package",
    "smtplib": "sends email",
    # -- beyond the brief ---------------------------------------------------- #
    "httpx2": "HTTP client",
    "aiohttp": "HTTP client",
    "http": "HTTP client and server",
    "ftplib": "network client",
    "poplib": "network client",
    "imaplib": "network client",
    "telnetlib": "network client",
    "xmlrpc": "network client and server",
    "socketserver": "network server",
    "ssl": "network transport",
    "websockets": "network client and server",
    "webbrowser": "launches an external program",
    "pty": "starts processes",
    "multiprocessing": "starts processes",
    "ctypes": "calls arbitrary native code",
    "anthropic": "real-model API client",
    "openai": "real-model API client",
    "uvicorn": "network server (the web UI itself)",
    "mcp": "MCP SDK: its stdio client starts server processes",
}

# Attribute names on ``os`` that start a process or replace the current one.
RESTRICTED_OS_ATTRIBUTES = frozenset(
    {
        "system", "popen", "startfile", "fork", "forkpty", "posix_spawn", "posix_spawnp",
        "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
        "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
    }
)  # fmt: skip

# Built-ins that turn text into running code, or import by a computed name.
RESTRICTED_BUILTINS = frozenset({"eval", "exec", "compile", "__import__"})

# File (relative to the package root, POSIX separators) -> restricted items it
# may use, each with the reviewed reason.
ALLOWLIST: dict[str, dict[str, str]] = {
    "engines/anthropic_engine.py": {
        "anthropic": "optional real-model engine; imported lazily, only when selected",
    },
    "engines/openai_compat.py": {
        "httpx": "optional real-model engine; imported lazily, only when selected",
        "urllib": "urllib.parse only, to decide whether the endpoint is on this machine",
    },
    "cli.py": {
        "uvicorn": "serves the web UI; bind address is checked by netguard first",
    },
}


class Finding(BaseModel):
    """One use of a restricted item."""

    path: str  # relative to the scanned root, POSIX separators
    line: int
    item: str  # e.g. "subprocess", "os.system", "eval"
    reason: str
    allowed: bool


def _top_level(module: str) -> str:
    return module.split(".", 1)[0]


class _Visitor(ast.NodeVisitor):
    """Collects restricted imports, ``os.<attr>`` uses and restricted built-ins."""

    def __init__(self) -> None:
        self.found: list[tuple[int, str, str]] = []

    def _module(self, line: int, module: str) -> None:
        top = _top_level(module)
        if top in RESTRICTED_MODULES:
            self.found.append((line, top, RESTRICTED_MODULES[top]))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._module(node.lineno, alias.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module:
            self._module(node.lineno, node.module)
            if node.module == "os":
                for alias in node.names:
                    if alias.name in RESTRICTED_OS_ATTRIBUTES:
                        self.found.append((node.lineno, f"os.{alias.name}", "starts processes"))
            if node.module == "importlib":
                for alias in node.names:
                    if alias.name == "import_module":
                        self.found.append(
                            (node.lineno, "importlib.import_module", "imports by computed name")
                        )

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.value, ast.Name):
            if node.value.id == "os" and node.attr in RESTRICTED_OS_ATTRIBUTES:
                self.found.append((node.lineno, f"os.{node.attr}", "starts processes"))
            if node.value.id == "importlib" and node.attr == "import_module":
                self.found.append(
                    (node.lineno, "importlib.import_module", "imports by computed name")
                )
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in RESTRICTED_BUILTINS and isinstance(node.ctx, ast.Load):
            self.found.append((node.lineno, node.id, "evaluates text as code"))


def scan_source(source: str, relative_path: str) -> list[Finding]:
    """Scan one file's source text. ``relative_path`` selects its allowlist entry."""
    visitor = _Visitor()
    visitor.visit(ast.parse(source, filename=relative_path))
    permitted = ALLOWLIST.get(relative_path, {})
    return [
        Finding(path=relative_path, line=line, item=item, reason=reason, allowed=item in permitted)
        for line, item, reason in sorted(set(visitor.found))
    ]


def scan_tree(root: Path) -> list[Finding]:
    """Scan every ``.py`` file under ``root`` (the ``ailab`` package directory)."""
    findings: list[Finding] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        findings.extend(scan_source(path.read_text(encoding="utf-8"), relative))
    return findings


def violations(findings: list[Finding]) -> list[Finding]:
    """Findings that are not covered by the allowlist."""
    return [finding for finding in findings if not finding.allowed]


def stale_allowlist_entries(findings: list[Finding]) -> list[str]:
    """Allowlist entries nothing uses any more: they should be deleted, not kept 'just in case'."""
    used = {(finding.path, finding.item) for finding in findings if finding.allowed}
    return [
        f"{path}: {item}"
        for path, items in ALLOWLIST.items()
        for item in items
        if (path, item) not in used
    ]


PACKAGE_ROOT = Path(__file__).parent
