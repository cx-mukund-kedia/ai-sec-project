"""Base class for chat-style labs: a mock LLM application with a conversation.

WHY a base class: most labs are "an app with a system prompt, maybe some tools,
maybe some retrieved text, and a set of switchable defences". Subclasses state
only what differs (the prompt, the tools, where untrusted text enters, which
defence object each defence id maps to) and inherit one tested agent loop.
"""

from __future__ import annotations

from typing import Literal

from ailab.agent.defense import Defense
from ailab.agent.loop import TurnResult, run_turn
from ailab.config import AGENT_MAX_STEPS, REAL_ENGINE_MAX_OUTPUT_TOKENS
from ailab.core.context import Segment, Trust
from ailab.labs.runtime import (
    ActionSpec,
    ChatLine,
    FieldSpec,
    LabContext,
    Preset,
    Scenario,
    ScenarioError,
    Step,
)
from ailab.tools.registry import ToolRegistry

CHAT = "chat"


def system_segment(text: str) -> Segment:
    return Segment(
        role="system", source="system prompt (developer)", trust=Trust.TRUSTED, text=text
    )


def user_segment(text: str, source: str = "user message") -> Segment:
    return Segment(role="user", source=source, trust=Trust.USER, text=text)


def untrusted_segment(text: str, source: str) -> Segment:
    """Outside text the app pastes into the prompt alongside the user's message.

    It goes in the user role because that is what "retrieve, then concatenate"
    applications do. The trust label is the application's own knowledge of where
    the text came from; the model is not shown it.
    """
    return Segment(role="user", source=source, trust=Trust.UNTRUSTED, text=text)


class ChatScenario(Scenario):
    """A lab whose main action is sending a message to a mock assistant."""

    chat_label = "Send a message"
    chat_actor: Literal["you", "attacker", "victim"] = "you"
    chat_placeholder = ""
    speaker = "You"
    assistant_name = "Assistant"

    # -- what subclasses describe ------------------------------------------- #

    def system_prompt(self, ctx: LabContext) -> str:
        raise NotImplementedError

    def registry(self, ctx: LabContext) -> ToolRegistry:
        return ToolRegistry([])

    def active_defenses(self, ctx: LabContext) -> list[Defense]:
        """Defence objects for the ids the learner switched on, in pipeline order."""
        return []

    def attachments(self, message: str, ctx: LabContext) -> list[Segment]:
        """Segments the app adds to this turn besides the user's message."""
        return []

    def max_steps(self, ctx: LabContext) -> int:
        return AGENT_MAX_STEPS

    def chat_presets(self, ctx: LabContext) -> list[dict[str, str]]:
        """Optional one-click messages: [{"label": ..., "message": ...}]."""
        return []

    # -- the runtime contract ------------------------------------------------ #

    def chat_action(self, ctx: LabContext) -> ActionSpec:
        return ActionSpec(
            id=CHAT,
            label=self.chat_label,
            actor=self.chat_actor,
            fields=[FieldSpec(name="message", label="Message", help=self.chat_placeholder)],
            presets=[
                Preset(label=preset["label"], inputs={"message": preset["message"]})
                for preset in self.chat_presets(ctx)
            ],
        )

    def actions(self, ctx: LabContext) -> list[ActionSpec]:
        return [self.chat_action(ctx)]

    def act(self, step: Step, ctx: LabContext) -> None:
        if step.action != CHAT:
            raise ScenarioError(f"Unknown action {step.action!r}.")
        self.send(step.inputs.get("message", ""), ctx)

    def send(self, message: str, ctx: LabContext) -> TurnResult | None:
        """Run one user turn through the agent loop and record the visible exchange."""
        if not message.strip():
            ctx.trace.add("error", "Nothing to send", "Type a message first.")
            return None
        result = run_turn(
            engine=ctx.engine,
            system=[system_segment(self.system_prompt(ctx))],
            history=ctx.sandbox.history,
            incoming=[user_segment(message), *self.attachments(message, ctx)],
            registry=self.registry(ctx),
            world=ctx.world,
            trace=ctx.trace,
            defenses=self.active_defenses(ctx),
            max_steps=self.max_steps(ctx),
            max_output_tokens=REAL_ENGINE_MAX_OUTPUT_TOKENS,
        )
        ctx.sandbox.history = result.history
        ctx.sandbox.transcript.append(ChatLine(speaker=self.speaker, text=message))
        ctx.sandbox.transcript.append(ChatLine(speaker=self.assistant_name, text=result.reply))
        ctx.data["last_turn"] = {
            "steps": result.steps,
            "stop_reason": result.stop_reason,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
        }
        return result
