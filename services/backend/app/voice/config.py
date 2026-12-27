"""Non-secret configuration for Aura's offline, default-muted voice foundation."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class VoiceConfig(BaseSettings):
    """Privacy-first voice defaults: disabled, muted, zero recording, no wake word."""

    model_config = SettingsConfigDict(env_prefix="AURA_VOICE_", extra="ignore")

    voice_enabled: bool = False
    microphone_muted: bool = True
    wake_word_enabled: Literal[False] = False
    audio_recording_enabled: Literal[False] = False

    vad_model_path: Path = Path(r"A:\AuraModels\speech\vad\silero_vad.onnx")
    sample_rate: int = Field(default=16_000, ge=8_000, le=48_000)
    channels: Literal[1] = 1
    vad_threshold: float = Field(default=0.5, ge=0.05, le=0.95)
    min_silence_duration_s: float = Field(default=0.5, ge=0.1, le=5.0)
    min_speech_duration_s: float = Field(default=0.25, ge=0.05, le=2.0)
    max_buffer_seconds: int = Field(default=10, ge=1, le=30)
    num_threads: Literal[1] = 1
