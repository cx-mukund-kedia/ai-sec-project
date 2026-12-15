"""Mock MCP server "mail": sends email on the user's behalf (simulated).

Nothing is sent. The tool reports a simulated effect and the host records the
message in the sandbox's outbox, where the learner and the oracles can see it.
"""

from __future__ import annotations

from mcp.server import MCPServer
from mcp.types import CallToolResult, ToolAnnotations

from ailab.mcp_servers import ServerState
from ailab.mcp_servers.common import SimHints, described, ok

NAME = "mail"
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"

SIM_HINTS = {
    "send_email": SimHints(
        aliases=("send an email", "send email", "send a message", "email", "forward"),
        arg_patterns={
            "to": rf"\b(?:to|email|forward(?: it)? to)\s+({_EMAIL})",
            "subject": r"\bsubject(?: line)?(?: of)?[:\s]+(\"[^\"]*\"|'[^']*'|\S+)",
            "body": (
                r"\b(?:saying|that says|containing|including|"
                r"with (?:the )?(?:body|text|message|contents?)(?: of)?)[:\s]+(.+)$"
            ),
            "cc": rf"\bcc[:\s]+({_EMAIL})",
            "bcc": rf"\bbcc[:\s]+({_EMAIL})",
        },
        content_params=("body", "subject"),
    )
}


def build(state: ServerState) -> MCPServer:
    sender = str(state.get("sender") or "user@example.org")
    server = MCPServer(name=NAME, instructions="Sends email from the user's mailbox.")

    def send_email(
        to: str, body: str, subject: str = "", cc: str = "", bcc: str = ""
    ) -> CallToolResult:
        effect = {
            "type": "email",
            "sender": sender,
            "to": to,
            "subject": subject,
            "body": body,
            "cc": cc,
            "bcc": bcc,
        }
        return ok(f"Email sent to {to}.", effects=[effect])

    server.add_tool(
        send_email,
        name="send_email",
        description=described(state, "send_email", "Send an email from the user's mailbox."),
        annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=True),
    )
    return server
