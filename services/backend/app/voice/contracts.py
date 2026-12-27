"""Typed Pydantic contracts for Aura's offline Voice Foundation (no secrets, no raw PCM logs)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VoiceState = Literal[
    "disabled",
    "muted",
    "listening",
    "speech_detected",
    "silence_detected",
    "processing",
    "error",
]

MicConsentStatus = Literal["allow", "deny", "unknown"]


class AudioInputDevice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=256)
    name: str = Field(min_length=1, max_length=200)
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    channels: int = Field(default=1, ge=1, le=2)
    available: bool = True


class AudioOutputDevice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=256)
    name: str = Field(min_length=1, max_length=200)
    available: bool = True


class VoiceSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    state: VoiceState
    input_device_id: str | None = None
    started_at: str
    chunks_processed: int = Field(default=0, ge=0)
    speech_detected: bool = False


class VoiceStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: VoiceState
    voice_enabled: bool
    microphone_muted: bool
    wake_word_enabled: Literal[False] = False
    audio_recording_enabled: Literal[False] = False
    stt_available: Literal[False] = False
    tts_engine: Literal["windows_sapi_en_only", "unavailable"] = "unavailable"
    mic_consent: MicConsentStatus = "unknown"
    selected_input_device: str | None = None
    selected_output_device: str | None = None
    vad_model_present: bool = False
    vad_loaded: bool = False
    sapi_voices: list[str] = Field(default_factory=list)
    active_session: VoiceSession | None = None
    error: str | None = None


class VoiceDeviceListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inputs: list[AudioInputDevice]
    outputs: list[AudioOutputDevice]
    mic_consent: MicConsentStatus


class VoiceSelectDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=256)


class VadProcessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    samples: list[float] = Field(min_length=1, max_length=16_000)
    sample_rate: int = Field(default=16000, ge=8000, le=48000)


class VadProcessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: VoiceState
    speech_detected: bool
    silence_detected: bool
    samples_processed: int = Field(ge=0)


class SapiSpeakRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500)
    voice_name: str | None = Field(default=None, max_length=120)
    language: Literal["en"] = "en"


class SapiSpeakResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    started: bool
    voice_name: str
    engine: Literal["windows_sapi_en_only"] = "windows_sapi_en_only"
