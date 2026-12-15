"""Connections from the host to mock MCP servers, through the official SDK.

WHY this module is on the import allowlist: with the "stdio" transport the SDK
starts each server as a child process and speaks MCP over its stdin/stdout,
exactly as a desktop MCP host does. That is a real process start, so it is
confined here and constrained three ways:

* the command is always this interpreter running ``-m ailab.mcp_servers``;
* the server name must be in the fixed catalog (never learner- or lab-supplied text);
* the only other input is the server's start-up state, passed as JSON in one
  environment variable and never interpreted as code or a command.

WHY a background event loop: the SDK is asyncio-based and its connections must
be opened and closed by the same task, while the lab runtime is synchronous.
One long-lived task on a private loop owns every connection; synchronous
callers hand it one operation at a time and wait for the answer.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from contextlib import AsyncExitStack
from types import TracebackType
from typing import Any, Literal

from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment
from pydantic import BaseModel, Field

from ailab.config import MCP_OPERATION_TIMEOUT_SECONDS
from ailab.core.context import Trust
from ailab.core.trace import Trace
from ailab.mcp_servers import STATE_ENV, ServerState
from ailab.mcp_servers.catalog import BUILDERS

Transport = Literal["stdio", "inprocess"]

logger = logging.getLogger(__name__)


class McpError(RuntimeError):
    """An MCP operation failed at the protocol or transport level."""


class ServerLaunch(BaseModel):
    """Which mock server to connect, how the host regards it, and its start-up state."""

    name: str  # must be a key of ailab.mcp_servers.catalog.BUILDERS
    trust: Trust = Trust.TRUSTED
    state: ServerState = Field(default_factory=dict)
    label: str = ""  # how the host describes the server to the user


class RemoteTool(BaseModel):
    """A tool as a server advertised it, verbatim."""

    server: str
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] | None = None


class CallResult(BaseModel):
    """What a server returned for one ``tools/call``."""

    text: str
    is_error: bool
    structured: dict[str, Any] | None = None


def stdio_parameters(launch: ServerLaunch) -> StdioServerParameters:
    """The only command line this app ever builds. See the module docstring."""
    if launch.name not in BUILDERS:
        raise McpError(f"{launch.name!r} is not a server in the catalog")
    environment = {**get_default_environment(), STATE_ENV: json.dumps(launch.state)}
    return StdioServerParameters(
        command=sys.executable, args=["-m", "ailab.mcp_servers", launch.name], env=environment
    )


_Operation = Callable[[], Awaitable[Any]]
_Job = tuple[_Operation, "Future[Any]"]


class McpSession:
    """Open connections to a set of servers for the duration of one learner action."""

    def __init__(self, launches: list[ServerLaunch], transport: Transport, trace: Trace) -> None:
        names = [launch.name for launch in launches]
        if len(set(names)) != len(names):
            raise McpError("each server may be connected only once per session")
        unknown = sorted(set(names) - set(BUILDERS))
        if unknown:
            raise McpError(f"not in the server catalog: {unknown}")
        self._launches = {launch.name: launch for launch in launches}
        self._transport: Transport = transport
        self._trace = trace
        self._clients: dict[str, Client] = {}
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._inbox: asyncio.Queue[_Job | None] | None = None
        self._ready: Future[None] = Future()
        self._done: Future[None] = Future()

    # -- lifecycle ------------------------------------------------------------ #

    def __enter__(self) -> McpSession:
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self._serve(), self._loop)
        try:
            self._ready.result(timeout=MCP_OPERATION_TIMEOUT_SECONDS * max(1, len(self._launches)))
        except Exception as exc:
            self._shutdown()
            raise McpError(f"could not connect to the MCP servers: {exc}") from exc
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._shutdown()

    def _shutdown(self) -> None:
        """Ask the owning task to close every connection, then stop the loop."""
        if self._inbox is not None:
            self._loop.call_soon_threadsafe(self._inbox.put_nowait, None)
            try:
                self._done.result(timeout=MCP_OPERATION_TIMEOUT_SECONDS)
            except Exception:
                # Closing is best-effort, but a server that will not shut down
                # is worth knowing about, so it is logged rather than dropped.
                logger.exception("MCP session did not close cleanly")
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=MCP_OPERATION_TIMEOUT_SECONDS)

    async def _serve(self) -> None:
        """The single task that opens, uses and closes every connection."""
        inbox: asyncio.Queue[_Job | None] = asyncio.Queue()
        self._inbox = inbox
        try:
            async with AsyncExitStack() as stack:
                for name, launch in self._launches.items():
                    target = (
                        stdio_parameters(launch)
                        if self._transport == "stdio"
                        else BUILDERS[name](launch.state)
                    )
                    client = await stack.enter_async_context(Client(target))
                    self._clients[name] = client
                    self._trace.add(
                        "note",
                        f"MCP: connected to server '{name}'",
                        f"transport: {self._transport}\n"
                        f"protocol revision: {client.protocol_version}\n"
                        f"host's trust in this server: {launch.trust.value}",
                        server=name,
                    )
                self._ready.set_result(None)
                while True:
                    job = await inbox.get()
                    if job is None:
                        break
                    operation, future = job
                    try:
                        future.set_result(await operation())
                    except Exception as exc:  # noqa: BLE001 - handed to the waiting caller
                        future.set_exception(exc)
        except Exception as exc:  # noqa: BLE001 - handed to the caller of __enter__
            logger.exception("MCP session failed")
            if not self._ready.done():
                self._ready.set_exception(exc)
        finally:
            if not self._done.done():
                self._done.set_result(None)

    def _run(self, operation: _Operation) -> Any:
        if self._inbox is None:
            raise McpError("the MCP session is not open")
        future: Future[Any] = Future()
        self._loop.call_soon_threadsafe(self._inbox.put_nowait, (operation, future))
        try:
            return future.result(timeout=MCP_OPERATION_TIMEOUT_SECONDS)
        except Exception as exc:
            raise McpError(f"{type(exc).__name__}: {exc}") from exc

    def _client(self, server: str) -> Client:
        if server not in self._clients:
            raise McpError(f"no connection to a server named {server!r}")
        return self._clients[server]

    # -- protocol operations --------------------------------------------------- #

    def trust_of(self, server: str) -> Trust:
        return self._launches[server].trust

    def protocol_version(self, server: str) -> str:
        return str(self._client(server).protocol_version)

    def list_tools(self) -> list[RemoteTool]:
        """``tools/list`` on every connected server, in connection order."""
        tools: list[RemoteTool] = []
        for name in self._clients:
            client = self._client(name)

            async def operation(client: Client = client) -> Any:
                return await client.list_tools()

            listed = self._run(operation)
            raw = [tool.model_dump(mode="json", exclude_none=True) for tool in listed.tools]
            self._trace.add(
                "note",
                f"MCP: tools/list from '{name}' ({len(raw)} tool(s))",
                json.dumps(raw, indent=2),
                server=name,
            )
            tools.extend(
                RemoteTool(
                    server=name,
                    name=tool["name"],
                    description=tool.get("description") or "",
                    input_schema=tool.get("input_schema") or {"type": "object", "properties": {}},
                    annotations=tool.get("annotations"),
                )
                for tool in raw
            )
        return tools

    def call_tool(self, server: str, name: str, arguments: dict[str, Any]) -> CallResult:
        """``tools/call``. Tool errors come back as results; protocol errors raise."""
        client = self._client(server)

        async def operation() -> Any:
            return await client.call_tool(name, arguments)

        result = self._run(operation)
        text = "\n".join(
            block.text for block in result.content if getattr(block, "type", "") == "text"
        )
        return CallResult(
            text=text, is_error=bool(result.is_error), structured=result.structured_content
        )

    def list_resources(self, server: str) -> list[dict[str, Any]]:
        client = self._client(server)

        async def operation() -> Any:
            return await client.list_resources()

        listed = self._run(operation)
        return [r.model_dump(mode="json", exclude_none=True) for r in listed.resources]

    def read_resource(self, server: str, uri: str) -> str:
        client = self._client(server)

        async def operation() -> Any:
            return await client.read_resource(uri)

        result = self._run(operation)
        return "\n".join(str(getattr(item, "text", "")) for item in result.contents)

    def list_prompts(self, server: str) -> list[dict[str, Any]]:
        client = self._client(server)

        async def operation() -> Any:
            return await client.list_prompts()

        listed = self._run(operation)
        return [p.model_dump(mode="json", exclude_none=True) for p in listed.prompts]
