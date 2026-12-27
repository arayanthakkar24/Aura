"""Non-secret runtime configuration for Aura (loopback and local-first defaults)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class AuraSettings(BaseSettings):
    """Environment-backed configuration. Secrets MUST live in Windows Credential Manager."""

    model_config = SettingsConfigDict(env_prefix="AURA_", extra="ignore")

    host: Literal["127.0.0.1", "::1"] = "127.0.0.1"
    port: int = Field(default=47821, ge=1024, le=65535)
    data_dir: Path = Path(r"A:\AuraData")
    models_dir: Path = Path(r"A:\AuraModels")
    sqlite_filename: str = "aura.db"
    provider: Literal["mock", "ollama"] = "mock"
    ollama_host: str = "http://127.0.0.1:11434"
    cloud_enabled: Literal[False] = False
    telemetry_enabled: Literal[False] = False
    ticket_ttl_seconds: int = Field(default=90, ge=15, le=300)
    allow_shell_exec: Literal[False] = False

    @field_validator("ollama_host")
    @classmethod
    def validate_ollama_loopback(cls, value: str) -> str:
        """Reject non-loopback hosts (including 0.0.0.0) and non-HTTP(S) schemes."""
        parsed = urlparse(value.strip())
        if parsed.scheme not in ("http", "https"):
            raise ValueError("ollama_host must use http or https scheme")
        hostname = (parsed.hostname or "").lower()
        if hostname not in _LOOPBACK_HOSTS:
            raise ValueError("ollama_host must target a loopback host (127.0.0.1, localhost, or ::1)")
        if parsed.username or parsed.password:
            raise ValueError("ollama_host must not embed credentials")
        return value.strip().rstrip("/")
