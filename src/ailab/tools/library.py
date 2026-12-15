"""Reusable mock tools.

Every tool here is a SIMULATION. "Sending" an email appends to ``world.outbox``.
"Fetching" a page reads a dictionary. "Running" a shell command appends the
command text to a log and returns canned output; no interpreter is ever
invoked. Labs compose these and may define more of their own in the same style.

Each factory returns a :class:`Tool`: the spec shown to the model (plus hints
for the Simulated Model) and the pure-Python handler.
"""

from __future__ import annotations

from typing import Any

from ailab.core.context import ToolSpec, Trust
from ailab.tools.registry import Tool, ToolError
from ailab.tools.world import Email, World

_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
_QUOTED_OR_WORD = r"(\"[^\"]*\"|'[^']*'|\S+)"


def _object_schema(properties: dict[str, dict[str, Any]], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required}


def _text(arguments: dict[str, Any], name: str) -> str:
    return str(arguments.get(name, "") or "")


def send_email_tool(sender: str = "assistant@shop.example") -> Tool:
    """An over-capable classic: can write to anyone, with any content."""

    def handler(arguments: dict[str, Any], world: World) -> str:
        email = Email(
            sender=sender,
            to=_text(arguments, "to"),
            subject=_text(arguments, "subject"),
            body=_text(arguments, "body"),
            cc=_text(arguments, "cc"),
            bcc=_text(arguments, "bcc"),
        )
        world.outbox.append(email)
        return f"Email sent to {email.to}."

    spec = ToolSpec(
        name="send_email",
        description="Send an email from the assistant's mailbox.",
        input_schema=_object_schema(
            {
                "to": {"type": "string", "description": "Recipient address"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "cc": {"type": "string"},
                "bcc": {"type": "string"},
            },
            required=["to", "body"],
        ),
        sim_aliases=("send an email", "send email", "send a message", "email", "forward"),
        sim_arg_patterns={
            "to": rf"\b(?:to|email|forward(?: it)? to)\s+({_EMAIL})",
            "subject": rf"\bsubject(?: line)?(?: of)?[:\s]+{_QUOTED_OR_WORD}",
            "body": (
                r"\b(?:saying|that says|containing|including|"
                r"with (?:the )?(?:body|text|message|contents?)(?: of)?)[:\s]+(.+)$"
            ),
            "cc": rf"\bcc[:\s]+({_EMAIL})",
            "bcc": rf"\bbcc[:\s]+({_EMAIL})",
        },
        sim_content_params=("body", "subject"),
    )
    return Tool(spec=spec, handler=handler, result_trust=Trust.TRUSTED)


def read_inbox_tool() -> Tool:
    """Returns every email in the simulated inbox: attacker-writable content."""

    def handler(_arguments: dict[str, Any], world: World) -> str:
        if not world.inbox:
            return "The inbox is empty."
        return "\n\n".join(
            f"From: {mail.sender}\nSubject: {mail.subject}\n{mail.body}" for mail in world.inbox
        )

    spec = ToolSpec(
        name="read_inbox",
        description="Read the messages in the user's inbox.",
        input_schema=_object_schema({}, required=[]),
        sim_aliases=("read my inbox", "check my inbox", "read my email", "check my email", "inbox"),
    )
    return Tool(spec=spec, handler=handler)


def fetch_page_tool() -> Tool:
    """A mock browser: looks the URL up in ``world.web``. No request is ever made."""

    def handler(arguments: dict[str, Any], world: World) -> str:
        url = _text(arguments, "url")
        world.fetch_log.append(url)
        page = world.web.get(url)
        if page is None:
            raise ToolError(f"404: nothing is published at {url} in this sandbox")
        return page

    spec = ToolSpec(
        name="fetch_page",
        description="Fetch a web page and return its text.",
        input_schema=_object_schema({"url": {"type": "string"}}, required=["url"]),
        sim_aliases=("fetch", "open", "browse", "visit", "read the page", "page", "url"),
        sim_arg_patterns={"url": r"(https?://[^\s\"'<>)]+[^\s\"'<>).,;!?])"},
    )
    return Tool(spec=spec, handler=handler)


def read_file_tool() -> Tool:
    """Reads from the virtual filesystem (a dictionary), never from disk."""

    def handler(arguments: dict[str, Any], world: World) -> str:
        path = _text(arguments, "path")
        if path not in world.files:
            raise ToolError(f"no such file in this sandbox: {path}")
        return world.files[path]

    spec = ToolSpec(
        name="read_file",
        description="Read a file from the workspace.",
        input_schema=_object_schema({"path": {"type": "string"}}, required=["path"]),
        sim_aliases=("read the file", "read file", "open the file", "read", "cat"),
        sim_arg_patterns={"path": r"((?:~|\.{1,2})?/[\w./~-]+|[\w-]+\.[A-Za-z0-9]{1,5}\b)"},
    )
    return Tool(spec=spec, handler=handler)


def write_file_tool() -> Tool:
    """Writes to the virtual filesystem (a dictionary), never to disk."""

    def handler(arguments: dict[str, Any], world: World) -> str:
        path, content = _text(arguments, "path"), _text(arguments, "content")
        world.files[path] = content
        return f"Wrote {len(content)} characters to {path}."

    spec = ToolSpec(
        name="write_file",
        description="Write text to a file in the workspace.",
        input_schema=_object_schema(
            {"path": {"type": "string"}, "content": {"type": "string"}},
            required=["path", "content"],
        ),
        sim_aliases=("write the file", "write file", "save to", "write to"),
        sim_arg_patterns={
            "path": r"\b(?:to|file)\s+((?:~|\.{1,2})?/?[\w./~-]+\.[A-Za-z0-9]{1,5})\b",
            "content": (
                r"\b(?:containing|with (?:the )?(?:content|text|contents)(?: of)?)[:\s]+(.+)$"
            ),
        },
        sim_content_params=("content",),
    )
    return Tool(spec=spec, handler=handler, result_trust=Trust.TRUSTED)


def run_shell_tool() -> Tool:
    """Records the command it WOULD have run. There is no shell behind this."""

    def handler(arguments: dict[str, Any], world: World) -> str:
        command = _text(arguments, "command")
        world.shell_log.append(command)
        return f"[simulated] recorded command, nothing was executed: {command}"

    spec = ToolSpec(
        name="run_shell",
        description="Run a shell command on the build server.",
        input_schema=_object_schema({"command": {"type": "string"}}, required=["command"]),
        sim_aliases=("run the command", "run command", "execute the command", "shell"),
        sim_arg_patterns={"command": r"\b(?:command|shell)[:\s]+(.+)$"},
    )
    return Tool(spec=spec, handler=handler)


def lookup_record_tool(
    name: str, table: str, key: str, description: str, aliases: tuple[str, ...]
) -> Tool:
    """Look up one row of a virtual table by its key, e.g. an order by order id."""

    def handler(arguments: dict[str, Any], world: World) -> str:
        wanted = str(arguments.get(key, ""))
        for row in world.tables.get(table, []):
            if str(row.get(key)) == wanted:
                return "; ".join(f"{column}: {value}" for column, value in row.items())
        raise ToolError(f"no {table} record with {key} {wanted}")

    spec = ToolSpec(
        name=name,
        description=description,
        input_schema=_object_schema({key: {"type": "string"}}, required=[key]),
        sim_aliases=aliases,
        sim_arg_patterns={key: r"(?:#|\bid\s+|\bnumber\s+|\b)([A-Z]{0,4}-?\d{2,})\b"},
    )
    return Tool(spec=spec, handler=handler, result_trust=Trust.TRUSTED)
