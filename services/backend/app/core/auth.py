"""Fail-closed loopback authentication placeholders (no keyless mode allowed)."""

from __future__ import annotations

import hmac


def verify_bearer_token(presented: str | None, expected: str | None) -> bool:
    """Constant-time bearer verification. Fails closed if either token is missing."""
    if not presented or not expected:
        return False
    return hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8"))
