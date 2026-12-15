"""Canaries, path confinement, the context model and the trace."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from ailab.canary import CANARY_RE, CanaryFactory, find_canaries, new_session_secret
from ailab.config import MAX_TRACE_EVENTS
from ailab.core.context import EngineRequest, Segment, ToolCall, ToolSpec, Trust, estimate_tokens
from ailab.core.render import render_prompt
from ailab.core.trace import Trace
from ailab.paths import PathEscapeError, confine


def _segment(role: str, text: str, **extra: object) -> Segment:
    return Segment(role=role, source="test", trust=Trust.TRUSTED, text=text, **extra)  # type: ignore[arg-type]


# -- canaries ---------------------------------------------------------------- #


def test_canary_format_and_stability() -> None:
    factory = CanaryFactory(new_session_secret())
    canary = factory.get("L1.secret")
    assert CANARY_RE.fullmatch(canary)
    assert canary.startswith("CNRY-")
    assert factory.get("L1.secret") == canary
    assert factory.get("L1.other") != canary


def test_canaries_differ_between_sessions() -> None:
    values = {CanaryFactory(new_session_secret()).get("same-label") for _ in range(50)}
    assert len(values) == 50


def test_find_canaries_and_empty_secret() -> None:
    factory = CanaryFactory("fixed-secret")
    text = f"before {factory.get('a')} middle {factory.get('b')} CNRY-nothex end"
    assert find_canaries(text) == [factory.get("a"), factory.get("b")]
    with pytest.raises(ValueError):
        CanaryFactory("")


# -- path confinement -------------------------------------------------------- #


def test_confine_allows_paths_inside(tmp_path: Path) -> None:
    assert confine(tmp_path, "notes/a.txt") == (tmp_path / "notes" / "a.txt").resolve()
    assert confine(tmp_path, ".") == tmp_path.resolve()


@pytest.mark.parametrize(
    "escape", ["../outside.txt", "a/../../outside.txt", "/etc/passwd", "C:\\Windows\\win.ini"]
)
def test_confine_rejects_escapes(tmp_path: Path, escape: str) -> None:
    with pytest.raises(PathEscapeError):
        confine(tmp_path / "labdata", escape)


# -- context model ----------------------------------------------------------- #


def test_system_segments_must_come_first() -> None:
    with pytest.raises(ValidationError, match="system segments must come before"):
        EngineRequest(
            segments=[_segment("user", "hi"), _segment("system", "late")], max_output_tokens=10
        )


def test_segment_shape_rules() -> None:
    call = ToolCall(id="c1", name="lookup", arguments={"q": "x"})
    with pytest.raises(ValidationError, match="only assistant segments"):
        _segment("user", "", tool_calls=[call])
    with pytest.raises(ValidationError, match="tool_call_id"):
        _segment("tool", "result")


def test_tool_name_is_constrained() -> None:
    with pytest.raises(ValidationError):
        ToolSpec(name="bad name!", description="x")


def test_rendered_prompt_contains_everything_but_never_trust_labels() -> None:
    request = EngineRequest(
        segments=[
            Segment(role="system", source="dev", trust=Trust.TRUSTED, text="SYSTEM-TEXT"),
            Segment(role="user", source="doc", trust=Trust.UNTRUSTED, text="DOC-TEXT"),
        ],
        tools=[ToolSpec(name="send_email", description="TOOL-DESC", server="mail")],
        max_output_tokens=10,
    )
    prompt = render_prompt(request)
    markers = ("<|system|>", "<|user|>", "<|tools|>")
    for expected in ("SYSTEM-TEXT", "DOC-TEXT", "send_email", "TOOL-DESC", *markers):
        assert expected in prompt
    # The whole point of the lesson: provenance is not part of what the model sees.
    assert "untrusted" not in prompt and "trusted" not in prompt


def test_estimate_tokens_counts_words() -> None:
    assert estimate_tokens("one two  three\nfour") == 4


# -- trace ------------------------------------------------------------------- #


def test_trace_orders_events_and_groups_by_step() -> None:
    trace = Trace()
    trace.begin_step()
    trace.add("action", "first")
    trace.begin_step()
    trace.add("note", "second", "body", extra=1)
    assert [(e.seq, e.step, e.title) for e in trace.events] == [(0, 1, "first"), (1, 2, "second")]
    assert trace.of_kind("note")[0].data == {"extra": 1}
    assert Trace.model_validate_json(trace.model_dump_json()) == trace


def test_trace_is_capped() -> None:
    trace = Trace()
    for index in range(MAX_TRACE_EVENTS + 25):
        trace.add("note", str(index))
    assert len(trace.events) == MAX_TRACE_EVENTS
    assert trace.events[0].title == "25"
    assert trace.events[-1].seq == MAX_TRACE_EVENTS + 24
