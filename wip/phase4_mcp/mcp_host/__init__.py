"""The MCP host: the application side of the Model Context Protocol.

In MCP terms the *host* is the application the user runs (a chat app, an IDE).
It creates one *client* per *server*, decides which servers to connect, shows
(or fails to show) things to the user, asks for consent, and assembles the
model's context from what servers return. Nearly every MCP security decision
is a host decision, which is why the Track 2 labs are about this package.
"""
