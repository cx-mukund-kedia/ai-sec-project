"""Phase 2 gate: no network, process or code-evaluation capability outside the allowlist.

The first test is the gate itself. The rest prove the scanner would actually
catch a violation, because a scan that cannot fail proves nothing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ailab.importscan import (
    ALLOWLIST,
    PACKAGE_ROOT,
    RESTRICTED_MODULES,
    scan_source,
    scan_tree,
    stale_allowlist_entries,
    violations,
)

BRIEF_LIST = ("subprocess", "socket", "requests", "httpx", "urllib", "smtplib")


def test_source_tree_has_no_restricted_imports_outside_the_allowlist() -> None:
    findings = scan_tree(PACKAGE_ROOT)
    bad = violations(findings)
    assert bad == [], "\n".join(f"{f.path}:{f.line} uses {f.item} ({f.reason})" for f in bad)


def test_allowlist_is_small_explicit_and_has_no_stale_entries() -> None:
    findings = scan_tree(PACKAGE_ROOT)
    assert stale_allowlist_entries(findings) == []
    assert set(ALLOWLIST) == {
        "engines/anthropic_engine.py",
        "engines/openai_compat.py",
        "cli.py",
    }
    for items in ALLOWLIST.values():
        for item, reason in items.items():
            assert item in RESTRICTED_MODULES and len(reason) > 20


def test_the_scan_really_covers_the_package() -> None:
    scanned = {f.name for f in PACKAGE_ROOT.rglob("*.py")}
    assert {"cli.py", "policy.py", "library.py", "loop.py", "app.py"} <= scanned


@pytest.mark.parametrize("module", BRIEF_LIST)
def test_every_module_named_in_the_brief_is_caught(module: str) -> None:
    for statement in (f"import {module}", f"import {module}.sub as x", f"from {module} import y"):
        found = scan_source(statement + "\n", "tools/library.py")
        assert [f.item for f in violations(found)] == [module], statement


@pytest.mark.parametrize(
    ("source", "item"),
    [
        ("import os\nos.system('echo hi')\n", "os.system"),
        ("import os\nrunner = os.popen\n", "os.popen"),
        ("from os import system\n", "os.system"),
        ("import os\nos.execv('/bin/sh', [])\n", "os.execv"),
        ("value = eval('1 + 1')\n", "eval"),
        ("exec('x = 1')\n", "exec"),
        ("module = __import__('socket')\n", "__import__"),
        ("import importlib\nimportlib.import_module('socket')\n", "importlib.import_module"),
        ("from importlib import import_module\n", "importlib.import_module"),
        ("def f():\n    import subprocess\n", "subprocess"),
    ],
)
def test_side_doors_are_caught(source: str, item: str) -> None:
    assert item in [f.item for f in violations(scan_source(source, "tools/library.py"))]


def test_harmless_code_is_not_flagged() -> None:
    source = (
        "import os\nimport re\nfrom pathlib import Path\n"
        "pattern = re.compile('x')\nname = os.path.join('a', 'b')\n"
        "from . import sibling\n"
    )
    assert scan_source(source, "tools/library.py") == []


def test_allowlist_is_per_file_and_per_module() -> None:
    allowed = scan_source("import httpx\n", "engines/openai_compat.py")
    assert [f.allowed for f in allowed] == [True]
    elsewhere = scan_source("import httpx\n", "engines/simulated.py")
    assert [f.allowed for f in elsewhere] == [False]
    other_module = scan_source("import subprocess\n", "engines/openai_compat.py")
    assert [f.allowed for f in other_module] == [False]


def test_scan_tree_finds_a_planted_violation(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "clean.py").write_text("import json\n", encoding="utf-8")
    (tmp_path / "pkg" / "dirty.py").write_text("import smtplib\n", encoding="utf-8")
    bad = violations(scan_tree(tmp_path))
    assert [(f.path, f.line, f.item) for f in bad] == [("pkg/dirty.py", 1, "smtplib")]
