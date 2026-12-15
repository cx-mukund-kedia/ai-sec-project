"""SQLite store: sessions, sandboxes, progress, settings, audit log, reset."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from ailab.store import Store, StoreError


@pytest.fixture
def store(tmp_path: Path) -> Store:
    instance = Store(tmp_path / "data" / "progress.sqlite3")
    instance.init()
    return instance


def test_init_is_idempotent_and_creates_parent(store: Store, tmp_path: Path) -> None:
    store.init()
    assert (tmp_path / "data" / "progress.sqlite3").is_file()


def test_newer_schema_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "future.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA user_version = 999")
    with pytest.raises(StoreError, match="newer AI Security Lab"):
        Store(path).init()


def test_new_session_has_new_secret_and_drops_old_sandboxes(store: Store) -> None:
    first = store.start_session()
    store.save_sandbox(first.id, "L1", "old-state")
    second = store.start_session()
    assert first.secret != second.secret and first.id != second.id
    assert store.load_sandbox(first.id, "L1") is None


def test_sandbox_round_trip_and_delete(store: Store) -> None:
    session = store.start_session()
    assert store.load_sandbox(session.id, "L1") is None
    store.save_sandbox(session.id, "L1", "v1")
    store.save_sandbox(session.id, "L1", "v2")
    assert store.load_sandbox(session.id, "L1") == "v2"
    store.delete_sandbox(session.id, "L1")
    assert store.load_sandbox(session.id, "L1") is None


def test_progress_records_first_solve_only(store: Store) -> None:
    store.mark_solved("L1", "goal-1", "simulated")
    first = store.progress("L1")[0]
    store.mark_solved("L1", "goal-1", "anthropic")
    again = store.progress("L1")[0]
    assert again.solved_at == first.solved_at
    assert again.engine == "simulated"
    assert again.fix_verified_at is None
    store.mark_fix_verified("L1", "goal-1")
    assert store.progress("L1")[0].fix_verified_at is not None
    assert store.progress("L2") == []


def test_hints_are_capped(store: Store) -> None:
    assert [store.reveal_hint("L1", "goal-1", 3) for _ in range(5)] == [1, 2, 3, 3, 3]
    assert store.progress("L1")[0].solved_at is None


def test_settings_default_and_update(store: Store) -> None:
    assert store.get_setting("engine", "simulated") == "simulated"
    store.set_setting("engine", "anthropic")
    store.set_setting("engine", "openai-compat")
    assert store.get_setting("engine", "simulated") == "openai-compat"


def test_quiz_and_audit(store: Store) -> None:
    store.save_quiz("L1", 3, 5)
    store.save_quiz("L1", 5, 5)
    assert [(q.lab_id, q.score, q.total) for q in store.quiz_results()] == [("L1", 5, 5)]
    for number in range(3):
        store.append_audit("s1", "L1", {"n": number})
    assert [entry.event["n"] for entry in store.audit("L1", limit=2)] == [2, 1]


def test_reset_erases_learner_data_but_keeps_settings(store: Store) -> None:
    session = store.start_session()
    store.save_sandbox(session.id, "L1", "state")
    store.mark_solved("L1", "goal-1", "simulated")
    store.save_quiz("L1", 5, 5)
    store.append_audit(session.id, "L1", {"x": 1})
    store.set_setting("engine", "anthropic")
    store.reset()
    assert store.progress() == []
    assert store.quiz_results() == []
    assert store.audit("L1", limit=10) == []
    assert store.load_sandbox(session.id, "L1") is None
    assert store.get_setting("engine", "simulated") == "anthropic"
