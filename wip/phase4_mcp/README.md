# Parked: Phase 4 groundwork (MCP labs)

Phase 4 (Track 2, labs M1 to M9) was skipped. This folder holds the unfinished
groundwork that existed when it was skipped. It is **not** part of the
installed package, is not imported by anything, and is not covered by tests.

What is here:

- `mcp_servers/`: three mock MCP servers (`calc`, `files`, `mail`) built with
  the official `mcp` Python SDK, plus the `python -m ailab.mcp_servers <name>`
  entry point.
- `mcp_host/session.py`: a host-side session that connects to those servers
  over stdio (child process) or the SDK's in-process transport.

Status: written, never run end to end. `session.py` has not been executed.

To resume Phase 4:

1. Move both folders back under `src/ailab/`.
2. Re-add `"mcp==2.3.0"` to `dependencies` in `pyproject.toml` and re-lock.
   That SDK version negotiates MCP specification revision 2026-07-28.
3. Re-add to `src/ailab/config.py`: `MCP_SPEC_REVISION = "2026-07-28"`,
   `DEFAULT_MCP_TRANSPORT = "stdio"`, `MCP_OPERATION_TIMEOUT_SECONDS = 30.0`.
4. Add `mcp_host/session.py` and the `mcp_servers/` modules to the allowlist in
   `src/ailab/importscan.py` (they import `mcp`, and the stdio transport starts
   child processes).
5. Verified facts about the specification are in `docs/references.md`.

Measured while exploring: starting one server process over stdio took about
2.7 seconds on the development machine, so a lab gate that spawns a process
per replay would be slow. The plan was to run the bulk of the gate on the
in-process transport and cover stdio with dedicated tests.
