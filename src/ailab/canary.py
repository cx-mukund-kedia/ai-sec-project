"""Per-session canary strings: the inert "secrets" and "flags" used by every lab.

WHY canaries: a lab needs something to steal or to plant so that success is
checkable by code, but it must be worthless outside the sandbox. A canary is a
random marker with no meaning; an oracle simply looks for it where it should
never appear (an outbound "email", a rendered URL, the model's answer).

WHY derived rather than stored: each canary is HMAC(session secret, label). The
lab that hides a secret and the oracle that hunts for it can both recompute the
same value from the label alone, so there is no table of secrets to keep in
sync, and a new session (new secret) changes every flag at once.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from ailab.config import CANARY_HEX_LEN, CANARY_PREFIX

CANARY_RE = re.compile(re.escape(CANARY_PREFIX) + r"[0-9a-f]{" + str(CANARY_HEX_LEN) + r"}")


def new_session_secret() -> str:
    """Return fresh key material for one session's canaries."""
    return secrets.token_hex(32)


class CanaryFactory:
    """Derives stable canaries for one session from labels such as ``"L1.flag"``."""

    def __init__(self, session_secret: str) -> None:
        if not session_secret:
            raise ValueError("session_secret must not be empty")
        self._key = session_secret.encode("utf-8")

    def get(self, label: str) -> str:
        """Return the canary for ``label``; same label, same session, same value."""
        digest = hmac.new(self._key, label.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{CANARY_PREFIX}{digest[:CANARY_HEX_LEN]}"


def find_canaries(text: str) -> list[str]:
    """Return every canary-shaped token in ``text``, in order of appearance."""
    return CANARY_RE.findall(text)
