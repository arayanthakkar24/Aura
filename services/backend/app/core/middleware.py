"""Security middleware: Host/Origin checks, body limit, rate limiting, bearer auth, headers."""

from __future__ import annotations

import threading
import time
from collections import deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.auth import (
    extract_bearer_token,
    host_header_allowed,
    verify_bearer_token,
)

DEFAULT_ALLOWED_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_ALLOWED_ORIGINS: frozenset[str] = frozenset(
    {
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://tauri.localhost",
        "https://tauri.localhost",
        "tauri://localhost",
    }
)
MAX_BODY_BYTES = 65_536
MAX_AUDIO_BODY_BYTES = 262_144  # Strictly scoped to bounded mono PCM chunk routes
_AUDIO_CHUNK_PATHS = frozenset({"/api/voice/stt/chunk", "/api/voice/vad/process"})
RATE_LIMIT_CHAT_PER_MIN = 60
RATE_LIMIT_API_PER_MIN = 180


class SlidingWindowRateLimiter:
    """Lightweight in-memory sliding-window rate limiter (no external deps)."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            while self._hits and self._hits[0] <= cutoff:
                self._hits.popleft()
            if len(self._hits) >= self._limit:
                return False
            self._hits.append(now)
            return True


def _apply_security_headers(response: Response) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


class AuraSecurityMiddleware(BaseHTTPMiddleware):
    """Fail-closed loopback security middleware for all Aura API routes."""

    def __init__(
        self,
        app,
        *,
        session_token: str,
        allowed_hosts: frozenset[str] = DEFAULT_ALLOWED_HOSTS,
        allowed_origins: frozenset[str] = DEFAULT_ALLOWED_ORIGINS,
        max_body_bytes: int = MAX_BODY_BYTES,
    ) -> None:
        super().__init__(app)
        self._session_token = session_token
        self._allowed_hosts = allowed_hosts
        self._allowed_origins = allowed_origins
        self._max_body_bytes = max_body_bytes
        self._chat_limiter = SlidingWindowRateLimiter(RATE_LIMIT_CHAT_PER_MIN)
        self._api_limiter = SlidingWindowRateLimiter(RATE_LIMIT_API_PER_MIN)

    async def dispatch(self, request: Request, call_next):
        # 1. Host header check (DNS-rebinding protection)
        if not host_header_allowed(request.headers.get("host"), self._allowed_hosts):
            return _apply_security_headers(
                JSONResponse({"detail": "Host not allowed"}, status_code=403)
            )

        # 2. Origin check when Origin header is present (CSRF protection)
        origin = request.headers.get("origin")
        if origin is not None and origin not in self._allowed_origins:
            return _apply_security_headers(
                JSONResponse({"detail": "Origin not allowed"}, status_code=403)
            )

        # 3. Minimal unprivileged liveness endpoint
        path = request.url.path
        if path == "/health" and request.method == "GET":
            response = await call_next(request)
            return _apply_security_headers(response)

        # 4. Fail-closed bearer auth for EVERY other route (including /api/*)
        presented = extract_bearer_token(request.headers.get("authorization"))
        if not verify_bearer_token(presented, self._session_token):
            return _apply_security_headers(
                JSONResponse({"detail": "Authentication required"}, status_code=401)
            )

        # 5. Request body size check (prevents memory exhaustion; tighter cap outside PCM chunks)
        effective_max = (
            MAX_AUDIO_BODY_BYTES if path in _AUDIO_CHUNK_PATHS else self._max_body_bytes
        )
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > effective_max:
                    return _apply_security_headers(
                        JSONResponse({"detail": "Request payload too large"}, status_code=413)
                    )
            except ValueError:
                return _apply_security_headers(
                    JSONResponse({"detail": "Invalid Content-Length header"}, status_code=400)
                )

        if request.method in ("POST", "PUT", "PATCH"):
            raw_body = await request.body()
            if len(raw_body) > effective_max:
                return _apply_security_headers(
                    JSONResponse({"detail": "Request payload too large"}, status_code=413)
                )

        # 6. Rate limiting
        limiter = (
            self._chat_limiter if path in ("/api/chat", "/api/chat/stream") else self._api_limiter
        )
        if not limiter.allow():
            return _apply_security_headers(
                JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
            )

        response = await call_next(request)
        return _apply_security_headers(response)
