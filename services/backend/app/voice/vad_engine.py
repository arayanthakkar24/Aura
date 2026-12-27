"""Lazy CPU-only Silero VAD adapter powered by sherpa-onnx (zero CUDA, zero network)."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from app.voice.errors import VadUnavailableError


class VoiceActivityDetector(ABC):
    @abstractmethod
    def is_model_present(self) -> bool: ...

    @abstractmethod
    def is_loaded(self) -> bool: ...

    @abstractmethod
    def accept_waveform(self, samples: list[float], sample_rate: int) -> tuple[bool, bool]:
        """Process mono float samples in [-1, 1]; return (speech_detected, silence_detected)."""

    @abstractmethod
    def reset(self) -> None: ...

    @abstractmethod
    def release(self) -> None: ...


class SileroVadEngine(VoiceActivityDetector):
    """Wraps ``sherpa_onnx.VoiceActivityDetector`` with lazy CPU-only initialization."""

    def __init__(
        self,
        *,
        model_path: Path,
        sample_rate: int = 16_000,
        threshold: float = 0.5,
        min_silence_duration_s: float = 0.5,
        min_speech_duration_s: float = 0.25,
        buffer_size_seconds: int = 10,
        num_threads: int = 1,
    ) -> None:
        self._model_path = Path(model_path)
        self._sample_rate = sample_rate
        self._threshold = threshold
        self._min_silence = min_silence_duration_s
        self._min_speech = min_speech_duration_s
        self._buffer_seconds = buffer_size_seconds
        self._num_threads = num_threads
        self._lock = threading.Lock()
        self._vad: Any | None = None
        self._seen_speech = False

    def is_model_present(self) -> bool:
        return self._model_path.is_file()

    def is_loaded(self) -> bool:
        with self._lock:
            return self._vad is not None

    def _ensure_loaded_locked(self) -> Any:
        if self._vad is not None:
            return self._vad
        if not self._model_path.is_file():
            raise VadUnavailableError(f"Silero VAD model not found at {self._model_path}.")
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise VadUnavailableError("sherpa-onnx package is not installed.") from exc

        cfg = sherpa_onnx.VadModelConfig()
        cfg.silero_vad.model = str(self._model_path)
        cfg.silero_vad.threshold = self._threshold
        cfg.silero_vad.min_silence_duration = self._min_silence
        cfg.silero_vad.min_speech_duration = self._min_speech
        cfg.sample_rate = self._sample_rate
        cfg.num_threads = self._num_threads
        cfg.provider = "cpu"
        try:
            self._vad = sherpa_onnx.VoiceActivityDetector(
                cfg, buffer_size_in_seconds=self._buffer_seconds
            )
        except Exception as exc:  # noqa: BLE001 — surface clear unavailable error without leaking internals
            raise VadUnavailableError(f"Failed to initialize Silero VAD: {type(exc).__name__}") from None
        return self._vad

    def accept_waveform(self, samples: list[float], sample_rate: int) -> tuple[bool, bool]:
        if sample_rate != self._sample_rate:
            raise VadUnavailableError(
                f"Sample rate mismatch: expected {self._sample_rate} Hz, got {sample_rate} Hz."
            )
        with self._lock:
            vad = self._ensure_loaded_locked()
            # Clamp extreme values and accept short chunks safely.
            clamped = [max(-1.0, min(1.0, float(s))) for s in samples]
            if not clamped:
                return False, not self._seen_speech
            vad.accept_waveform(clamped)
            speech = bool(vad.is_speech_detected())
            if speech:
                self._seen_speech = True
            silence = self._seen_speech and not speech
            return speech, silence

    def reset(self) -> None:
        with self._lock:
            self._seen_speech = False
            if self._vad is not None:
                self._vad.reset()

    def release(self) -> None:
        with self._lock:
            self._seen_speech = False
            self._vad = None
