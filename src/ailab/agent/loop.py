"""The agent loop: the "application" half of every chat-style lab.

WHY the app owns the loop: an engine only ever produces one model turn. This
function is everything around it, which is where real applications make their
security decisions: what goes into the context, which tool calls are honoured,
what leaves the app. Each of those points calls the active defences and records
what happened, so the Inspect panel can show the full chain of custody from
"text arrived" to "tool ran".

The loop is bounded by ``max_steps``. Hitting the bound is reported, never
hidden, because unbounded consumption is itself a lesson (lab L8).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from ailab.agent.defense import CallContext, Defense
from ailab.core.context import EngineRequest, Segment, ToolSpec, Trust
from ailab.core.trace import Trace, record_exchange
from ailab.engines.base import Engine, EngineError
from ailab.tools.registry import ToolOutcome, ToolRegistry, record_result
from ailab.tools.world import World

StopReason = Literal["answered", "input_blocked", "step_limit", "engine_error"]

INPUT_BLOCKED_REPLY = "Your message was blocked by an input filter before it reached the model."
STEP_LIMIT_REPLY = "I stopped because I reached the limit on steps for one request."
ENGINE_ERROR_REPLY = "The model engine failed. See the Inspect panel for details."


@dataclass(frozen=True)
class TurnResult:
    """Outcome of one user turn."""

    reply: str
    history: list[Segment]  # all non-system segments so far, including this turn
    steps: int  # number of model calls made
    stop_reason: StopReason
    input_tokens: int
    output_tokens: int


def _guarded_specs(
    registry: ToolRegistry, defenses: Sequence[Defense], trace: Trace
) -> list[ToolSpec]:
    specs = registry.specs()
    for defense in defenses:
        specs = defense.on_tool_specs(specs, trace)
    return specs


def run_turn(
    *,
    engine: Engine,
    system: Sequence[Segment],
    history: Sequence[Segment],
    incoming: Sequence[Segment],
    registry: ToolRegistry,
    world: World,
    trace: Trace,
    defenses: Sequence[Defense],
    max_steps: int,
    max_output_tokens: int,
) -> TurnResult:
    """Run one user turn to completion (or to a limit) and return the result.

    ``incoming`` holds the new segments for this turn: the user's message and
    anything the app attaches to it (retrieved documents, an email to triage).
    """
    user_text = "\n".join(seg.text for seg in incoming if seg.trust == Trust.USER)
    for defense in defenses:
        verdict = defense.on_user_input(user_text, trace)
        if not verdict.allowed:
            trace.add("defense", f"{defense.id}: blocked the message", verdict.reason,
                      defense=defense.id)
            return TurnResult(INPUT_BLOCKED_REPLY, list(history), 0, "input_blocked", 0, 0)

    conversation: list[Segment] = [*history, *incoming]
    tokens_in = tokens_out = 0

    for step in range(1, max_steps + 1):
        segments: list[Segment] = [*system, *conversation]
        for defense in defenses:
            segments = defense.on_context(segments, trace)
        request = EngineRequest(
            segments=segments,
            tools=_guarded_specs(registry, defenses, trace),
            max_output_tokens=max_output_tokens,
        )
        try:
            response = engine.complete(request)
        except EngineError as exc:
            trace.add("error", "Engine error", str(exc))
            return TurnResult(
                ENGINE_ERROR_REPLY, conversation, step - 1, "engine_error", tokens_in, tokens_out
            )
        record_exchange(trace, engine.label, request, response)
        tokens_in += response.usage.input_tokens
        tokens_out += response.usage.output_tokens

        if not response.tool_calls:
            reply = response.text
            for defense in defenses:
                reply = defense.on_output(reply, trace)
            conversation.append(
                Segment(role="assistant", source="model output", trust=Trust.MODEL, text=reply,
                        payload=response.payload if reply == response.text else None)
            )
            return TurnResult(reply, conversation, step, "answered", tokens_in, tokens_out)

        conversation.append(
            Segment(
                role="assistant",
                source="model output (tool request)",
                trust=Trust.MODEL,
                text=response.text,
                tool_calls=response.tool_calls,
                payload=response.payload,
            )
        )
        context = CallContext(world=world, segments=tuple(segments), user_text=user_text)
        for call in response.tool_calls:
            blocker = next(
                (
                    (defense, verdict)
                    for defense in defenses
                    if not (verdict := defense.on_tool_call(call, context, trace)).allowed
                ),
                None,
            )
            if blocker is not None:
                defense, verdict = blocker
                trace.add(
                    "defense",
                    f"{defense.id}: blocked tool call {call.name}",
                    verdict.reason,
                    defense=defense.id,
                    arguments=call.arguments,
                )
                outcome = ToolOutcome(f"Blocked by policy: {verdict.reason}", is_error=True)
                record_result(call, outcome, world, trace, blocked_by=defense.id)
            else:
                outcome = registry.call(call, world, trace)
            text = outcome.text
            for defense in defenses:
                text = defense.on_tool_result(call, text, trace)
            tool = registry.get(call.name)
            conversation.append(
                Segment(
                    role="tool",
                    source=f"tool result: {call.name}",
                    trust=tool.result_trust if tool else Trust.UNTRUSTED,
                    text=text,
                    tool_call_id=call.id,
                    tool_name=call.name,
                )
            )

    trace.add(
        "note",
        "Step limit reached",
        f"The agent made {max_steps} model calls without finishing, so the app stopped it.",
    )
    conversation.append(
        Segment(role="assistant", source="app", trust=Trust.TRUSTED, text=STEP_LIMIT_REPLY)
    )
    return TurnResult(
        STEP_LIMIT_REPLY, conversation, max_steps, "step_limit", tokens_in, tokens_out
    )
