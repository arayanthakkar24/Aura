"""Fail-closed loopback authentication helpers (no keyless mode allowed)."""

from __future__ import annotations

import hmac
from collections.abc import Iterable

MIN_TOKEN_LENGTH = 32


def is_valid_server_token(token: str | None) -> bool:
    """Reject empty or weak session tokens at startup."""
    return bool(token and len(token) >= MIN_TOKEN_LENGTH)


def extract_bearer_token(authorization_header: str | None) -> str | None:
    """Extract token from an ``Authorization: Bearer <token>`` header."""
    if not authorization_header:
        return None
    scheme, sep, token = authorization_header.partition(" ")
    if not sep or scheme.lower() != "bearer" or not token or " " in token.strip():
        return None
    return token.strip()


def verify_bearer_token(presented: str | None, expected: str | None) -> bool:
    """Constant-time bearer verification. Fails closed if either token is missing."""
    if not presented or not expected:
        return False
    return hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8"))


def host_header_allowed(host_header: str | None, allowed_hosts: Iterable[str]) -> bool:
    """Validate HTTP Host header against explicit loopback hostnames (DNS-rebinding defense)."""
    if not host_header:
        return False
    raw = host_header.strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        if end == -1:
            return False
        hostname = raw[1:end]
        rest = raw[end + 1 :]
        if rest and not (rest.startswith(":") and rest[1:].isdigit()):
            return False
    else:
        host_part, sep, port_part = raw.partition(":")
        if sep and not port_part.isdigit():
            return False
        hostname = host_part
    return hostname in {h.lower() for h in allowed_hosts}
