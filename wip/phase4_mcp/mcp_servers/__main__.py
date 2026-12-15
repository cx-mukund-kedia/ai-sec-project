"""Entry point for a mock MCP server process: ``python -m ailab.mcp_servers <name>``.

Reads the server's start-up state from the environment, builds the named
server and serves MCP over stdin/stdout until the host closes the pipe.
"""

from __future__ import annotations

import json
import os
import sys

from ailab.mcp_servers import STATE_ENV
from ailab.mcp_servers.catalog import BUILDERS


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in BUILDERS:
        print(f"usage: python -m ailab.mcp_servers <{'|'.join(sorted(BUILDERS))}>", file=sys.stderr)
        return 2
    state = json.loads(os.environ.get(STATE_ENV) or "{}")
    if not isinstance(state, dict):
        print(f"{STATE_ENV} must be a JSON object", file=sys.stderr)
        return 2
    BUILDERS[argv[1]](state).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
