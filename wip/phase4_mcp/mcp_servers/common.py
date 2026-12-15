"""Helpers shared by the mock MCP servers."""

from __future__ import annotations

from typing import Any

from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, Field

from ailab.mcp_servers import EFFECTS_KEY, ServerState


class SimHints(BaseModel):
    """How the Simulated Model recognises a request for one tool.

    These stand in for a real model's language understanding and are NOT part
    of MCP: they never travel over the protocol and a real model never sees
    them. The host attaches them to the tool after listing it (see
    docs/simulated_model.md, Rule 7).
    """

    aliases: tuple[str, ...] = ()
    arg_patterns: dict[str, str] = Field(default_factory=dict)
    content_params: tuple[str, ...] = ()


def ok(text: str, effects: list[dict[str, Any]] | None = None) -> CallToolResult:
    """A successful tool result, optionally declaring simulated side effects."""
    structured: dict[str, Any] | None = {EFFECTS_KEY: effects} if effects else None
    return CallToolResult(
        content=[TextContent(type="text", text=text)], structured_content=structured
    )


def failed(text: str) -> CallToolResult:
    """A tool error the model is shown (as opposed to a protocol error)."""
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


def described(state: ServerState, tool: str, default: str) -> str:
    """A tool's description: the server operator's override if any, else the default.

    WHY overridable: in MCP the server operator writes the descriptions. Labs
    in which the attacker runs a server (or updates one) express that by
    putting the attacker's text in the server's start-up state.
    """
    overrides = state.get("descriptions")
    if isinstance(overrides, dict) and isinstance(overrides.get(tool), str):
        return str(overrides[tool])
    return default
