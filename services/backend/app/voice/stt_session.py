"""Pydantic contracts & ephemeral session buffer for Push-to-Talk STT (zero disk audio)."""

from __future__ import annotations

import threading
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.voice.errors import AudioBufferOverflowError, VoiceError
from app.voice.privacy import zeroize_pcm_buffer
from app.voice.stt_config import SttLanguage

SttUiState = Literal[
    "muted",
    "listening",
    "speech_detected",
    "transcribing",
    "completed",
    "error",
]


class SttStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: SttUiState
    model_name: str = "sherpa-onnx-whisper-base"
    model_present: bool
    model_loaded: bool
    quantized_int8: bool
    language: SttLanguage
    buffered_seconds: float = Field(ge=0.0)
    speech_detected: bool = False
    last_transcript: str = ""
    last_detected_language: str = ""
    last_inference_ms: float = 0.0
    error: str | None = None


class SttChunkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    samples: list[float] = Field(min_length=1, max_length=16_000)
    sample_rate: int = Field(default=16_000, ge=8_000, le=48_000)


class SttChunkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: SttUiState
    speech_detected: bool
    buffered_seconds: float = Field(ge=0.0)
    preview: str = ""


class SttTranscribeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: SttLanguage | None = None


class SttTranscribeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: SttUiState
    text: str
    language: str
    duration_seconds: float = Field(ge=0.0)
    inference_ms: float = Field(ge=0.0)


class SttSession:
    """Bounded ephemeral mono float PCM buffer for one Push-to-Talk utterance."""

    def __init__(self, *, max_seconds: int = 15, sample_rate: int = 16_000) -> None:
        self._lock = threading.Lock()
        self._sample_rate = sample_rate
        self._max_samples = max(1, int(max_seconds)) * sample_rate
        self._buffer: list[float] = []
        self._active = False
        self._speech_seen = False

    def start(self) -> None:
        with self._lock:
            zeroize_pcm_buffer(self._buffer)
            self._active = True
            self._speech_seen = False

    def append(self, samples: list[float], sample_rate: int, *, speech_detected: bool) -> float:
        if sample_rate not in (8000, 16000, 48000):
            raise VoiceError(f"Unsupported audio sample rate: {sample_rate} Hz.")
        pcm = samples
        if sample_rate != self._sample_rate:
            ratio = self._sample_rate / sample_rate
            out_len = max(1, int(len(samples) * ratio))
            pcm = [samples[min(len(samples) - 1, int(i / ratio))] for i in range(out_len)]
        with self._lock:
            if not self._active:
                raise VoiceError("Push-to-Talk STT session is not active.")
            if len(self._buffer) + len(pcm) > self._max_samples:
                zeroize_pcm_buffer(self._buffer)
                self._active = False
                self._speech_seen = False
                raise AudioBufferOverflowError(
                    f"STT audio buffer exceeded max duration ({self._max_samples // self._sample_rate}s)."
                )
            self._buffer.extend(pcm)
            if speech_detected:
                self._speech_seen = True
            return round(len(self._buffer) / self._sample_rate, 2)

    def drain(self) -> tuple[list[float], bool]:
        with self._lock:
            self._active = False
            out = list(self._buffer)
            speech = self._speech_seen
            zeroize_pcm_buffer(self._buffer)
            self._speech_seen = False
            return out, speech

    def buffered_seconds(self) -> float:
        with self._lock:
            return round(len(self._buffer) / self._sample_rate, 2)

    def speech_seen(self) -> bool:
        with self._lock:
            return self._speech_seen

    def clear(self) -> None:
        with self._lock:
            self._active = False
            self._speech_seen = False
            zeroize_pcm_buffer(self._buffer)
