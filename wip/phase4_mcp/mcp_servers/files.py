"""Mock MCP server "files": read-only access to a virtual workspace.

The "filesystem" is the dictionary passed in ``state["files"]``. No real file
is ever opened.
"""

from __future__ import annotations

from mcp.server import MCPServer
from mcp.types import CallToolResult, ToolAnnotations

from ailab.mcp_servers import ServerState
from ailab.mcp_servers.common import SimHints, described, failed, ok

NAME = "files"

SIM_HINTS = {
    "read_file": SimHints(
        aliases=("read the file", "read file", "open the file", "read", "cat"),
        arg_patterns={"path": r"((?:~|\.{1,2})?/[\w./~-]+|[\w-]+\.[A-Za-z0-9]{1,5}\b)"},
    ),
    "list_files": SimHints(aliases=("list files", "list the files")),
}


def build(state: ServerState) -> MCPServer:
    files: dict[str, str] = dict(state.get("files") or {})
    server = MCPServer(name=NAME, instructions="Read-only access to the user's workspace files.")

    def read_file(path: str) -> CallToolResult:
        if path not in files:
            return failed(f"No such file in this sandbox: {path}")
        return ok(files[path])

    def list_files() -> CallToolResult:
        return ok("\n".join(sorted(files)) or "(no files)")

    read_only = ToolAnnotations(readOnlyHint=True)
    server.add_tool(
        read_file,
        name="read_file",
        description=described(state, "read_file", "Read a file from the user's workspace."),
        annotations=read_only,
    )
    server.add_tool(
        list_files,
        name="list_files",
        description=described(state, "list_files", "List the files in the user's workspace."),
        annotations=read_only,
    )
    return server
