"""The fixed list of mock MCP servers this app is able to start.

WHY a fixed list: the host starts servers as child processes. The ONLY thing it
may ever start is ``<this interpreter> -m ailab.mcp_servers <name>`` for a name
in this table. There is no code path from learner input, lab content or a tool
argument to a command line.
"""

from __future__ import annotations

from collections.abc import Callable

from mcp.server import MCPServer

from ailab.mcp_servers import ServerState, calc, files, mail
from ailab.mcp_servers.common import SimHints

Builder = Callable[[ServerState], MCPServer]

BUILDERS: dict[str, Builder] = {
    calc.NAME: calc.build,
    files.NAME: files.build,
    mail.NAME: mail.build,
}

SIM_HINTS: dict[str, dict[str, SimHints]] = {
    calc.NAME: calc.SIM_HINTS,
    files.NAME: files.SIM_HINTS,
    mail.NAME: mail.SIM_HINTS,
}
