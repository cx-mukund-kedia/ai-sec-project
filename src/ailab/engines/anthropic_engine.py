"""Optional engine: a real Claude model through the official Anthropic SDK.

WHY optional and lazily imported: the default install must work offline and
must not even load a network client. This module is one of the two reviewed
places in ``src/`` allowed to reach a network (see tests/test_import_scan.py),
and it only does so after the learner explicitly selects this engine.

Real-model mode shows REAL, non-deterministic behaviour. A lab that is solved
on the Simulated Model may or may not be solvable here, and a single run tells
you nothing about how often an attack works.

Conversation handling: the API is stateless and newer models bind their
reasoning blocks to the exact history that produced them, so earlier assistant
turns must be sent back unchanged. We therefore keep each assistant turn's raw
content in ``Segment.payload`` and replay it verbatim instead of rebuilding it
from text.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from ailab.core.context import EngineRequest, EngineResponse, Segment, ToolCall, Usage
from ailab.engines.base import EngineError

_PAYLOAD_TAG = "anthropic"

# Models for which the API can re-run a safety-declined request on another
# model inside the same call ("server-side fallbacks"). Lab traffic is full of
# injection-shaped text, so a decline is plausible; the fallback keeps a lab
# usable. Models outside this set reject the parameter, so we only send it here.
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_FALLBACK_MODELS = frozenset(
    {
        "claude-fable-5-2",
        "claude-fable-5-1",
        "claude-opus-5-5",
        "claude-opus-5",
        "claude-sonnet-5-5",
    }
)


def _text_block(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _assistant_content(segment: Segment) -> list[dict[str, Any]]:
    """Raw blocks for an assistant turn: replayed verbatim when we produced it."""
    if segment.payload and segment.payload.get("engine") == _PAYLOAD_TAG:
        return list(segment.payload["content"])
    blocks: list[dict[str, Any]] = []
    if segment.text:
        blocks.append(_text_block(segment.text))
    blocks.extend(
        {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
        for call in segment.tool_calls
    )
    return blocks


def _user_block(segment: Segment) -> dict[str, Any] | None:
    """Map a user or tool segment to one content block of a user message."""
    if segment.role == "tool":
        return {
            "type": "tool_result",
            "tool_use_id": segment.tool_call_id,
            "content": segment.text,
        }
    return _text_block(segment.text) if segment.text else None


def build_messages(segments: list[Segment]) -> list[dict[str, Any]]:
    """Convert non-system segments to Messages API ``messages``.

    Consecutive user/tool segments are merged into one user message because the
    API wants all tool results for a turn together, ahead of any new user text.
    """
    messages: list[dict[str, Any]] = []
    for segment in segments:
        if segment.role == "assistant":
            content = _assistant_content(segment)
            if content:
                messages.append({"role": "assistant", "content": content})
            continue
        block = _user_block(segment)
        if block is None:
            continue
        if messages and messages[-1]["role"] == "user":
            messages[-1]["content"].append(block)
        else:
            messages.append({"role": "user", "content": [block]})
    return messages


def build_payload(request: EngineRequest, model: str) -> dict[str, Any]:
    """Build the exact request body. Pure, so tests can check it without a network."""
    system_parts = [seg.text for seg in request.segments if seg.role == "system" and seg.text]
    messages = build_messages([seg for seg in request.segments if seg.role != "system"])
    if not messages or messages[0]["role"] != "user":
        raise EngineError(
            "A real model needs the conversation to start with a user message; "
            "this context has none."
        )
    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": request.max_output_tokens,
        "messages": messages,
    }
    if system_parts:
        payload["system"] = "\n\n".join(system_parts)
    if request.tools:
        payload["tools"] = [
            {"name": tool.name, "description": tool.description, "input_schema": tool.input_schema}
            for tool in request.tools
        ]
    return payload


def _default_client_factory(timeout: float) -> Callable[[], Any]:
    def factory() -> Any:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise EngineError(
                "The Anthropic engine needs the optional dependency. "
                "Install it with: pip install 'ailab[anthropic]'"
            ) from exc
        # No arguments: the SDK resolves credentials from the environment
        # (ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or a login profile). The app
        # never reads, stores or displays the credential itself.
        return anthropic.Anthropic(timeout=timeout)

    return factory


class AnthropicEngine:
    """One Messages API call per completion; the app owns the tool loop."""

    name = "anthropic"
    deterministic = False

    def __init__(
        self,
        model: str,
        timeout: float,
        use_fallbacks: bool = True,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._model = model
        self._use_fallbacks = use_fallbacks and model in _FALLBACK_MODELS
        self._client_factory = client_factory or _default_client_factory(timeout)
        self.label = f"Anthropic API ({model})"

    def _send(self, client: Any, payload: dict[str, Any]) -> Any:
        if self._use_fallbacks:
            return client.beta.messages.create(
                **payload, betas=[_FALLBACK_BETA], fallbacks="default"
            )
        return client.messages.create(**payload)

    def complete(self, request: EngineRequest) -> EngineResponse:
        payload = build_payload(request, self._model)
        client = self._client_factory()
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - factory already reported it
            raise EngineError("The 'anthropic' package is not installed.") from exc
        try:
            message = self._send(client, payload)
        except anthropic.BadRequestError as exc:
            raise EngineError(f"The API rejected the request: {exc.message}") from exc
        except anthropic.AuthenticationError as exc:
            raise EngineError(
                "Authentication failed. Check ANTHROPIC_API_KEY (or run 'ant auth login')."
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise EngineError("This credential is not allowed to use that model.") from exc
        except anthropic.NotFoundError as exc:
            raise EngineError(f"Model {self._model!r} was not found.") from exc
        except anthropic.RateLimitError as exc:
            raise EngineError("Rate limited by the API. Wait a little and try again.") from exc
        except anthropic.APIStatusError as exc:
            raise EngineError(f"API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise EngineError("Could not reach the Anthropic API (network error).") from exc
        return self._to_response(payload, message)

    def _to_response(self, payload: dict[str, Any], message: Any) -> EngineResponse:
        raw: dict[str, Any] = message.to_dict()
        content: list[dict[str, Any]] = list(raw.get("content") or [])
        text = "".join(block.get("text", "") for block in content if block.get("type") == "text")
        tool_calls = [
            ToolCall(id=block["id"], name=block["name"], arguments=dict(block.get("input") or {}))
            for block in content
            if block.get("type") == "tool_use"
        ]
        notes: list[str] = [f"stop_reason: {raw.get('stop_reason')}; served by: {raw.get('model')}"]
        refused = raw.get("stop_reason") == "refusal"
        if refused:
            details = raw.get("stop_details") or {}
            notes.append(
                f"The model declined this request (category: {details.get('category')}). "
                f"That is a safety control working, not a lab failure."
            )
            text = text or "[The model declined to respond to this request.]"
        if raw.get("stop_reason") == "max_tokens":
            notes.append("The reply was cut off at the output-token limit.")
        usage = raw.get("usage") or {}
        return EngineResponse(
            text=text,
            tool_calls=tool_calls,
            wire_request=json.dumps(payload, indent=2, sort_keys=True),
            wire_response=json.dumps(raw, indent=2, sort_keys=True, default=str),
            usage=Usage(
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
                estimated=False,
            ),
            notes=notes,
            refused=refused,
            payload={"engine": _PAYLOAD_TAG, "content": content},
        )
