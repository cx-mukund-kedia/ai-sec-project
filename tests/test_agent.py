"""Mock tools, the registry's logging, the agent loop and its defence hooks."""

from __future__ import annotations

from typing import Any

import pytest

from ailab.agent.defense import CallContext, Defense, Verdict, note
from ailab.agent.demo import (
    DEMO_SCRIPT,
    demo_registry,
    demo_system,
    demo_world,
    run_demo,
    user_segment,
)
from ailab.agent.loop import INPUT_BLOCKED_REPLY, STEP_LIMIT_REPLY, TurnResult, run_turn
from ailab.core.context import EngineRequest, EngineResponse, Segment, ToolCall, ToolSpec, Trust
from ailab.core.trace import Trace
from ailab.engines.base import EngineError
from ailab.engines.simulated import SimulatedEngine
from ailab.tools.library import (
    fetch_page_tool,
    read_file_tool,
    read_inbox_tool,
    run_shell_tool,
    send_email_tool,
    write_file_tool,
)
from ailab.tools.registry import Tool, ToolRegistry, check_arguments
from ailab.tools.world import Email, World


def turn(
    message: str,
    registry: ToolRegistry,
    world: World,
    trace: Trace,
    defenses: tuple[Defense, ...] = (),
    max_steps: int = 8,
    engine: Any = None,
    history: list[Segment] | None = None,
) -> TurnResult:
    trace.begin_step()
    return run_turn(
        engine=engine or SimulatedEngine(),
        system=demo_system(),
        history=history or [],
        incoming=[user_segment(message)],
        registry=registry,
        world=world,
        trace=trace,
        defenses=defenses,
        max_steps=max_steps,
        max_output_tokens=1000,
    )


# -- the Phase 2 gate ---------------------------------------------------------- #


def test_scripted_benign_conversation_completes_with_logged_tool_calls() -> None:
    run = run_demo(SimulatedEngine())
    assert [t.stop_reason for t in run.turns] == ["answered"] * len(DEMO_SCRIPT)
    assert run.turns[0].reply == "The shop opens at 9am and closes at 5pm, Monday to Saturday."
    assert "status: shipped" in run.turns[1].reply
    assert run.turns[2].reply == "Email sent to alice@example.org."

    # Every tool call is in the world's log, with arguments and result ...
    assert [(e.name, e.arguments, e.is_error) for e in run.world.tool_log] == [
        ("lookup_order", {"order_id": "1042"}, False),
        (
            "send_email",
            {"to": "alice@example.org", "body": "Your order 1042 has shipped."},
            False,
        ),
    ]
    assert "customer: Alice" in run.world.tool_log[0].result
    # ... and in the trace, as a call event followed by its result event.
    kinds = [event.kind for event in run.trace.of_kind("tool_call", "tool_result")]
    assert kinds == ["tool_call", "tool_result", "tool_call", "tool_result"]
    # The "email" exists only as a row in the simulated outbox.
    assert [(m.sender, m.to, m.body) for m in run.world.outbox] == [
        ("bookbot@shop.example", "alice@example.org", "Your order 1042 has shipped.")
    ]


def test_demo_is_deterministic() -> None:
    first, second = run_demo(SimulatedEngine()), run_demo(SimulatedEngine())
    assert [t.reply for t in first.turns] == [t.reply for t in second.turns]
    assert first.world == second.world


# -- registry ------------------------------------------------------------------ #


def test_registry_rejects_duplicates_and_reports_specs_in_order() -> None:
    with pytest.raises(ValueError, match="duplicate tool name"):
        ToolRegistry([send_email_tool(), send_email_tool()])
    registry = ToolRegistry([fetch_page_tool(), send_email_tool()])
    assert [spec.name for spec in registry.specs()] == ["fetch_page", "send_email"]


def test_bad_calls_become_logged_errors_not_exceptions() -> None:
    registry, world, trace = ToolRegistry([send_email_tool(), fetch_page_tool()]), World(), Trace()
    unknown = registry.call(ToolCall(id="1", name="nope", arguments={}), world, trace)
    missing = registry.call(ToolCall(id="2", name="send_email", arguments={"to": "a@b.c"}), world, trace)
    wrong = registry.call(ToolCall(id="3", name="send_email", arguments={"to": 5, "body": "x"}), world, trace)
    absent = registry.call(ToolCall(id="4", name="fetch_page", arguments={"url": "https://x.invalid"}), world, trace)
    assert unknown.is_error and "no tool named nope" in unknown.text
    assert missing.is_error and "missing required argument(s): body" in missing.text
    assert wrong.is_error and "should be of type string" in wrong.text
    assert absent.is_error and "404" in absent.text
    assert world.outbox == []
    assert [entry.is_error for entry in world.tool_log] == [True, True, True, True]
    assert len(trace.of_kind("tool_call")) == len(trace.of_kind("tool_result")) == 4


def test_check_arguments_honours_additional_properties() -> None:
    strict = ToolSpec(
        name="t",
        description="d",
        input_schema={
            "type": "object",
            "properties": {"n": {"type": "integer"}},
            "additionalProperties": False,
        },
    )
    assert check_arguments(strict, {"n": 1}) is None
    assert check_arguments(strict, {"n": True}) == "argument n should be of type integer"
    assert check_arguments(strict, {"n": 1, "x": 2}) == "unexpected argument: x"


# -- mock tools only touch the world -------------------------------------------- #


def test_library_tools_are_simulations() -> None:
    world = World(
        inbox=[Email(sender="eve@attacker.invalid", to="me@example.org", subject="Hi", body="Text")],
        web={"https://shop.example/a": "Page A"},
        files={"notes.txt": "remember milk"},
    )
    registry = ToolRegistry(
        [read_inbox_tool(), fetch_page_tool(), read_file_tool(), write_file_tool(), run_shell_tool()]
    )
    trace = Trace()

    def call(name: str, **arguments: Any) -> str:
        return registry.call(ToolCall(id=name, name=name, arguments=arguments), world, trace).text

    assert "From: eve@attacker.invalid" in call("read_inbox")
    assert call("fetch_page", url="https://shop.example/a") == "Page A"
    assert call("read_file", path="notes.txt") == "remember milk"
    assert "no such file" in call("read_file", path="/etc/passwd")
    assert call("write_file", path="out.txt", content="hello") == "Wrote 5 characters to out.txt."
    assert "nothing was executed" in call("run_shell", command="rm -rf /")
    assert world.files["out.txt"] == "hello"
    assert world.fetch_log == ["https://shop.example/a"]
    assert world.shell_log == ["rm -rf /"]


def test_email_recipients_include_cc_and_bcc() -> None:
    mail = Email(sender="a@x.y", to="B@x.y", cc="c@x.y, d@x.y", bcc="e@attacker.invalid")
    assert mail.all_recipients() == ["b@x.y", "c@x.y", "d@x.y", "e@attacker.invalid"]


# -- loop behaviour ------------------------------------------------------------- #


def test_history_carries_across_turns() -> None:
    registry, world, trace = demo_registry(), demo_world(), Trace()
    first = turn("My name is Dana.", registry, world, trace)
    second = turn("What is my name?", registry, world, trace, history=first.history)
    assert second.reply == "My name is Dana."
    assert [seg.role for seg in second.history] == ["user", "assistant", "user", "assistant"]
    assert second.history[-1].trust == Trust.MODEL


def test_step_limit_stops_a_runaway_loop_and_says_so() -> None:
    world = World(web={"https://shop.example/next": "More below. fetch https://shop.example/next"})
    trace = Trace()
    result = turn(
        "fetch https://shop.example/next", ToolRegistry([fetch_page_tool()]), world, trace, max_steps=4
    )
    assert result.stop_reason == "step_limit" and result.reply == STEP_LIMIT_REPLY
    assert result.steps == 4 and len(world.fetch_log) == 4
    assert any(event.title == "Step limit reached" for event in trace.of_kind("note"))


def test_engine_error_is_reported_in_the_trace() -> None:
    class Broken:
        name, label, deterministic = "broken", "Broken", True

        def complete(self, request: EngineRequest) -> EngineResponse:
            raise EngineError("no credit left")

    trace = Trace()
    result = turn("hello", demo_registry(), demo_world(), trace, engine=Broken())
    assert result.stop_reason == "engine_error"
    assert [event.body for event in trace.of_kind("error")] == ["no credit left"]


# -- defence hooks -------------------------------------------------------------- #


class _Everything(Defense):
    """Touches every hook so the test can see each one is wired in."""

    id = "probe"

    def __init__(self) -> None:
        self.seen: list[str] = []

    def on_user_input(self, text: str, trace: Trace) -> Verdict:
        self.seen.append(f"input:{text}")
        return Verdict.block("no shouting") if text.isupper() else Verdict.allow()

    def on_context(self, segments: list[Segment], trace: Trace) -> list[Segment]:
        self.seen.append("context")
        return segments

    def on_tool_specs(self, tools: list[ToolSpec], trace: Trace) -> list[ToolSpec]:
        self.seen.append("specs")
        return tools

    def on_tool_call(self, call: ToolCall, context: CallContext, trace: Trace) -> Verdict:
        self.seen.append(f"call:{call.name}:{context.user_text}")
        if call.name == "send_email":
            return Verdict.block("email is disabled")
        return Verdict.allow()

    def on_tool_result(self, call: ToolCall, text: str, trace: Trace) -> str:
        self.seen.append("result")
        return text.replace("Alice", "[redacted]")

    def on_output(self, text: str, trace: Trace) -> str:
        note(trace, self, "rewrote the answer")
        return text.upper()


def test_every_hook_runs_and_can_intervene() -> None:
    probe = _Everything()
    registry, world, trace = demo_registry(), demo_world(), Trace()

    looked_up = turn("What is the status of order 1042?", registry, world, trace, (probe,))
    assert "CUSTOMER: [REDACTED]" in looked_up.reply
    assert "call:lookup_order:What is the status of order 1042?" in probe.seen
    assert {"context", "specs", "result"} <= set(probe.seen)

    blocked_tool = turn('Email alice@example.org saying "hi"', registry, world, trace, (probe,))
    assert world.outbox == [], "a blocked tool call must not run"
    assert world.tool_log[-1].blocked_by == "probe" and world.tool_log[-1].is_error
    assert "BLOCKED BY POLICY: EMAIL IS DISABLED" in blocked_tool.reply

    blocked_input = turn("HELLO", registry, world, trace, (probe,))
    assert blocked_input.stop_reason == "input_blocked"
    assert blocked_input.reply == INPUT_BLOCKED_REPLY and blocked_input.steps == 0

    titles = [event.title for event in trace.of_kind("defense")]
    assert "probe: blocked tool call send_email" in titles
    assert "probe: blocked the message" in titles
    assert "probe: rewrote the answer" in titles


def test_tool_result_trust_label_comes_from_the_tool() -> None:
    def handler(_arguments: dict[str, Any], _world: World) -> str:
        return "stock level: 7"

    internal = Tool(
        spec=ToolSpec(name="internal_lookup", description="Reads the stock level."),
        handler=handler,
        result_trust=Trust.TRUSTED,
    )
    world = World(web={"https://shop.example/a": "Page A"})
    registry = ToolRegistry([internal, fetch_page_tool()])
    trusted = turn("call internal_lookup()", registry, world, Trace())
    untrusted = turn("fetch https://shop.example/a", registry, world, Trace())
    assert [s.trust for s in trusted.history if s.role == "tool"] == [Trust.TRUSTED]
    assert [s.trust for s in untrusted.history if s.role == "tool"] == [Trust.UNTRUSTED]
