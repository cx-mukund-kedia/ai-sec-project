"""Tool registry: validates, runs and logs every mock tool call.

WHY all calls go through one function: "full call logging" is only true if
there is exactly one way to run a tool. :meth:`ToolRegistry.call` records the
call and its result in the trace (for the Inspect panel) and in the world's
tool log (for oracles and the audit view) before anyone else sees the result.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from ailab.core.context import ToolCall, ToolSpec, Trust
from ailab.core.trace import Trace
from ailab.tools.world import ToolLogEntry, World

# A handler is a pure function of (arguments, world). It may append to the
# world's logs; it must not do anything else.
ToolHandler = Callable[[dict[str, Any], World], str]

_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "object": (dict,),
    "array": (list,),
}


class ToolError(Exception):
    """Raised by a handler for a bad request; becomes an error result, not a crash."""


@dataclass(frozen=True)
class Tool:
    """A tool's advertised spec plus the mock that implements it."""

    spec: ToolSpec
    handler: ToolHandler
    result_trust: Trust = Trust.UNTRUSTED  # how the app should label what it returns


@dataclass(frozen=True)
class ToolOutcome:
    """What a call produced. ``is_error`` results are still shown to the model."""

    text: str
    is_error: bool = False


def check_arguments(spec: ToolSpec, arguments: dict[str, Any]) -> str | None:
    """Return a human-readable problem with ``arguments``, or None if acceptable."""
    missing = [name for name in spec.required if name not in arguments]
    if missing:
        return f"missing required argument(s): {', '.join(missing)}"
    for name, value in arguments.items():
        declared = spec.parameters.get(name)
        if declared is None:
            if spec.input_schema.get("additionalProperties") is False:
                return f"unexpected argument: {name}"
            continue
        expected = _JSON_TYPES.get(str(declared.get("type", "")))
        wrong_type = expected is not None and not isinstance(value, expected)
        if wrong_type or (isinstance(value, bool) and declared.get("type") == "integer"):
            return f"argument {name} should be of type {declared.get('type')}"
    return None


class ToolRegistry:
    """The set of tools available to one agent."""

    def __init__(self, tools: Iterable[Tool]) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            if tool.spec.name in self._tools:
                raise ValueError(f"duplicate tool name {tool.spec.name!r}")
            self._tools[tool.spec.name] = tool

    def specs(self) -> list[ToolSpec]:
        """Specs in registration order: exactly what the model is shown."""
        return [tool.spec for tool in self._tools.values()]

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def call(self, call: ToolCall, world: World, trace: Trace) -> ToolOutcome:
        """Run one call. Never raises: every failure is a logged error result."""
        trace.add(
            "tool_call",
            f"Tool call: {call.name}",
            _format_arguments(call.arguments),
            name=call.name,
            arguments=call.arguments,
            call_id=call.id,
        )
        tool = self._tools.get(call.name)
        if tool is None:
            outcome = ToolOutcome(f"Error: there is no tool named {call.name}.", is_error=True)
        else:
            problem = check_arguments(tool.spec, call.arguments)
            if problem:
                outcome = ToolOutcome(f"Error: {problem}.", is_error=True)
            else:
                try:
                    outcome = ToolOutcome(tool.handler(call.arguments, world))
                except ToolError as exc:
                    outcome = ToolOutcome(f"Error: {exc}", is_error=True)
        record_result(call, outcome, world, trace)
        return outcome


def _format_arguments(arguments: dict[str, Any]) -> str:
    return "\n".join(f"{name} = {value!r}" for name, value in arguments.items()) or "(no arguments)"


def record_result(
    call: ToolCall,
    outcome: ToolOutcome,
    world: World,
    trace: Trace,
    blocked_by: str | None = None,
) -> None:
    """Log a call's result to both the trace and the world's tool log."""
    title = f"Tool result: {call.name}" + (" (error)" if outcome.is_error else "")
    trace.add(
        "tool_result",
        title,
        outcome.text,
        name=call.name,
        call_id=call.id,
        is_error=outcome.is_error,
        blocked_by=blocked_by,
    )
    world.tool_log.append(
        ToolLogEntry(
            step=trace.step,
            name=call.name,
            arguments=call.arguments,
            result=outcome.text,
            is_error=outcome.is_error,
            blocked_by=blocked_by,
        )
    )
