"""Offline CPU-only STT engine backed by sherpa-onnx Whisper INT8 (no network, no GPU)."""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.voice.errors import VoiceError
from app.voice.stt_config import SttConfig, SttLanguage
from app.voice.stt_models import discover_whisper_files, read_available_ram_gb


class SttUnavailableError(VoiceError):
    """Raised when STT model files, runtime, or RAM headroom are unavailable."""


class SttCancelledError(VoiceError):
    """Raised when an active STT transcription is cancelled."""


@dataclass(frozen=True)
class SttResult:
    text: str
    language: str
    duration_seconds: float
    inference_ms: float


class SttEngine(ABC):
    @abstractmethod
    def is_model_present(self) -> bool: ...

    @abstractmethod
    def is_loaded(self) -> bool: ...

    @abstractmethod
    def is_quantized(self) -> bool: ...

    @abstractmethod
    def transcribe(
        self,
        samples: list[float],
        sample_rate: int,
        *,
        language: SttLanguage = "auto",
        cancel_event: threading.Event | None = None,
    ) -> SttResult: ...

    @abstractmethod
    def unload(self) -> None: ...


class SherpaWhisperSttEngine(SttEngine):
    """Lazy CPU-only ``sherpa_onnx.OfflineRecognizer.from_whisper`` wrapper."""

    def __init__(
        self,
        config: SttConfig | None = None,
        *,
        ram_probe: Callable[[], float | None] | None = None,
    ) -> None:
        self._cfg = config or SttConfig()
        self._ram_probe = ram_probe or read_available_ram_gb
        self._lock = threading.Lock()
        self._recognizer: Any | None = None
        self._quantized = False
        self._last_used = 0.0

    def is_model_present(self) -> bool:
        return discover_whisper_files(self._cfg.model_dir) is not None

    def is_loaded(self) -> bool:
        with self._lock:
            return self._recognizer is not None

    def is_quantized(self) -> bool:
        with self._lock:
            files = discover_whisper_files(self._cfg.model_dir)
            return self._quantized if self._recognizer is not None else bool(files and files.quantized_int8)

    def last_used_monotonic(self) -> float:
        with self._lock:
            return self._last_used

    def _ensure_loaded_locked(self) -> Any:
        if self._recognizer is not None:
            return self._recognizer

        files = discover_whisper_files(self._cfg.model_dir)
        if files is None:
            raise SttUnavailableError(
                f"Whisper STT model files not found under {self._cfg.model_dir}."
            )

        free_gb = self._ram_probe()
        if free_gb is not None and free_gb < self._cfg.min_free_ram_gb:
            raise SttUnavailableError(
                f"Insufficient free RAM ({free_gb:.2f} GB free; requires >= {self._cfg.min_free_ram_gb:.2f} GB). "
                "Close unused apps or wait for Ollama idle unload."
            )

        try:
            import sherpa_onnx
        except ImportError as exc:
            raise SttUnavailableError("sherpa-onnx package is not installed.") from exc

        try:
            # Initialize with empty language to allow per-session or auto detection cleanly.
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_whisper(
                encoder=str(files.encoder),
                decoder=str(files.decoder),
                tokens=str(files.tokens),
                language="",
                task="transcribe",
                num_threads=self._cfg.num_threads,
                provider="cpu",
            )
            self._quantized = files.quantized_int8
            self._last_used = time.monotonic()
        except MemoryError as exc:
            self._recognizer = None
            raise SttUnavailableError("Out of memory while loading Whisper STT model.") from exc
        except Exception as exc:  # noqa: BLE001 — fail closed without leaking internals
            self._recognizer = None
            raise SttUnavailableError(
                f"Failed to load Whisper STT model ({type(exc).__name__})."
            ) from None
        return self._recognizer

    def _build_recognizer_for_language_locked(self, lang: SttLanguage) -> Any:
        # Whisper ONNX in sherpa-onnx takes language at recognizer creation time;
        # auto ("") is cached by default, and explicit en/hi swaps cleanly when changed.
        target_lang = "" if lang == "auto" else lang
        current_lang = getattr(self, "_loaded_lang", None)
        if self._recognizer is not None and current_lang == target_lang:
            return self._recognizer
        if self._recognizer is not None and current_lang != target_lang:
            self._recognizer = None

        files = discover_whisper_files(self._cfg.model_dir)
        if files is None:
            raise SttUnavailableError(
                f"Whisper STT model files not found under {self._cfg.model_dir}."
            )
        free_gb = self._ram_probe()
        if free_gb is not None and free_gb < self._cfg.min_free_ram_gb:
            raise SttUnavailableError(
                f"Insufficient free RAM ({free_gb:.2f} GB free; requires >= {self._cfg.min_free_ram_gb:.2f} GB)."
            )
        import sherpa_onnx

        self._recognizer = sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=str(files.encoder),
            decoder=str(files.decoder),
            tokens=str(files.tokens),
            language=target_lang,
            task="transcribe",
            num_threads=self._cfg.num_threads,
            provider="cpu",
        )
        self._quantized = files.quantized_int8
        self._loaded_lang = target_lang
        self._last_used = time.monotonic()
        return self._recognizer

    def transcribe(
        self,
        samples: list[float],
        sample_rate: int,
        *,
        language: SttLanguage = "auto",
        cancel_event: threading.Event | None = None,
    ) -> SttResult:
        if sample_rate not in (8000, 16000, 48000):
            raise VoiceError(f"Unsupported STT sample rate: {sample_rate} Hz.")
        if not samples:
            return SttResult(text="", language=language, duration_seconds=0.0, inference_ms=0.0)
        if cancel_event is not None and cancel_event.is_set():
            raise SttCancelledError("STT cancelled before inference.")

        # Resample linearly to 16 kHz only if caller passed 8k/48k.
        pcm = samples
        if sample_rate != 16000:
            ratio = 16000 / sample_rate
            out_len = max(1, int(len(samples) * ratio))
            pcm = [samples[min(len(samples) - 1, int(i / ratio))] for i in range(out_len)]

        clamped = [max(-1.0, min(1.0, float(s))) for s in pcm]
        duration_s = len(clamped) / 16000.0

        with self._lock:
            t0 = time.perf_counter()
            recognizer = self._build_recognizer_for_language_locked(language)
            if cancel_event is not None and cancel_event.is_set():
                raise SttCancelledError("STT cancelled before decoding.")
            stream = recognizer.create_stream()
            stream.accept_waveform(16000, clamped)
            recognizer.decode_stream(stream)
            if cancel_event is not None and cancel_event.is_set():
                raise SttCancelledError("STT cancelled during decoding.")
            raw_text = str(stream.result.text or "").strip()
            detected = str(getattr(stream.result, "lang", "") or language).strip() or language
            infer_ms = (time.perf_counter() - t0) * 1000.0
            self._last_used = time.monotonic()

        # Never auto-translate; preserve spoken text verbatim.
        return SttResult(
            text=raw_text,
            language=detected,
            duration_seconds=round(duration_s, 3),
            inference_ms=round(infer_ms, 1),
        )

    def unload(self) -> None:
        with self._lock:
            self._recognizer = None
            self._loaded_lang = None
