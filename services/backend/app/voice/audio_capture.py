"""Bounded in-memory Push-to-Talk audio capture abstraction (zero disk persistence)."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod

from app.voice.errors import AudioBufferOverflowError, VoiceError
from app.voice.privacy import zeroize_pcm_buffer

_ALLOWED_SAMPLE_RATES = frozenset({8000, 16000, 48000})


class AudioCapture(ABC):
    @abstractmethod
    def start(self, device_id: str, sample_rate: int, channels: int) -> None: ...

    @abstractmethod
    def append_samples(self, samples: list[float]) -> None: ...

    @abstractmethod
    def drain_samples(self) -> list[float]: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def is_active(self) -> bool: ...


class BoundedInMemoryCapture(AudioCapture):
    """Thread-safe ephemeral mono PCM buffer with hard size cap and zeroization on stop."""

    def __init__(self, *, max_buffer_seconds: int = 10, sample_rate: int = 16000) -> None:
        if sample_rate not in _ALLOWED_SAMPLE_RATES:
            raise ValueError(f"Unsupported sample rate: {sample_rate}")
        self._lock = threading.Lock()
        self._max_samples = max(1, int(max_buffer_seconds)) * sample_rate
        self._sample_rate = sample_rate
        self._channels = 1
        self._device_id: str | None = None
        self._active = False
        self._buffer: list[float] = []

    @property
    def max_samples(self) -> int:
        return self._max_samples

    def start(self, device_id: str, sample_rate: int, channels: int) -> None:
        if sample_rate not in _ALLOWED_SAMPLE_RATES:
            raise VoiceError(f"Unsupported sample rate {sample_rate}; expected 8000, 16000, or 48000 Hz.")
        if channels != 1:
            raise VoiceError("Only mono (1-channel) PCM capture is supported for VAD processing.")
        with self._lock:
            zeroize_pcm_buffer(self._buffer)
            self._device_id = device_id
            self._sample_rate = sample_rate
            self._channels = channels
            self._active = True

    def append_samples(self, samples: list[float]) -> None:
        with self._lock:
            if not self._active:
                raise VoiceError("Audio capture is not active.")
            if len(self._buffer) + len(samples) > self._max_samples:
                zeroize_pcm_buffer(self._buffer)
                raise AudioBufferOverflowError(
                    f"Audio buffer exceeded limit ({self._max_samples} samples); buffer cleared."
                )
            self._buffer.extend(samples)

    def drain_samples(self) -> list[float]:
        with self._lock:
            out = list(self._buffer)
            zeroize_pcm_buffer(self._buffer)
            return out

    def stop(self) -> None:
        with self._lock:
            self._active = False
            self._device_id = None
            zeroize_pcm_buffer(self._buffer)

    def is_active(self) -> bool:
        with self._lock:
            return self._active
