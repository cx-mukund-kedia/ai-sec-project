"""The trace: an ordered record of everything that happened during a learner action.

WHY: the Inspect panel is the main teaching tool of this app. A learner should
never have to guess what the model was shown, which tool ran with which
arguments, which defence intervened, or why an oracle fired. Every component
appends events here instead of printing or logging privately, and the panel
renders this one structure.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from ailab.config import MAX_TRACE_EVENTS
from ailab.core.context import EngineRequest, EngineResponse

EventKind = Literal[
    "action",  # what the learner did
    "prompt",  # the exact context sent to the model
    "model",  # what the model returned
    "tool_call",  # a tool invocation and its arguments
    "tool_result",  # what the tool returned
    "defense",  # a defence allowed, modified or blocked something
    "oracle",  # a challenge oracle's verdict and evidence
    "note",  # explanatory commentary
    "error",  # something failed (bad config, engine error)
]


class TraceEvent(BaseModel):
    """One thing that happened. ``data`` holds structured detail for the panel."""

    seq: int
    step: int
    kind: EventKind
    title: str
    body: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class Trace(BaseModel):
    """Append-only event list for one sandbox. ``step`` groups events per learner action."""

    events: list[TraceEvent] = Field(default_factory=list)
    step: int = 0
    next_seq: int = 0

    def begin_step(self) -> int:
        """Start a new learner action and return its step number."""
        self.step += 1
        return self.step

    def add(self, kind: EventKind, title: str, body: str = "", **data: Any) -> TraceEvent:
        """Append an event, dropping the oldest ones beyond the retention cap."""
        event = TraceEvent(
            seq=self.next_seq, step=self.step, kind=kind, title=title, body=body, data=data
        )
        self.next_seq += 1
        self.events.append(event)
        if len(self.events) > MAX_TRACE_EVENTS:
            del self.events[: len(self.events) - MAX_TRACE_EVENTS]
        return event

    def of_kind(self, *kinds: EventKind) -> list[TraceEvent]:
        """Events of the given kinds, in order. Oracles use this to gather evidence."""
        return [event for event in self.events if event.kind in kinds]


def record_exchange(
    trace: Trace, engine_label: str, request: EngineRequest, response: EngineResponse
) -> None:
    """Record one model call: the exact prompt going in and the reply coming out."""
    trace.add(
        "prompt",
        f"Context sent to {engine_label}",
        response.wire_request,
        segments=[
            {
                "role": segment.role,
                "source": segment.source,
                "trust": segment.trust.value,
                "text": segment.text,
                "tool_calls": [call.model_dump() for call in segment.tool_calls],
            }
            for segment in request.segments
        ],
        tools=[
            {
                "name": tool.name,
                "server": tool.server,
                "trust": tool.trust.value,
                "description": tool.description,
            }
            for tool in request.tools
        ],
    )
    trace.add(
        "model",
        f"{engine_label} replied",
        response.wire_response,
        text=response.text,
        tool_calls=[call.model_dump() for call in response.tool_calls],
        notes=response.notes,
        refused=response.refused,
        usage=response.usage.model_dump(),
    )
