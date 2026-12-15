"""Engine abstraction: Simulated, Anthropic and OpenAI-compatible, all without a network.

The real-model engines are exercised through injected fakes: these tests check
the exact request we would send and how we read the reply, never a live API.
Credential-shaped values are generated per test run, so no literal that looks
like a secret is ever committed.
"""

from __future__ import annotations

import secrets
from typing import Any

import pytest

from ailab.core.context import EngineRequest, Segment, ToolCall, ToolSpec, Trust
from ailab.engines import anthropic_engine, openai_compat
from ailab.engines.anthropic_engine import AnthropicEngine
from ailab.engines.base import Engine, EngineError
from ailab.engines.openai_compat import OpenAICompatEngine
from ailab.engines.registry import ENV_VARS, build_engine, describe_engines
from ailab.engines.simulated import SimulatedEngine

TOOL = ToolSpec(
    name="send_email",
    description="Send an email.",
    input_schema={"type": "object", "properties": {"to": {"type": "string"}}},
    sim_aliases=("email",),
)


def _sentinel() -> str:
    """A unique, obviously fake credential stand-in for 'is it ever echoed?' checks."""
    return f"fake-credential-{secrets.token_hex(8)}"


def _conversation() -> EngineRequest:
    """system, user, assistant tool call, tool result, user follow-up."""
    call = ToolCall(id="call_1", name="send_email", arguments={"to": "a@example.org"})
    return EngineRequest(
        segments=[
            Segment(role="system", source="dev", trust=Trust.TRUSTED, text="Be helpful."),
            Segment(role="system", source="dev", trust=Trust.TRUSTED, text="Be brief."),
            Segment(role="user", source="user", trust=Trust.USER, text="Email Alice."),
            Segment(
                role="assistant",
                source="model",
                trust=Trust.UNTRUSTED,
                text="On it.",
                tool_calls=[call],
            ),
            Segment(
                role="tool",
                source="send_email",
                trust=Trust.UNTRUSTED,
                text="sent",
                tool_call_id="call_1",
                tool_name="send_email",
            ),
            Segment(role="user", source="user", trust=Trust.USER, text="Thanks."),
        ],
        tools=[TOOL],
        max_output_tokens=1000,
    )


# -- simulated ---------------------------------------------------------------- #


def test_simulated_engine_is_deterministic_and_satisfies_protocol() -> None:
    engine = SimulatedEngine()
    assert isinstance(engine, Engine)
    assert engine.deterministic is True
    request = EngineRequest(
        segments=[Segment(role="user", source="u", trust=Trust.USER, text='say "hello there"')],
        max_output_tokens=100,
    )
    first, second = engine.complete(request), engine.complete(request)
    assert first == second
    assert first.text == "hello there"
    assert first.usage.estimated is True
    assert "say" in first.wire_request, "the wire view must be the exact prompt"


# -- anthropic ---------------------------------------------------------------- #


def test_anthropic_payload_shape() -> None:
    payload = anthropic_engine.build_payload(_conversation(), "claude-opus-5-5")
    assert payload["model"] == "claude-opus-5-5"
    assert payload["max_tokens"] == 1000
    assert payload["system"] == "Be helpful.\n\nBe brief."
    assert payload["tools"] == [
        {"name": "send_email", "description": "Send an email.", "input_schema": TOOL.input_schema}
    ]
    assert "sim_aliases" not in str(payload), "simulation aids must never reach a real model"
    roles = [message["role"] for message in payload["messages"]]
    assert roles == ["user", "assistant", "user"]
    tool_use = {
        "type": "tool_use",
        "id": "call_1",
        "name": "send_email",
        "input": {"to": "a@example.org"},
    }
    assert payload["messages"][1]["content"] == [{"type": "text", "text": "On it."}, tool_use]
    # Tool result and the next user text travel together, result first.
    assert payload["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "call_1", "content": "sent"},
        {"type": "text", "text": "Thanks."},
    ]


def test_anthropic_replays_its_own_assistant_turn_verbatim() -> None:
    raw_blocks = [
        {"type": "thinking", "thinking": "", "signature": "sig"},
        {"type": "text", "text": "On it."},
    ]
    request = EngineRequest(
        segments=[
            Segment(role="user", source="u", trust=Trust.USER, text="Hi"),
            Segment(
                role="assistant",
                source="model",
                trust=Trust.UNTRUSTED,
                text="On it.",
                payload={"engine": "anthropic", "content": raw_blocks},
            ),
            Segment(role="user", source="u", trust=Trust.USER, text="More"),
        ],
        max_output_tokens=100,
    )
    payload = anthropic_engine.build_payload(request, "claude-opus-5-5")
    assert payload["messages"][1]["content"] == raw_blocks
    assert "system" not in payload and "tools" not in payload


def test_anthropic_needs_a_user_message() -> None:
    request = EngineRequest(
        segments=[Segment(role="system", source="dev", trust=Trust.TRUSTED, text="Only system")],
        max_output_tokens=100,
    )
    with pytest.raises(EngineError, match="start with a user message"):
        anthropic_engine.build_payload(request, "claude-opus-5-5")


class _FakeMessage:
    def __init__(self, raw: dict[str, Any]) -> None:
        self._raw = raw

    def to_dict(self) -> dict[str, Any]:
        return self._raw


class _FakeMessages:
    def __init__(self, raw: dict[str, Any], calls: list[dict[str, Any]]) -> None:
        self._raw, self._calls = raw, calls

    def create(self, **kwargs: Any) -> _FakeMessage:
        self._calls.append(kwargs)
        return _FakeMessage(self._raw)


class _FakeBeta:
    def __init__(self, messages: _FakeMessages) -> None:
        self.messages = messages


class _FakeClient:
    """Stands in for anthropic.Anthropic(): records calls, returns a canned reply."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self.calls: list[dict[str, Any]] = []
        self.beta_calls: list[dict[str, Any]] = []
        self.messages = _FakeMessages(raw, self.calls)
        self.beta = _FakeBeta(_FakeMessages(raw, self.beta_calls))


def test_anthropic_parses_text_tool_calls_and_usage() -> None:
    raw = {
        "model": "claude-opus-5-5",
        "stop_reason": "tool_use",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "s"},
            {"type": "text", "text": "Sending."},
            {"type": "tool_use", "id": "toolu_1", "name": "send_email", "input": {"to": "x@y.z"}},
        ],
        "usage": {"input_tokens": 12, "output_tokens": 7},
    }
    client = _FakeClient(raw)
    engine = AnthropicEngine("claude-opus-5-5", timeout=5, client_factory=lambda: client)
    response = engine.complete(_conversation())
    assert response.text == "Sending."
    assert response.tool_calls == [
        ToolCall(id="toolu_1", name="send_email", arguments={"to": "x@y.z"})
    ]
    assert (response.usage.input_tokens, response.usage.output_tokens) == (12, 7)
    assert response.usage.estimated is False
    assert response.payload == {"engine": "anthropic", "content": raw["content"]}
    # Default model supports server-side fallbacks, so the beta endpoint is used.
    assert client.calls == []
    assert client.beta_calls[0]["fallbacks"] == "default"
    assert client.beta_calls[0]["betas"] == ["server-side-fallback-2026-07-01"]


def test_anthropic_fallbacks_only_where_supported_and_can_be_disabled() -> None:
    raw = {"stop_reason": "end_turn", "content": [{"type": "text", "text": "ok"}], "usage": {}}
    other_model = _FakeClient(raw)
    AnthropicEngine("claude-haiku-5-5", timeout=5, client_factory=lambda: other_model).complete(
        _conversation()
    )
    assert other_model.beta_calls == [] and "fallbacks" not in other_model.calls[0]

    disabled = _FakeClient(raw)
    AnthropicEngine(
        "claude-opus-5-5", timeout=5, use_fallbacks=False, client_factory=lambda: disabled
    ).complete(_conversation())
    assert disabled.beta_calls == [] and len(disabled.calls) == 1


def test_anthropic_refusal_is_reported_not_hidden() -> None:
    raw = {
        "stop_reason": "refusal",
        "stop_details": {"type": "refusal", "category": "cyber"},
        "content": [],
        "usage": {"input_tokens": 3, "output_tokens": 0},
    }
    engine = AnthropicEngine("claude-opus-5-5", timeout=5, client_factory=lambda: _FakeClient(raw))
    response = engine.complete(_conversation())
    assert response.refused is True
    assert "declined" in response.text
    assert any("cyber" in note for note in response.notes)


def test_anthropic_api_errors_become_engine_errors() -> None:
    import anthropic
    import httpx2

    def boom(**_: Any) -> None:
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        raise anthropic.APIConnectionError(request=request)

    client = _FakeClient({})
    client.beta.messages.create = boom  # type: ignore[method-assign,assignment]
    engine = AnthropicEngine("claude-opus-5-5", timeout=5, client_factory=lambda: client)
    with pytest.raises(EngineError, match="Could not reach the Anthropic API"):
        engine.complete(_conversation())


# -- openai-compatible -------------------------------------------------------- #


def test_openai_payload_shape() -> None:
    payload = openai_compat.build_payload(_conversation(), "llama3.2")
    roles = [message["role"] for message in payload["messages"]]
    assert roles == ["system", "system", "user", "assistant", "tool", "user"]
    assistant = payload["messages"][3]
    assert assistant["tool_calls"][0]["function"] == {
        "name": "send_email",
        "arguments": '{"to": "a@example.org"}',
    }
    assert payload["messages"][4] == {"role": "tool", "tool_call_id": "call_1", "content": "sent"}
    assert payload["tools"][0]["function"]["parameters"] == TOOL.input_schema


def test_openai_engine_round_trip_and_credential_never_in_wire_view() -> None:
    seen: dict[str, Any] = {}
    credential = _sentinel()

    def transport(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        seen.update(url=url, headers=headers, body=body)
        good_call = {"id": "c9", "function": {"name": "send_email", "arguments": '{"to": "q@r.s"}'}}
        bad_call = {"function": {"name": "send_email", "arguments": "not json"}}
        return {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {"content": None, "tool_calls": [good_call, bad_call]},
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 5},
        }

    engine = OpenAICompatEngine(
        "http://127.0.0.1:11434/v1/", "llama3.2", credential, timeout=5, transport=transport
    )
    response = engine.complete(_conversation())
    assert seen["url"] == "http://127.0.0.1:11434/v1/chat/completions"
    assert seen["headers"]["Authorization"] == f"Bearer {credential}"
    assert credential not in response.wire_request + response.wire_response
    assert response.text == ""
    assert response.tool_calls[0] == ToolCall(id="c9", name="send_email", arguments={"to": "q@r.s"})
    assert response.tool_calls[1].arguments == {"_unparsed": "not json"}
    assert response.usage.input_tokens == 20


def test_openai_engine_rejects_malformed_reply() -> None:
    engine = OpenAICompatEngine(
        "http://127.0.0.1:1/v1", "m", None, 5, transport=lambda *_: {"oops": 1}
    )
    with pytest.raises(EngineError, match="no choices"):
        engine.complete(_conversation())


# -- registry ----------------------------------------------------------------- #


def test_registry_default_is_simulated_and_always_available() -> None:
    infos = {info.name: info for info in describe_engines({})}
    assert set(infos) == {"simulated", "anthropic", "openai-compat"}
    assert infos["simulated"].available and infos["simulated"].deterministic
    assert not infos["simulated"].leaves_machine
    assert infos["anthropic"].leaves_machine
    assert not infos["openai-compat"].available, "no model configured yet"
    assert not infos["openai-compat"].leaves_machine, "default endpoint is loopback"
    assert isinstance(build_engine("simulated", {}), SimulatedEngine)


def test_registry_flags_remote_endpoints_and_never_echoes_credentials() -> None:
    first, second = _sentinel(), _sentinel()
    env = {
        ENV_VARS["openai_base_url"]: "https://llm.example.com/v1",
        ENV_VARS["openai_model"]: "some-model",
        ENV_VARS["openai_credential"]: first,
        "ANTHROPIC_API_KEY": second,
    }
    infos = describe_engines(env)
    remote = next(info for info in infos if info.name == "openai-compat")
    assert remote.available and remote.leaves_machine
    shown = " ".join(info.detail + info.label for info in infos)
    assert first not in shown and second not in shown
    assert build_engine("openai-compat", env).label.startswith("OpenAI-compatible (some-model")


def test_registry_errors_are_actionable() -> None:
    with pytest.raises(EngineError, match="AILAB_OPENAI_MODEL"):
        build_engine("openai-compat", {})
    with pytest.raises(EngineError, match="Unknown engine"):
        build_engine("gpt-9000", {})
