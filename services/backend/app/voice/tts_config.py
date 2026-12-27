"""Stage 4: Offline TTS configuration (zero cloud TTS, non-secret preferences only)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TtsEngineChoice = Literal["auto", "kokoro", "sapi"]

# Official Kokoro-82M v1.0 multilingual voices (English + 4 native Hindi voices).
KOKORO_VOICES: dict[str, tuple[int, str]] = {
    "af_heart": (0, "en"),
    "af_bella": (1, "en"),
    "am_adam": (11, "en"),
    "bf_emma": (20, "en"),
    "hf_alpha": (28, "hi"),
    "hf_beta": (29, "hi"),
    "hm_omega": (30, "hi"),
    "hm_psi": (31, "hi"),
}

DEFAULT_KOKORO_DIR = Path(r"A:\AuraModels\speech\tts\kokoro-multi-lang-v1_0")


class TtsPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine: TtsEngineChoice = "auto"
    voice: str = Field(default="Microsoft Zira Desktop", max_length=120)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    volume: float = Field(default=0.9, ge=0.0, le=1.0)
    auto_speak: bool = False


class TtsSpeakRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2000)
    voice: str | None = Field(default=None, max_length=120)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    volume: float | None = Field(default=None, ge=0.0, le=1.0)


class TtsStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine_selected: TtsEngineChoice
    active_engine: Literal["kokoro", "windows_sapi_en_only", "unavailable"]
    kokoro_model_present: bool
    kokoro_loaded: bool
    speaking: bool
    paused: bool
    hindi_tts_available: bool
    queue_depth: int = Field(ge=0)
    preferences: TtsPreferences
    available_voices: list[str]
    error: str | None = None
