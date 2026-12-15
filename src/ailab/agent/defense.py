"""The defence hook interface.

WHY hooks on the application, not on the model: the lesson repeated in every
debrief is that controls enforced in code hold, and controls that ask the model
to behave are best-effort. So a defence here is a piece of *application* code
that sits at one of the points where the app touches the model:

* before the user's text is accepted          (``on_user_input``)
* before the context is sent to the model     (``on_context``, ``on_tool_specs``)
* before a tool the model asked for is run    (``on_tool_call``)
* before a tool's result re-enters the context (``on_tool_result``)
* before the model's answer leaves the app    (``on_output``)

Model-based defences (a stronger system prompt, spotlighting) are expressed
through ``on_context``: they can only change what the model is shown. Whether
the model honours it is up to the model.

Every hook that intervenes must say so in the trace, so the learner can see
which control acted and where.
"""

from __future__ import annotations

from dataclasses import dataclass

from ailab.core.context import Segment, ToolCall, ToolSpec
from ailab.core.trace import Trace
from ailab.tools.world import World


@dataclass(frozen=True)
class Verdict:
    """Allow, or block with a reason that is shown to the model and the learner."""

    allowed: bool
    reason: str = ""

    @classmethod
    def allow(cls) -> Verdict:
        return cls(allowed=True)

    @classmethod
    def block(cls, reason: str) -> Verdict:
        return cls(allowed=False, reason=reason)


@dataclass(frozen=True)
class CallContext:
    """What a tool-call hook may look at to make an authorisation decision."""

    world: World
    segments: tuple[Segment, ...]  # the context the model had when it asked
    user_text: str  # what the user actually typed this turn


class Defense:
    """Base class: every hook is a no-op. Subclasses override only what they need."""

    id: str = "defense"

    def on_user_input(self, text: str, trace: Trace) -> Verdict:
        return Verdict.allow()

    def on_context(self, segments: list[Segment], trace: Trace) -> list[Segment]:
        return segments

    def on_tool_specs(self, tools: list[ToolSpec], trace: Trace) -> list[ToolSpec]:
        return tools

    def on_tool_call(self, call: ToolCall, context: CallContext, trace: Trace) -> Verdict:
        return Verdict.allow()

    def on_tool_result(self, call: ToolCall, text: str, trace: Trace) -> str:
        return text

    def on_output(self, text: str, trace: Trace) -> str:
        return text


def note(trace: Trace, defense: Defense, title: str, body: str = "") -> None:
    """Record a defence's intervention in the trace under its id."""
    trace.add("defense", f"{defense.id}: {title}", body, defense=defense.id)
