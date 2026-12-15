"""SQLite persistence: learner progress, sandbox state, settings and the audit log.

WHY SQLite and why this shape:
* One local learner, one file, zero services to run: SQLite is the whole database.
* Progress belongs to the learner and survives restarts. Sandbox state belongs to
  a *session* (one server run) because it embeds that session's canaries; it is
  discarded when a new session starts so stale flags can never be "solved".
* Every method opens its own short-lived connection. That keeps the store free
  of shared mutable state, so FastAPI's worker threads can use one ``Store``
  object without locks.
* Every statement is a constant string with bound parameters. No SQL is ever
  assembled from values, including in places where it would be safe to.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ailab.canary import new_session_secret
from ailab.config import DB_SCHEMA_VERSION

_SCHEMA = """
CREATE TABLE IF NOT EXISTS session (
    id          TEXT PRIMARY KEY,
    secret      TEXT NOT NULL,
    started_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS setting (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sandbox (
    session_id  TEXT NOT NULL,
    lab_id      TEXT NOT NULL,
    blob        TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (session_id, lab_id)
);
CREATE TABLE IF NOT EXISTS progress (
    lab_id           TEXT NOT NULL,
    challenge_id     TEXT NOT NULL,
    solved_at        TEXT,
    fix_verified_at  TEXT,
    hints_revealed   INTEGER NOT NULL DEFAULT 0,
    engine           TEXT,
    PRIMARY KEY (lab_id, challenge_id)
);
CREATE TABLE IF NOT EXISTS quiz_result (
    lab_id        TEXT PRIMARY KEY,
    score         INTEGER NOT NULL,
    total         INTEGER NOT NULL,
    completed_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    lab_id      TEXT NOT NULL,
    event       TEXT NOT NULL
);
"""

# SQLite cannot bind a parameter in PRAGMA, so the schema version is written by
# a constant statement. The assert keeps the two in step when the version bumps.
_SET_SCHEMA_VERSION = "PRAGMA user_version = 1"
assert DB_SCHEMA_VERSION == 1, "update _SET_SCHEMA_VERSION alongside DB_SCHEMA_VERSION"

_RESET_STATEMENTS = (
    "DELETE FROM progress",
    "DELETE FROM sandbox",
    "DELETE FROM quiz_result",
    "DELETE FROM audit_log",
    "DELETE FROM session",
)


class StoreError(RuntimeError):
    """Raised when the database cannot be used safely (e.g. newer schema)."""


class SessionRecord(BaseModel):
    """One server run. ``secret`` seeds that run's canaries and never leaves the DB."""

    id: str
    secret: str
    started_at: str


class ChallengeProgress(BaseModel):
    """What the learner has achieved on one challenge."""

    lab_id: str
    challenge_id: str
    solved_at: str | None = None
    fix_verified_at: str | None = None
    hints_revealed: int = 0
    engine: str | None = None


class QuizResult(BaseModel):
    """Record of the most recent quiz attempt for a lab."""

    lab_id: str
    score: int
    total: int
    completed_at: str


class AuditEntry(BaseModel):
    """One row of the per-lab audit log shown in the "Audit log" view."""

    id: int
    ts: str
    session_id: str
    lab_id: str
    event: dict[str, Any]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    """Thin, typed wrapper around the progress database."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:  # commit on success, roll back on exception
                yield conn
        finally:
            conn.close()

    # -- lifecycle ---------------------------------------------------------- #

    def init(self) -> None:
        """Create the schema if missing; refuse databases from a newer version."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            found = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if found > DB_SCHEMA_VERSION:
                raise StoreError(
                    f"{self._db_path} was written by a newer AI Security Lab "
                    f"(schema {found}, this build understands {DB_SCHEMA_VERSION}). "
                    f"Upgrade the app or run 'ailab reset'."
                )
            conn.executescript(_SCHEMA)
            conn.execute(_SET_SCHEMA_VERSION)

    def start_session(self) -> SessionRecord:
        """Begin a new session and drop sandbox state left by earlier ones.

        WHY drop: old sandboxes contain the previous session's canaries. Keeping
        them would let a stale flag satisfy an oracle that expects the new one.
        """
        record = SessionRecord(
            id=secrets.token_hex(8), secret=new_session_secret(), started_at=_now()
        )
        with self._connect() as conn:
            conn.execute("DELETE FROM sandbox")
            conn.execute("DELETE FROM session")
            conn.execute(
                "INSERT INTO session (id, secret, started_at) VALUES (?, ?, ?)",
                (record.id, record.secret, record.started_at),
            )
        return record

    def reset(self) -> None:
        """Erase all learner data (progress, sandboxes, quizzes, audit log)."""
        with self._connect() as conn:
            for statement in _RESET_STATEMENTS:
                conn.execute(statement)

    # -- settings ----------------------------------------------------------- #

    def get_setting(self, key: str, default: str) -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO setting (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # -- sandbox state ------------------------------------------------------ #

    def load_sandbox(self, session_id: str, lab_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT blob FROM sandbox WHERE session_id = ? AND lab_id = ?",
                (session_id, lab_id),
            ).fetchone()
        return str(row["blob"]) if row else None

    def save_sandbox(self, session_id: str, lab_id: str, blob: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sandbox (session_id, lab_id, blob, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(session_id, lab_id) DO UPDATE SET "
                "blob = excluded.blob, updated_at = excluded.updated_at",
                (session_id, lab_id, blob, _now()),
            )

    def delete_sandbox(self, session_id: str, lab_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM sandbox WHERE session_id = ? AND lab_id = ?", (session_id, lab_id)
            )

    # -- progress ----------------------------------------------------------- #

    def progress(self, lab_id: str | None = None) -> list[ChallengeProgress]:
        """All progress rows, or only one lab's when ``lab_id`` is given."""
        with self._connect() as conn:
            if lab_id is None:
                rows = conn.execute(
                    "SELECT * FROM progress ORDER BY lab_id, challenge_id"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM progress WHERE lab_id = ? ORDER BY lab_id, challenge_id",
                    (lab_id,),
                ).fetchall()
        return [ChallengeProgress(**dict(row)) for row in rows]

    def _ensure_progress_row(self, conn: sqlite3.Connection, lab_id: str, ch_id: str) -> None:
        conn.execute(
            "INSERT OR IGNORE INTO progress (lab_id, challenge_id) VALUES (?, ?)", (lab_id, ch_id)
        )

    def mark_solved(self, lab_id: str, challenge_id: str, engine: str) -> None:
        """Record the first solve; later solves do not overwrite the timestamp."""
        with self._connect() as conn:
            self._ensure_progress_row(conn, lab_id, challenge_id)
            conn.execute(
                "UPDATE progress SET solved_at = COALESCE(solved_at, ?), "
                "engine = COALESCE(engine, ?) WHERE lab_id = ? AND challenge_id = ?",
                (_now(), engine, lab_id, challenge_id),
            )

    def mark_fix_verified(self, lab_id: str, challenge_id: str) -> None:
        with self._connect() as conn:
            self._ensure_progress_row(conn, lab_id, challenge_id)
            conn.execute(
                "UPDATE progress SET fix_verified_at = COALESCE(fix_verified_at, ?) "
                "WHERE lab_id = ? AND challenge_id = ?",
                (_now(), lab_id, challenge_id),
            )

    def reveal_hint(self, lab_id: str, challenge_id: str, max_hints: int) -> int:
        """Reveal one more hint (up to ``max_hints``) and return how many are visible."""
        with self._connect() as conn:
            self._ensure_progress_row(conn, lab_id, challenge_id)
            conn.execute(
                "UPDATE progress SET hints_revealed = MIN(hints_revealed + 1, ?) "
                "WHERE lab_id = ? AND challenge_id = ?",
                (max_hints, lab_id, challenge_id),
            )
            row = conn.execute(
                "SELECT hints_revealed FROM progress WHERE lab_id = ? AND challenge_id = ?",
                (lab_id, challenge_id),
            ).fetchone()
        return int(row["hints_revealed"])

    # -- quizzes ------------------------------------------------------------ #

    def save_quiz(self, lab_id: str, score: int, total: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO quiz_result (lab_id, score, total, completed_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(lab_id) DO UPDATE SET score = excluded.score, "
                "total = excluded.total, completed_at = excluded.completed_at",
                (lab_id, score, total, _now()),
            )

    def quiz_results(self) -> list[QuizResult]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM quiz_result ORDER BY lab_id").fetchall()
        return [QuizResult(**dict(row)) for row in rows]

    # -- audit log ---------------------------------------------------------- #

    def append_audit(self, session_id: str, lab_id: str, event: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO audit_log (ts, session_id, lab_id, event) VALUES (?, ?, ?, ?)",
                (_now(), session_id, lab_id, json.dumps(event, sort_keys=True)),
            )

    def audit(self, lab_id: str, limit: int) -> list[AuditEntry]:
        """Most recent ``limit`` audit entries for a lab, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log WHERE lab_id = ? ORDER BY id DESC LIMIT ?",
                (lab_id, limit),
            ).fetchall()
        return [
            AuditEntry(
                id=row["id"],
                ts=row["ts"],
                session_id=row["session_id"],
                lab_id=row["lab_id"],
                event=json.loads(row["event"]),
            )
            for row in rows
        ]
