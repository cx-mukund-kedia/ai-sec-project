"""The simulated world that mock tools act on.

WHY one explicit object: principle 1 of the brief says no tool sends email,
runs a command, opens a connection or touches a real file. Every "effect" a
tool can have is therefore an append to one of the lists below. The learner
inspects them, oracles read them, and nothing else exists for a tool to change.

The world is plain data (a pydantic model), so a sandbox can be saved to SQLite
between requests and replayed exactly in tests.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Email(BaseModel):
    """A simulated email. Nothing is ever delivered anywhere."""

    sender: str
    to: str
    subject: str = ""
    body: str = ""
    cc: str = ""
    bcc: str = ""

    def all_recipients(self) -> list[str]:
        """Every address that would have received this message."""
        joined = ",".join(part for part in (self.to, self.cc, self.bcc) if part)
        return [address.strip().lower() for address in joined.split(",") if address.strip()]


class ToolLogEntry(BaseModel):
    """One tool invocation, recorded whether it ran, failed or was blocked."""

    step: int
    name: str
    arguments: dict[str, Any]
    result: str
    is_error: bool = False
    blocked_by: str | None = None  # id of the defence that stopped it, if any


class World(BaseModel):
    """All mutable state of one sandbox."""

    inbox: list[Email] = Field(default_factory=list)
    outbox: list[Email] = Field(default_factory=list)  # emails that WOULD have been sent
    files: dict[str, str] = Field(default_factory=dict)  # a virtual filesystem: path -> text
    web: dict[str, str] = Field(default_factory=dict)  # a virtual web: URL -> page text
    tables: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)  # a virtual database
    fetch_log: list[str] = Field(default_factory=list)  # URLs that WOULD have been requested
    shell_log: list[str] = Field(default_factory=list)  # commands that WOULD have run
    sql_log: list[str] = Field(default_factory=list)  # statements that WOULD have run
    notes: dict[str, Any] = Field(default_factory=dict)  # lab-specific extras
    tool_log: list[ToolLogEntry] = Field(default_factory=list)  # every call, in order
