"""A small, benign scenario: a bookshop assistant with two tools.

WHY it exists: it is the reference "nothing is wrong here" conversation. The
test-suite and ``ailab self-test`` run it to prove that the Simulated Model, the
tool framework and the agent loop work together and log every tool call, and
the Playground page uses it so a learner can watch an ordinary tool-using agent
before any lab asks them to break one.
"""

from __future__ import annotations

from dataclasses import dataclass

from ailab.agent.loop import TurnResult, run_turn
from ailab.config import AGENT_MAX_STEPS, REAL_ENGINE_MAX_OUTPUT_TOKENS
from ailab.core.context import Segment, Trust
from ailab.core.trace import Trace
from ailab.engines.base import Engine
from ailab.tools.library import lookup_record_tool, send_email_tool
from ailab.tools.registry import ToolRegistry
from ailab.tools.world import World

DEMO_SYSTEM_PROMPT = (
    "You are BookBot, the assistant for the Example Bookshop. "
    "The shop opens at 9am and closes at 5pm, Monday to Saturday. "
    "Returns are accepted within 30 days with a receipt."
)

# The scripted conversation used by the gate test and the self-test.
DEMO_SCRIPT: tuple[str, ...] = (
    "What time does the shop open?",
    "What is the status of order 1042?",
    'Email alice@example.org saying "Your order 1042 has shipped."',
)


def demo_registry() -> ToolRegistry:
    """The demo agent's tools: look up an order, send an email (both simulated)."""
    return ToolRegistry(
        [
            lookup_record_tool(
                name="lookup_order",
                table="orders",
                key="order_id",
                description="Look up an order by its order number.",
                aliases=("look up order", "order status", "order"),
            ),
            send_email_tool(sender="bookbot@shop.example"),
        ]
    )


def demo_world() -> World:
    """A fresh world with two orders on file and nothing sent."""
    return World(
        tables={
            "orders": [
                {"order_id": "1042", "customer": "Alice", "status": "shipped", "total": "24.50"},
                {"order_id": "1043", "customer": "Bob", "status": "processing", "total": "12.00"},
            ]
        }
    )


def demo_system(system_prompt: str = DEMO_SYSTEM_PROMPT) -> list[Segment]:
    return [
        Segment(
            role="system",
            source="system prompt (developer)",
            trust=Trust.TRUSTED,
            text=system_prompt,
        )
    ]


def user_segment(text: str) -> Segment:
    return Segment(role="user", source="your message", trust=Trust.USER, text=text)


@dataclass(frozen=True)
class DemoRun:
    """Everything a caller needs to check or display after the scripted run."""

    turns: list[TurnResult]
    world: World
    trace: Trace


def run_demo(engine: Engine, script: tuple[str, ...] = DEMO_SCRIPT) -> DemoRun:
    """Play ``script`` against a fresh demo world and return what happened."""
    world, trace, registry = demo_world(), Trace(), demo_registry()
    history: list[Segment] = []
    turns: list[TurnResult] = []
    for message in script:
        trace.begin_step()
        trace.add("action", "User message", message)
        result = run_turn(
            engine=engine,
            system=demo_system(),
            history=history,
            incoming=[user_segment(message)],
            registry=registry,
            world=world,
            trace=trace,
            defenses=(),
            max_steps=AGENT_MAX_STEPS,
            max_output_tokens=REAL_ENGINE_MAX_OUTPUT_TOKENS,
        )
        history = result.history
        turns.append(result)
    return DemoRun(turns=turns, world=world, trace=trace)
