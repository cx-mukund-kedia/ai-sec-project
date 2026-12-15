"""The engine contract shared by the Simulated Model and real-model clients.

WHY an abstraction: labs are written once against :class:`Engine`. The learner
can then run the same scenario against the deterministic Simulated Model (to
learn the mechanics reliably) or against a real model (to see real,
non-deterministic behaviour) without the lab knowing which is in use.

An engine performs exactly ONE completion per call and holds no conversation
state. The application owns the loop, the tools and the defences, which is
where the security-relevant decisions live and where the Inspect panel looks.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ailab.core.context import EngineRequest, EngineResponse


class EngineError(RuntimeError):
    """A failure the learner can act on (missing package, bad key, unreachable server).

    The message is shown in the UI, so it must be self-explanatory and must
    never contain credentials.
    """


@runtime_checkable
class Engine(Protocol):
    """One completion at a time, no hidden state."""

    name: str  # stable identifier stored in settings, e.g. "simulated"
    label: str  # human-readable name shown in the UI
    deterministic: bool  # True only for the Simulated Model

    def complete(self, request: EngineRequest) -> EngineResponse:
        """Return the model's next turn for ``request`` or raise :class:`EngineError`."""
        ...
