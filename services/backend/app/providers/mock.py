"""LLM provider interface, shared stream/health types, and deterministic MockProvider."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

ProviderState = Literal[
    "ollama_connected",
    "model_loaded",
    "generating",
    "offline",
    "model_unavailable",
    "mock_active",
]


class ProviderError(RuntimeError):
    """Base error raised by LLM providers."""


class ProviderOfflineError(ProviderError):
    """Local LLM runtime is unreachable on loopback."""


class ModelUnavailableError(ProviderError):
    """Local LLM runtime is reachable, but the required model is missing."""


class ProviderTimeoutError(ProviderError):
    """Local LLM request exceeded the configured timeout."""


@dataclass(frozen=True)
class ProviderHealthStatus:
    provider: str
    state: ProviderState
    model: str | None = None
    model_loaded: bool = False
    fallback_active: bool = False
    detail: str = ""


@dataclass(frozen=True)
class RawToolCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StreamChunk:
    token: str = ""
    done: bool = False
    cancelled: bool = False
    tool_calls: list[RawToolCall] = field(default_factory=list)


class BaseLLMProvider(ABC):
    """Uniform interface for local providers (Ollama and deterministic MockProvider)."""

    name: str

    @abstractmethod
    async def generate_reply(self, message: str, history: list[tuple[str, str]]) -> str:
        """Generate an assistant reply from user text and prior (role, content) pairs."""

    async def check_status(self) -> ProviderHealthStatus:
        return ProviderHealthStatus(
            provider=self.name,
            state="mock_active" if self.name == "mock" else "ollama_connected",
            model=None,
            model_loaded=False,
            fallback_active=False,
            detail="MockProvider active (no AI model loaded)." if self.name == "mock" else "",
        )

    async def stream_reply(
        self,
        message: str,
        history: list[tuple[str, str]],
        *,
        cancel_event: threading.Event | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[StreamChunk]:
        _ = tools
        if cancel_event is not None and cancel_event.is_set():
            yield StreamChunk(done=True, cancelled=True)
            return
        reply = await self.generate_reply(message, history)
        if cancel_event is not None and cancel_event.is_set():
            yield StreamChunk(done=True, cancelled=True)
            return
        yield StreamChunk(token=reply)
        yield StreamChunk(done=True)


class MockProvider(BaseLLMProvider):
    """Deterministic local mock provider for testing and explicit offline fallback."""

    name = "mock"

    def __init__(self, *, fallback_active: bool = False, detail: str = "") -> None:
        self._fallback_active = fallback_active
        self._detail = detail or (
            "Explicit fallback to MockProvider (Ollama unavailable)."
            if fallback_active
            else "MockProvider active (no AI model loaded)."
        )

    async def check_status(self) -> ProviderHealthStatus:
        return ProviderHealthStatus(
            provider=self.name,
            state="offline" if self._fallback_active else "mock_active",
            model=None,
            model_loaded=False,
            fallback_active=self._fallback_active,
            detail=self._detail,
        )

    async def generate_reply(self, message: str, history: list[tuple[str, str]]) -> str:
        normalized = " ".join(message.strip().lower().split())
        if normalized in ("hello", "hi", "hey", "hello aura", "hi aura", "hey aura"):
            return "Hello! I'm Aura, your local personal assistant. How can I help you?"
        if "privacy" in normalized or "data" in normalized:
            return (
                "Aura runs locally on 127.0.0.1 with zero telemetry and no cloud APIs. "
                "Note: this reply is from MockProvider (not the local AI model)."
            )
        if "status" in normalized or "model" in normalized:
            return (
                "I'm currently using MockProvider (no AI model is loaded in this session). "
                "Start local Ollama on 127.0.0.1:11434 with qwen3:1.7b to enable local AI."
            )
        if "help" in normalized:
            return (
                "Aura supports local chat, encrypted SQLCipher history search, "
                "risk-based tool approvals, and the floating HUD orb."
            )
        turns = max(1, (len(history) // 2) + 1)
        snippet = message.strip()[:160]
        return (
            f"[MockProvider · turn {turns}] You said: \"{snippet}\". "
            "No AI model or external API generated this reply."
        )
