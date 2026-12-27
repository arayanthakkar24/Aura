"""Provider selection and honest fallback logic (never pretends AI is active)."""

from __future__ import annotations

from app.core.config import AuraSettings
from app.providers.mock import BaseLLMProvider, MockProvider
from app.providers.ollama import OllamaProvider


def resolve_provider(settings: AuraSettings) -> BaseLLMProvider:
    """Resolve active LLM provider according to AuraSettings.

    - ``mock``: Explicit MockProvider (no health probe).
    - ``ollama``: Strict OllamaProvider (never hides offline/unavailable status).
    - ``auto``: Probe Ollama on loopback; use OllamaProvider ONLY if reachable and
      ``qwen3:1.7b`` is installed. Otherwise fall back transparently to MockProvider
      with ``fallback_active=True``.
    """
    if settings.provider == "mock":
        return MockProvider()

    ollama = OllamaProvider(
        host_url=settings.ollama_host,
        model=settings.ollama_model,
        num_ctx=settings.ollama_num_ctx,
        num_gpu=settings.ollama_num_gpu,
        think=settings.ollama_think,
        keep_alive=settings.ollama_keep_alive,
        temperature=settings.ollama_temperature,
        response_timeout_s=settings.ollama_timeout_seconds,
    )

    if settings.provider == "ollama":
        return ollama

    status = ollama.check_status_sync()
    if status.state in ("ollama_connected", "model_loaded", "generating"):
        return ollama

    return MockProvider(
        fallback_active=True,
        detail=f"Fallback to MockProvider: {status.detail}",
    )
