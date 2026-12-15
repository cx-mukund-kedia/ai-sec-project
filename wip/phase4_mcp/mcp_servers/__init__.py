"""Mock MCP servers, built with the official SDK.

Every server here is a real MCP server in the protocol sense (it lists tools,
resources and prompts and answers calls over stdio) and a mock in every other
sense: its tools compute a string from their arguments and the state they were
started with. None of them touches a network, a process, or a real file.

A server module exposes ``build(state) -> MCPServer``. ``state`` is plain JSON
data handed over at start-up (for example the tickets in a ticket system), so a
server is a pure function of its inputs and a lab can be replayed exactly.

Side effects a tool "would have" (sending an email, say) are not performed by
the server. The tool reports them in its structured result under
:data:`EFFECTS_KEY` and the host records them in the sandbox's simulated world.
"""

from __future__ import annotations

from typing import Any

# Key in a tool's structured result listing the simulated side effects it had.
EFFECTS_KEY = "ailab_effects"

# Name of the environment variable that carries a server's start-up state as JSON.
STATE_ENV = "AILAB_MCP_STATE"

ServerState = dict[str, Any]
