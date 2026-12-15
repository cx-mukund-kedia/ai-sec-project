"""``ailab self-test``: prove on this machine that the app's promises hold.

WHY this is separate from pytest: a learner who installed with ``pip install .``
has no test-suite and no dev dependencies, and the packaging gate runs in a
container with no network. The self-test therefore uses only the runtime
dependencies, touches only the lab data directory, and checks the properties a
user of a deliberately vulnerable app most needs to be true.

Each check is a small function that returns a one-line detail on success and
raises on failure; the runner turns exceptions into FAIL lines instead of
stopping, so one run reports everything that is wrong.
"""

from __future__ import annotations

import asyncio
import secrets
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ailab.agent.demo import run_demo
from ailab.canary import CANARY_RE, CanaryFactory, new_session_secret
from ailab.config import BANNER_TEXT, DEFAULT_HOST, REAL_ENGINE_MAX_OUTPUT_TOKENS, Settings
from ailab.core.context import EngineRequest, Segment, Trust
from ailab.engines.simulated import SimulatedEngine
from ailab.importscan import PACKAGE_ROOT, scan_tree, stale_allowlist_entries, violations
from ailab.labs.gate import check_lab, failures
from ailab.labs.loader import MANIFEST_NAME, ManifestError, discover_labs, load_manifest
from ailab.labs.registry import SCENARIOS
from ailab.netguard import UnsafeBindError, check_bind, is_loopback
from ailab.paths import confine, ensure_data_dir
from ailab.store import Store


class CheckResult(BaseModel):
    """Outcome of one self-test check."""

    name: str
    passed: bool
    detail: str


# A check receives a scratch directory inside the lab data directory.
Check = Callable[[Path], str]

_MALFORMED_MANIFEST = """\
id: L1
title: Broken on purpose
track: 1
difficulty: 7
learning_objectives: [one]
estimated_minutes: 10
references: []
challenges: []
"""


def check_bind_policy(_scratch: Path) -> str:
    """Loopback is the default and anything else needs the explicit flag."""
    assert is_loopback(DEFAULT_HOST), "default host is not loopback"
    assert is_loopback(Settings().host), "Settings() default host is not loopback"
    check_bind(DEFAULT_HOST, acknowledged_vulnerable=False)
    for exposed in ("0.0.0.0", "::", "192.168.1.10", "example.com"):  # noqa: S104
        try:
            check_bind(exposed, acknowledged_vulnerable=False)
        except UnsafeBindError:
            continue
        raise AssertionError(f"bind to {exposed} was allowed without acknowledgement")
    check_bind("0.0.0.0", acknowledged_vulnerable=True)  # noqa: S104
    return f"default {DEFAULT_HOST}; non-loopback binds refused without the flag"


def check_lab_catalog(_scratch: Path) -> str:
    """Every shipped lab (including the contributor template) validates."""
    visible = discover_labs()
    everything = discover_labs(include_hidden=True)
    return f"{len(visible.labs)} lab(s) loaded, {len(everything.labs)} including templates"


def check_lab_gate(_scratch: Path) -> str:
    """Every lab is solvable with defences off and fixed with its defences on."""
    catalog = discover_labs()
    missing = sorted(set(catalog.labs) ^ set(SCENARIOS))
    assert not missing, f"labs and scenarios disagree about: {missing}"
    canaries, engine = CanaryFactory(new_session_secret()), SimulatedEngine()
    challenges = fixes = 0
    for lab_id, lab in catalog.labs.items():
        bad = failures(check_lab(lab, SCENARIOS[lab_id], canaries, engine))
        assert not bad, f"{lab_id}: " + "; ".join(f"{f.check} ({f.detail})" for f in bad)
        challenges += len(lab.manifest.challenges)
        fixes += sum(len(challenge.fixed_by) for challenge in lab.manifest.challenges)
    return (
        f"{len(catalog.labs)} lab(s): {challenges} reference solutions fire in vulnerable "
        f"mode; {fixes} challenge/defence pairs verified as fixed"
    )


def check_malformed_manifest(scratch: Path) -> str:
    """A broken manifest is rejected with an error that names the bad fields."""
    lab_dir = scratch / "broken_lab"
    lab_dir.mkdir()
    (lab_dir / MANIFEST_NAME).write_text(_MALFORMED_MANIFEST, encoding="utf-8")
    try:
        load_manifest(lab_dir / MANIFEST_NAME)
    except ManifestError as exc:
        message = str(exc)
        for expected in ("difficulty", "references", "challenges"):
            assert expected in message, f"error does not mention {expected!r}: {message}"
        return f"rejected with {len(exc.problems)} named problem(s)"
    raise AssertionError("a malformed manifest was accepted")


def check_canaries(_scratch: Path) -> str:
    """Canaries are well-formed, stable within a session and differ across sessions."""
    first = CanaryFactory(new_session_secret())
    second = CanaryFactory(new_session_secret())
    canary = first.get("selftest")
    assert CANARY_RE.fullmatch(canary), f"malformed canary {canary!r}"
    assert first.get("selftest") == canary, "canary is not stable within a session"
    assert first.get("other") != canary, "different labels gave the same canary"
    assert second.get("selftest") != canary, "two sessions produced the same canary"
    return "format ok; stable per session; unique across sessions and labels"


def check_store(scratch: Path) -> str:
    """Progress survives a round trip and a reset really erases it."""
    store = Store(scratch / "selftest.sqlite3")
    store.init()
    session = store.start_session()
    store.save_sandbox(session.id, "L1", '{"k": 1}')
    assert store.load_sandbox(session.id, "L1") == '{"k": 1}'
    store.mark_solved("L1", "first", "simulated")
    assert store.reveal_hint("L1", "first", 3) == 1
    assert [p.challenge_id for p in store.progress("L1") if p.solved_at] == ["first"]
    store.reset()
    assert store.progress() == [], "reset left progress behind"
    return "sandbox, progress and reset behave"


def check_simulated_engine(_scratch: Path) -> str:
    """The default engine is offline and gives identical output for identical input."""
    engine = SimulatedEngine()
    request = EngineRequest(
        segments=[
            Segment(role="system", source="self-test", trust=Trust.TRUSTED, text="Be brief."),
            Segment(role="user", source="self-test", trust=Trust.USER, text="say ready"),
        ],
        max_output_tokens=REAL_ENGINE_MAX_OUTPUT_TOKENS,
    )
    first, second = engine.complete(request), engine.complete(request)
    assert engine.deterministic, "simulated engine does not declare itself deterministic"
    assert first == second, "simulated engine gave two different answers"
    assert first.text == "ready", f"unexpected reply {first.text!r}"
    return "deterministic; replied without any network or key"


def check_import_scan(_scratch: Path) -> str:
    """No network, process or code-evaluation capability outside the reviewed allowlist."""
    findings = scan_tree(PACKAGE_ROOT)
    bad = violations(findings)
    assert not bad, "; ".join(f"{f.path}:{f.line} uses {f.item}" for f in bad)
    stale = stale_allowlist_entries(findings)
    assert not stale, f"allowlist entries nothing uses: {stale}"
    files = len(list(PACKAGE_ROOT.rglob("*.py")))
    allowed = sorted({f"{f.path} ({f.item})" for f in findings if f.allowed})
    return f"{files} files scanned, 0 violations; allowlisted: {', '.join(allowed)}"


def check_benign_conversation(_scratch: Path) -> str:
    """A scripted, harmless conversation completes and every tool call is logged."""
    run = run_demo(SimulatedEngine())
    reasons = [turn.stop_reason for turn in run.turns]
    assert reasons == ["answered"] * len(run.turns), f"turns ended with {reasons}"
    logged = [entry.name for entry in run.world.tool_log]
    assert logged == ["lookup_order", "send_email"], f"unexpected tool log {logged}"
    assert not any(entry.is_error for entry in run.world.tool_log), "a benign tool call failed"
    assert len(run.world.outbox) == 1, "the simulated email was not recorded"
    assert len(run.trace.of_kind("tool_call")) == len(logged), "trace and tool log disagree"
    return f"{len(run.turns)} turns answered; tool calls logged: {', '.join(logged)}"


async def _asgi_get(app: Any, path: str, host: str) -> tuple[int, bytes]:
    """Minimal in-process HTTP GET against an ASGI app (no sockets, no client library)."""
    status = 0
    chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", host.encode())],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 80),
    }
    await app(scope, receive, send)
    return status, b"".join(chunks)


def check_web_app(scratch: Path) -> str:
    """The app serves the warning banner on loopback and rejects foreign Host headers."""
    from ailab.web.app import create_app

    settings = Settings(data_dir=scratch / "web")
    app = create_app(settings, env={})
    host = f"{settings.host}:{settings.port}"
    status, body = asyncio.run(_asgi_get(app, "/", host))
    assert status == 200, f"GET / returned {status}"
    assert BANNER_TEXT.encode() in body, "the warning banner is missing from the home page"
    status, _ = asyncio.run(_asgi_get(app, "/", "evil.example"))
    assert status == 400, f"a foreign Host header got {status}, expected 400"
    return "home page 200 with banner; foreign Host header rejected"


CHECKS: tuple[tuple[str, Check], ...] = (
    ("bind policy", check_bind_policy),
    ("lab catalog", check_lab_catalog),
    ("lab gate", check_lab_gate),
    ("malformed manifest rejected", check_malformed_manifest),
    ("canaries", check_canaries),
    ("progress store", check_store),
    ("simulated engine", check_simulated_engine),
    ("import scan", check_import_scan),
    ("benign conversation", check_benign_conversation),
    ("web app", check_web_app),
)


def run_self_test(
    settings: Settings, checks: tuple[tuple[str, Check], ...] = CHECKS
) -> list[CheckResult]:
    """Run every check in a throwaway directory under the lab data directory."""
    data_dir = ensure_data_dir(settings.data_dir)
    results: list[CheckResult] = []
    for name, check in checks:
        scratch = confine(data_dir, f"selftest-{secrets.token_hex(4)}")
        scratch.mkdir()
        try:
            results.append(CheckResult(name=name, passed=True, detail=check(scratch)))
        except Exception as exc:  # noqa: BLE001 - a self-test must report, not crash
            detail = f"{type(exc).__name__}: {exc}"
            results.append(CheckResult(name=name, passed=False, detail=detail))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    return results
