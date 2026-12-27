"""Configuration for offline CPU-only Whisper STT inside Aura's existing voice subsystem."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

SttLanguage = Literal["auto", "en", "hi"]


class SttConfig(BaseSettings):
    """Privacy-first STT defaults: local CPU-only, transcribe (never translate), lazy load."""

    model_config = SettingsConfigDict(env_prefix="AURA_STT_", extra="ignore")

    model_dir: Path = Path(r"A:\AuraModels\speech\stt\sherpa-onnx-whisper-base")
    language: SttLanguage = "auto"
    task: Literal["transcribe"] = "transcribe"
    sample_rate: int = Field(default=16_000, ge=8_000, le=48_000)
    num_threads: int = Field(default=2, ge=1, le=4)
    max_audio_seconds: int = Field(default=15, ge=2, le=30)
    min_free_ram_gb: float = Field(default=1.0, ge=0.4, le=8.0)
    idle_unload_seconds: int = Field(default=120, ge=15, le=600)
