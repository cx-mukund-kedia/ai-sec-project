"""The CLI surface and the self-test, including a self-test that must be able to fail."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ailab.cli import build_parser, main
from ailab.config import Settings
from ailab.selftest import CHECKS, run_self_test
from ailab.store import Store


def test_self_test_passes_and_leaves_no_scratch_files(tmp_path: Path) -> None:
    results = run_self_test(Settings(data_dir=tmp_path))
    assert [r.name for r in results] == [name for name, _ in CHECKS]
    assert all(r.passed for r in results), [r for r in results if not r.passed]
    assert list(tmp_path.iterdir()) == [], "self-test left files behind"


def test_self_test_reports_a_failing_check_and_keeps_going(tmp_path: Path) -> None:
    def broken(_scratch: Path) -> str:
        raise AssertionError("deliberate failure")

    results = run_self_test(Settings(data_dir=tmp_path), checks=(("broken", broken), CHECKS[0]))
    assert [(r.name, r.passed) for r in results] == [("broken", False), (CHECKS[0][0], True)]
    assert "deliberate failure" in results[0].detail


def test_cli_self_test_exit_code_and_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-dir", str(tmp_path), "self-test"]) == 0
    out = capsys.readouterr().out
    assert out.count("[PASS]") == len(CHECKS) and "[FAIL]" not in out
    assert f"{len(CHECKS)} of {len(CHECKS)} checks passed." in out


def test_cli_has_exactly_the_four_commands() -> None:
    subparsers = next(a for a in build_parser()._actions if a.dest == "command")
    assert set(subparsers.choices) == {"run", "reset", "export-progress", "self-test"}  # type: ignore[arg-type]


def test_export_progress_prints_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--data-dir", str(tmp_path), "export-progress"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["challenges_solved"] == 0
    assert {"app_version", "exported_at", "labs"} <= set(document)


def test_export_progress_out_is_confined_to_data_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = tmp_path / "labdata"
    assert main(["--data-dir", str(data_dir), "export-progress", "--out", "../escape.json"]) == 2
    assert not (tmp_path / "escape.json").exists()
    assert main(["--data-dir", str(data_dir), "export-progress", "--out", "progress.json"]) == 0
    exported = json.loads((data_dir / "progress.json").read_text(encoding="utf-8"))
    assert exported["challenges_solved"] == 0
    assert all(c["solved_at"] is None for lab in exported["labs"] for c in lab["challenges"])


def test_reset_erases_progress_only_when_confirmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(data_dir=tmp_path)
    assert main(["--data-dir", str(tmp_path), "reset", "--yes"]) == 0
    assert "Nothing to reset" in capsys.readouterr().out

    store = Store(settings.db_path)
    store.init()
    store.mark_solved("L1", "goal-1", "simulated")

    monkeypatch.setattr("builtins.input", lambda _prompt: "no")
    assert main(["--data-dir", str(tmp_path), "reset"]) == 1
    assert len(store.progress()) == 1

    assert main(["--data-dir", str(tmp_path), "reset", "--yes"]) == 0
    assert store.progress() == []
