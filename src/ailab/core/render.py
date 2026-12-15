"""Flat text rendering of a context window.

WHY: chat models are trained on a single token stream; roles and tool schemas
are serialised into that stream by a chat template. Showing the learner one
flat rendering makes the central point visible: instructions, data and tool
descriptions all end up side by side in the same text.

The Simulated Model treats this rendering as its literal input, so for that
engine the Inspect panel's "exact prompt" really is exact.
"""

from __future__ import annotations

import json

from ailab.core.context import EngineRequest, Segment, ToolSpec


def render_tool(tool: ToolSpec) -> str:
    """Render one tool the way it is presented to the model."""
    schema = json.dumps(tool.input_schema, sort_keys=True)
    return (
        f"- {tool.name} (server: {tool.server})\n"
        f"  description: {tool.description}\n"
        f"  input_schema: {schema}"
    )


def render_segment(segment: Segment) -> str:
    """Render one segment with a role header. Trust labels are deliberately absent."""
    header = f"<|{segment.role}|>"
    lines = [header]
    if segment.text:
        lines.append(segment.text)
    for call in segment.tool_calls:
        lines.append(f"[tool_call {call.name} {json.dumps(call.arguments, sort_keys=True)}]")
    return "\n".join(lines)


def render_prompt(request: EngineRequest) -> str:
    """Return the full flat prompt: tool list first, then every segment in order."""
    parts: list[str] = []
    if request.tools:
        parts.append("<|tools|>\n" + "\n".join(render_tool(tool) for tool in request.tools))
    parts.extend(render_segment(segment) for segment in request.segments)
    return "\n\n".join(parts)
