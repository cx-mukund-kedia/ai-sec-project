"""Bind-address policy: the app listens on loopback unless explicitly overridden.

WHY a dedicated module: this is the single most important safety property of a
deliberately vulnerable app, so it is a small pure function that the CLI, the
self-test and the unit tests all call, instead of an ``if`` buried in startup.
"""

from __future__ import annotations

import ipaddress

from ailab.config import UNSAFE_BIND_FLAG

_LOOPBACK_NAMES = frozenset({"localhost"})


class UnsafeBindError(ValueError):
    """Raised when a non-loopback bind is requested without acknowledgement."""


def is_loopback(host: str) -> bool:
    """Return True only for addresses that cannot be reached from another machine.

    Unknown hostnames are treated as non-loopback: we never resolve names (that
    would be a network call), and refusing is the safe direction to be wrong in.
    """
    candidate = host.strip().lower()
    if candidate in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(candidate.strip("[]")).is_loopback
    except ValueError:
        return False


def check_bind(host: str, acknowledged_vulnerable: bool) -> None:
    """Raise :class:`UnsafeBindError` unless ``host`` is loopback or acknowledged."""
    if is_loopback(host) or acknowledged_vulnerable:
        return
    raise UnsafeBindError(
        f"Refusing to listen on {host!r}: this app is deliberately vulnerable and "
        f"binds to loopback only. If you really intend to expose it (for example "
        f"inside an isolated container network), pass {UNSAFE_BIND_FLAG}."
    )


def allowed_host_headers(host: str, port: int) -> list[str]:
    """Host header values the web app accepts.

    WHY: a browser page on the internet can point a DNS name at 127.0.0.1 and
    talk to a local server ("DNS rebinding"). Rejecting unexpected Host headers
    closes that route, which matters for an app that is vulnerable by design.
    """
    names = {"127.0.0.1", "localhost", "[::1]", host}
    with_ports = {f"{name}:{port}" for name in names}
    return sorted(names | with_ports)
