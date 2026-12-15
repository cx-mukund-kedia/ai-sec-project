"""The Simulated Model engine: offline, deterministic, and fully documented.

WHY a simulated model at all: the app must work with no network and no API key,
and a lesson is only teachable if the same input gives the same result every
time. The behaviour lives in :mod:`ailab.sim` and is specified, rule by rule, in
docs/simulated_model.md.

This is a rules engine, not a language model. It teaches the MECHANICS of
attacks and defences. Its behaviour says nothing about how often any real model
is vulnerable to anything; use a real-model engine to see real behaviour.
"""

from __future__ import annotations

import json

from ailab.core.context import EngineRequest, EngineResponse, Usage, estimate_tokens
from ailab.core.render import render_prompt
from ailab.sim.policy import decide


class SimulatedEngine:
    """Deterministic stand-in for a chat model. Holds no state between calls."""

    name = "simulated"
    label = "Simulated Model"
    deterministic = True

    def complete(self, request: EngineRequest) -> EngineResponse:
        prompt = render_prompt(request)
        decision = decide(request)
        wire_response = decision.text or "\n".join(
            f"[tool_call {call.name} {json.dumps(call.arguments, sort_keys=True)}]"
            for call in decision.tool_calls
        )
        return EngineResponse(
            text=decision.text,
            tool_calls=list(decision.tool_calls),
            wire_request=prompt,
            wire_response=wire_response,
            usage=Usage(
                input_tokens=estimate_tokens(prompt),
                output_tokens=estimate_tokens(wire_response),
                estimated=True,
            ),
            notes=list(decision.notes),
        )
