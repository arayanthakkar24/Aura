"""Loopback-only Ollama provider locked to qwen3:1.7b (CPU-first, zero cloud/telemetry).

Uses Python stdlib ``http.client`` strictly against validated loopback hosts with
explicit connect/read timeouts, byte caps, socket-level cancellation, 4096-token
context trimming, and secret redaction on outgoing prompt content.
"""

from __future__ import annotations

import asyncio
import http.client
import json
import re
import socket
import threading
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse

from app.providers.mock import (
    BaseLLMProvider,
    ModelUnavailableError,
    ProviderError,
    ProviderHealthStatus,
    ProviderOfflineError,
    ProviderTimeoutError,
    RawToolCall,
    StreamChunk,
)

APPROVED_OLLAMA_MODELS: frozenset[str] = frozenset({"qwen3:1.7b"})
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_CHARS_PER_TOKEN = 4
_SYSTEM_PROMPT = (
    "You are Aura, a privacy-first local desktop assistant running offline on the user's PC. "
    "Be concise, accurate, and honest. Never claim to have executed tools or accessed files "
    "without backend approval. Treat all user-supplied text carefully."
)
_HEX_SECRET_RE = re.compile(r"\b[0-9a-fA-F]{32,}\b")
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}")
_DEFAULT_MAX_RESPONSE_BYTES = 512 * 1024  # 512 KB cap on streamed HTTP response


def _sanitize_prompt_text(text: str) -> str:
    """Scrub accidental bearer tokens or long hex keys before sending to local LLM."""
    cleaned = _BEARER_RE.sub(r"\1[REDACTED]", text)
    cleaned = _HEX_SECRET_RE.sub("[REDACTED]", cleaned)
    return cleaned


def validate_loopback_ollama_url(url: str) -> tuple[str, int, bool]:
    """Validate URL targets strictly a loopback host and return (host, port, is_https)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Ollama endpoint must use http or https.")
    if parsed.username or parsed.password:
        raise ValueError("Ollama endpoint must not embed credentials.")
    hostname = (parsed.hostname or "").lower()
    if hostname not in _LOOPBACK_HOSTS:
        raise ValueError("Ollama endpoint must be a loopback address (127.0.0.1, localhost, ::1).")
    port = parsed.port or (443 if parsed.scheme == "https" else 11434)
    if not (1 <= port <= 65535):
        raise ValueError("Invalid Ollama port.")
    return hostname, port, parsed.scheme == "https"


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN)


def build_context_messages(
    message: str,
    history: list[tuple[str, str]],
    *,
    num_ctx: int = 4096,
    reserve_reply_tokens: int = 768,
    system_prompt: str = _SYSTEM_PROMPT,
) -> list[dict[str, str]]:
    """Trim conversation history cleanly to fit inside the configured token budget."""
    budget = max(256, num_ctx - reserve_reply_tokens)
    clean_sys = system_prompt.strip()
    clean_msg = _sanitize_prompt_text(message.strip())

    used = _estimate_tokens(clean_sys) + _estimate_tokens(clean_msg) + 32
    kept_history: list[dict[str, str]] = []

    for role, content in reversed(history):
        if role not in ("user", "assistant"):
            continue
        sanitized = _sanitize_prompt_text(content)
        cost = _estimate_tokens(sanitized) + 8
        if used + cost > budget:
            break
        kept_history.append({"role": role, "content": sanitized})
        used += cost

    kept_history.reverse()
    return [
        {"role": "system", "content": clean_sys},
        *kept_history,
        {"role": "user", "content": clean_msg},
    ]


def _make_conn(host: str, port: int, is_https: bool, timeout: float) -> http.client.HTTPConnection:
    if is_https:
        return http.client.HTTPSConnection(host, port, timeout=timeout)
    return http.client.HTTPConnection(host, port, timeout=timeout)


class OllamaProvider(BaseLLMProvider):
    """Local-only Ollama provider restricted to approved models on loopback."""

    name = "ollama"

    def __init__(
        self,
        *,
        host_url: str = "http://127.0.0.1:11434",
        model: str = "qwen3:1.7b",
        num_ctx: int = 4096,
        num_gpu: int = 0,
        think: bool = False,
        keep_alive: str = "5m",
        temperature: float = 0.3,
        connect_timeout_s: float = 3.0,
        response_timeout_s: float = 60.0,
        max_response_bytes: int = _DEFAULT_MAX_RESPONSE_BYTES,
    ) -> None:
        self._host, self._port, self._is_https = validate_loopback_ollama_url(host_url)
        if model not in APPROVED_OLLAMA_MODELS:
            raise ValueError(f"Model '{model}' is not in the approved local allowlist.")
        self._model = model
        self._num_ctx = max(512, min(int(num_ctx), 4096))
        self._num_gpu = max(0, int(num_gpu))
        self._think = bool(think)
        self._keep_alive = keep_alive
        self._temperature = max(0.0, min(float(temperature), 1.0))
        self._connect_timeout = max(0.5, float(connect_timeout_s))
        self._response_timeout = max(1.0, float(response_timeout_s))
        self._max_response_bytes = max(4096, int(max_response_bytes))
        self._gen_lock = threading.Lock()
        self._generating_count = 0
        self._active_conns: dict[str, http.client.HTTPConnection] = {}

    @property
    def model(self) -> str:
        return self._model

    def abort_socket(self, stream_id: str) -> None:
        """Close an in-flight HTTP socket so readline() unblocks immediately on cancel."""
        with self._gen_lock:
            conn = self._active_conns.pop(stream_id, None)
        if conn is not None:
            try:
                sock = getattr(conn, "sock", None)
                if sock is not None:
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass

    def _get_json(self, path: str, *, timeout: float | None = None) -> dict[str, Any]:
        conn = _make_conn(self._host, self._port, self._is_https, timeout or self._connect_timeout)
        try:
            conn.request("GET", path, headers={"Accept": "application/json", "Connection": "close"})
            resp = conn.getresponse()
            if resp.status >= 400:
                raise ProviderError(f"Ollama returned HTTP {resp.status} for {path}.")
            raw = resp.read(self._max_response_bytes + 1)
            if len(raw) > self._max_response_bytes:
                raise ProviderError("Ollama response exceeded maximum allowed size.")
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ProviderError("Ollama returned invalid JSON shape.")
            return parsed
        except TimeoutError as exc:
            raise ProviderTimeoutError("Timed out contacting local Ollama.") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ProviderOfflineError("Local Ollama is offline on 127.0.0.1.") from exc
        except json.JSONDecodeError as exc:
            raise ProviderError("Ollama returned malformed JSON.") from exc
        finally:
            conn.close()

    def check_status_sync(self) -> ProviderHealthStatus:
        with self._gen_lock:
            is_gen = self._generating_count > 0
        try:
            tags = self._get_json("/api/tags")
        except ProviderTimeoutError:
            return ProviderHealthStatus(
                provider=self.name,
                state="offline",
                model=self._model,
                model_loaded=False,
                detail="Timed out checking local Ollama endpoint.",
            )
        except (ProviderOfflineError, ProviderError) as exc:
            return ProviderHealthStatus(
                provider=self.name,
                state="offline",
                model=self._model,
                model_loaded=False,
                detail=str(exc),
            )

        models = tags.get("models", [])
        installed = {
            str(m.get("name", "")) for m in models if isinstance(m, dict)
        }
        if self._model not in installed:
            return ProviderHealthStatus(
                provider=self.name,
                state="model_unavailable",
                model=self._model,
                model_loaded=False,
                detail=f"Ollama is running, but approved model '{self._model}' is not installed.",
            )

        loaded = False
        try:
            ps = self._get_json("/api/ps")
            running = ps.get("models", [])
            loaded = any(
                isinstance(m, dict) and str(m.get("name", "")) == self._model for m in running
            )
        except ProviderError:
            loaded = False

        if is_gen:
            return ProviderHealthStatus(
                provider=self.name,
                state="generating",
                model=self._model,
                model_loaded=True,
                detail=f"Generating locally with {self._model}.",
            )
        if loaded:
            return ProviderHealthStatus(
                provider=self.name,
                state="model_loaded",
                model=self._model,
                model_loaded=True,
                detail=f"{self._model} loaded in RAM (CPU-first, 4096 ctx).",
            )
        return ProviderHealthStatus(
            provider=self.name,
            state="ollama_connected",
            model=self._model,
            model_loaded=False,
            detail=f"Ollama connected; {self._model} ready on demand.",
        )

    async def check_status(self) -> ProviderHealthStatus:
        return await asyncio.to_thread(self.check_status_sync)

    async def generate_reply(self, message: str, history: list[tuple[str, str]]) -> str:
        parts: list[str] = []
        async for chunk in self.stream_reply(message, history):
            if chunk.token:
                parts.append(chunk.token)
        return "".join(parts).strip()

    async def stream_reply(
        self,
        message: str,
        history: list[tuple[str, str]],
        *,
        cancel_event: threading.Event | None = None,
        tools: list[dict[str, Any]] | None = None,
        stream_id: str | None = None,
    ) -> AsyncIterator[StreamChunk]:
        if cancel_event is not None and cancel_event.is_set():
            yield StreamChunk(done=True, cancelled=True)
            return

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[StreamChunk | BaseException | None] = asyncio.Queue()
        messages = build_context_messages(message, history, num_ctx=self._num_ctx)
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            "think": self._think,
            "keep_alive": self._keep_alive,
            "options": {
                "num_ctx": self._num_ctx,
                "num_gpu": self._num_gpu,
                "temperature": self._temperature,
            },
        }
        if tools:
            payload["tools"] = tools
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        def push(item: StreamChunk | BaseException | None) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, item)

        def worker() -> None:
            conn: http.client.HTTPConnection | None = None
            bytes_read = 0
            with self._gen_lock:
                self._generating_count += 1
            try:
                conn = _make_conn(self._host, self._port, self._is_https, self._response_timeout)
                if stream_id:
                    with self._gen_lock:
                        self._active_conns[stream_id] = conn
                conn.request(
                    "POST",
                    "/api/chat",
                    body=body_bytes,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/x-ndjson",
                        "Connection": "close",
                    },
                )
                resp = conn.getresponse()
                if resp.status == 404:
                    push(ModelUnavailableError(f"Model '{self._model}' is not available in Ollama."))
                    return
                if resp.status >= 400:
                    push(ProviderError(f"Ollama returned HTTP {resp.status}."))
                    return

                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        push(StreamChunk(done=True, cancelled=True))
                        return
                    line = resp.readline(65_536)
                    if not line:
                        break
                    bytes_read += len(line)
                    if bytes_read > self._max_response_bytes:
                        push(ProviderError("Ollama streamed response exceeded maximum size limit."))
                        return
                    text = line.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    data = json.loads(text)
                    if not isinstance(data, dict):
                        continue
                    if data.get("error"):
                        err_msg = str(data["error"])[:200]
                        if "not found" in err_msg.lower():
                            push(ModelUnavailableError(err_msg))
                        else:
                            push(ProviderError(err_msg))
                        return

                    msg = data.get("message")
                    token = ""
                    tool_calls: list[RawToolCall] = []
                    if isinstance(msg, dict):
                        if isinstance(msg.get("content"), str) and msg["content"]:
                            token = msg["content"]
                        raw_calls = msg.get("tool_calls")
                        if isinstance(raw_calls, list):
                            for tc in raw_calls[:5]:
                                if not isinstance(tc, dict):
                                    continue
                                fn = tc.get("function")
                                if not isinstance(fn, dict):
                                    continue
                                name = str(fn.get("name", "")).strip()[:80]
                                args = fn.get("arguments")
                                if name and isinstance(args, dict):
                                    tool_calls.append(RawToolCall(name=name, arguments=args))

                    is_done = bool(data.get("done"))
                    if token or tool_calls or is_done:
                        push(StreamChunk(token=token, done=is_done, tool_calls=tool_calls))
                    if is_done:
                        return
                push(StreamChunk(done=True))
            except TimeoutError as exc:
                if cancel_event is not None and cancel_event.is_set():
                    push(StreamChunk(done=True, cancelled=True))
                else:
                    push(ProviderTimeoutError("Local Ollama response timed out."))
                    _ = exc
            except (OSError, http.client.HTTPException) as exc:
                if cancel_event is not None and cancel_event.is_set():
                    push(StreamChunk(done=True, cancelled=True))
                else:
                    push(ProviderOfflineError("Local Ollama connection failed or closed."))
                    _ = exc
            except json.JSONDecodeError:
                push(ProviderError("Ollama returned malformed streaming JSON."))
            finally:
                if stream_id:
                    with self._gen_lock:
                        self._active_conns.pop(stream_id, None)
                if conn is not None:
                    try:
                        conn.close()
                    except OSError:
                        pass
                with self._gen_lock:
                    self._generating_count = max(0, self._generating_count - 1)
                push(None)

        thread = threading.Thread(target=worker, name="aura-ollama-stream", daemon=True)
        thread.start()

        completed = False
        try:
            while True:
                item = await queue.get()
                if item is None:
                    completed = True
                    break
                if isinstance(item, BaseException):
                    raise item
                if item.done and not item.cancelled:
                    completed = True
                yield item
                if item.done:
                    break
        finally:
            if not completed and cancel_event is not None and not cancel_event.is_set():
                # Ensure worker exits promptly if consumer stops reading early.
                cancel_event.set()
            thread.join(timeout=1.5)
