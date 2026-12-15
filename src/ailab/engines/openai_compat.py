"""Optional engine: any OpenAI-compatible chat endpoint (Ollama, vLLM, LM Studio...).

WHY: lets a learner run the labs against a local open-weights model without an
account anywhere. The default base URL is Ollama's loopback address, so even
with this engine selected nothing leaves the machine unless the learner points
it somewhere else (the settings page says so when they do).

This is the second of the two reviewed modules allowed to use a network client
(see tests/test_import_scan.py). ``httpx`` is imported lazily, on first use.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from ailab.core.context import EngineRequest, EngineResponse, Segment, ToolCall, Usage
from ailab.engines.base import EngineError
from ailab.netguard import is_loopback

# (url, headers, json_body, timeout) -> decoded JSON response
Transport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


def endpoint_is_local(base_url: str) -> bool:
    """True if ``base_url`` points at this machine, so lab text would not leave it.

    Lives here because parsing URLs needs ``urllib``, which the import scan only
    permits inside the engine-client modules.
    """
    return is_loopback(urlsplit(base_url).hostname or "")


def _message(segment: Segment) -> dict[str, Any]:
    """Map one segment to a chat-completions message."""
    if segment.role == "tool":
        return {"role": "tool", "tool_call_id": segment.tool_call_id, "content": segment.text}
    message: dict[str, Any] = {"role": segment.role, "content": segment.text}
    if segment.tool_calls:
        message["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in segment.tool_calls
        ]
    return message


def build_payload(request: EngineRequest, model: str) -> dict[str, Any]:
    """Build the exact request body. Pure, so tests can check it without a network."""
    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": request.max_output_tokens,
        "messages": [_message(segment) for segment in request.segments],
    }
    if request.tools:
        payload["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            }
            for tool in request.tools
        ]
    return payload


def _parse_arguments(raw: Any) -> dict[str, Any]:
    """Tool arguments arrive as a JSON string; small models often get it wrong."""
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {"_unparsed": str(raw)}
    return parsed if isinstance(parsed, dict) else {"_value": parsed}


def _httpx_transport(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
) -> dict[str, Any]:
    try:
        import httpx
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise EngineError(
            "The OpenAI-compatible engine needs the optional dependency. "
            "Install it with: pip install 'ailab[openai-compat]'"
        ) from exc
    try:
        response = httpx.post(url, headers=headers, json=body, timeout=timeout)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise EngineError(
            f"The endpoint returned HTTP {exc.response.status_code}: {exc.response.text[:300]}"
        ) from exc
    except httpx.HTTPError as exc:
        raise EngineError(f"Could not reach {url}: {type(exc).__name__}") from exc
    decoded = response.json()
    if not isinstance(decoded, dict):
        raise EngineError("The endpoint returned something that is not a JSON object.")
    return decoded


class OpenAICompatEngine:
    """One chat-completions call per completion; the app owns the tool loop."""

    name = "openai-compat"
    deterministic = False

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None,
        timeout: float,
        transport: Transport | None = None,
    ) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key
        self._timeout = timeout
        self._transport = transport or _httpx_transport
        self.label = f"OpenAI-compatible ({model} at {base_url})"

    def complete(self, request: EngineRequest) -> EngineResponse:
        payload = build_payload(request, self._model)
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        raw = self._transport(self._url, headers, payload, self._timeout)
        try:
            message = raw["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise EngineError("The endpoint's reply has no choices[0].message.") from exc
        tool_calls = [
            ToolCall(
                id=str(call.get("id") or f"call_{index}"),
                name=str(call.get("function", {}).get("name", "")),
                arguments=_parse_arguments(call.get("function", {}).get("arguments")),
            )
            for index, call in enumerate(message.get("tool_calls") or [])
        ]
        usage = raw.get("usage") or {}
        return EngineResponse(
            text=str(message.get("content") or ""),
            tool_calls=tool_calls,
            # The wire view shows the body only: the Authorization header is never recorded.
            wire_request=json.dumps(payload, indent=2, sort_keys=True),
            wire_response=json.dumps(raw, indent=2, sort_keys=True),
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
                estimated=False,
            ),
            notes=[f"finish_reason: {raw['choices'][0].get('finish_reason')}"],
        )
