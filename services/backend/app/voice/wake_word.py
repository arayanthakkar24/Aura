"""Stage 6: Optional Wake Word engine ('Hey Aura') — STRICTLY DISABLED BY DEFAULT.

Uses ``sherpa_onnx.KeywordSpotter`` (open-vocabulary Apache-2.0 runtime; zero retraining).
Model weights are NOT downloaded automatically. Requires explicit user opt-in,
minimum RAM headroom check, visible listening indicator, and zero disk recordings.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.voice.errors import VoiceError
from app.voice.stt_models import read_available_ram_gb

DEFAULT_KWS_DIR = Path(r"A:\AuraModels\speech\kws\sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01")


class WakeWordUnavailableError(VoiceError):
    """Raised when wake-word model weights or RAM headroom are unavailable."""


class WakeWordConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    phrase: str = Field(default="HEY AURA", min_length=3, max_length=40)
    threshold: float = Field(default=0.25, ge=0.05, le=0.95)
    min_free_ram_gb: float = Field(default=1.0, ge=0.5, le=8.0)
    model_dir: str = str(DEFAULT_KWS_DIR)


class WakeWordStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    model_present: bool
    model_loaded: bool
    phrase: str
    threshold: float
    min_free_ram_gb: float
    error: str | None = None


class WakeWordEngine(ABC):
    @abstractmethod
    def is_model_present(self) -> bool: ...

    @abstractmethod
    def is_loaded(self) -> bool: ...

    @abstractmethod
    def enable(self, cfg: WakeWordConfig) -> None: ...

    @abstractmethod
    def disable(self) -> None: ...

    @abstractmethod
    def feed_samples(self, samples: list[float], sample_rate: int) -> bool: ...


class SherpaKwsWakeWordEngine(WakeWordEngine):
    """Lazy CPU-only ``sherpa_onnx.KeywordSpotter`` wrapper (disabled by default)."""

    def __init__(
        self,
        *,
        model_dir: Path = DEFAULT_KWS_DIR,
        ram_probe: Callable[[], float | None] | None = None,
    ) -> None:
        self._model_dir = Path(model_dir)
        self._ram_probe = ram_probe or read_available_ram_gb
        self._lock = threading.Lock()
        self._spotter: Any | None = None
        self._stream: Any | None = None
        self._enabled = False
        self._phrase = "HEY AURA"
        self._threshold = 0.25
        self._min_free_ram_gb = 1.0
        self._error: str | None = None

    def _find_files(self) -> tuple[Path, Path, Path, Path] | None:
        root = self._model_dir
        if not root.is_dir():
            return None
        enc = sorted(root.glob("*encoder*.int8.onnx")) or sorted(root.glob("*encoder*.onnx"))
        dec = sorted(root.glob("*decoder*.int8.onnx")) or sorted(root.glob("*decoder*.onnx"))
        joi = sorted(root.glob("*joiner*.int8.onnx")) or sorted(root.glob("*joiner*.onnx"))
        tok = sorted(root.glob("*tokens.txt"))
        if enc and dec and joi and tok:
            return enc[0], dec[0], joi[0], tok[0]
        return None

    def is_model_present(self) -> bool:
        return self._find_files() is not None

    def is_loaded(self) -> bool:
        with self._lock:
            return self._spotter is not None

    def get_status(self) -> WakeWordStatusResponse:
        with self._lock:
            return WakeWordStatusResponse(
                enabled=self._enabled,
                model_present=self.is_model_present(),
                model_loaded=self._spotter is not None,
                phrase=self._phrase,
                threshold=self._threshold,
                min_free_ram_gb=self._min_free_ram_gb,
                error=self._error,
            )

    def enable(self, cfg: WakeWordConfig) -> None:
        if not cfg.enabled:
            self.disable()
            return
        files = self._find_files()
        if files is None:
            msg = f"Wake-word model not installed under {self._model_dir}. Push-to-Talk remains active."
            with self._lock:
                self._enabled = False
                self._error = msg
            raise WakeWordUnavailableError(msg)
        free_gb = self._ram_probe()
        if free_gb is not None and free_gb < cfg.min_free_ram_gb:
            msg = f"Insufficient free RAM ({free_gb:.2f} GB < {cfg.min_free_ram_gb:.2f} GB) for wake word."
            with self._lock:
                self._enabled = False
                self._error = msg
            raise WakeWordUnavailableError(msg)

        enc, dec, joi, tok = files
        import sherpa_onnx

        with self._lock:
            kw_path = self._model_dir / "keywords.txt"
            spotter = sherpa_onnx.KeywordSpotter(
                tokens=str(tok),
                encoder=str(enc),
                decoder=str(dec),
                joiner=str(joi),
                keywords_file=str(kw_path) if kw_path.is_file() else "",
                keywords_threshold=cfg.threshold,
                num_threads=1,
                provider="cpu",
            )
            self._spotter = spotter
            self._stream = spotter.create_stream()
            self._enabled = True
            self._phrase = cfg.phrase
            self._threshold = cfg.threshold
            self._min_free_ram_gb = cfg.min_free_ram_gb
            self._error = None

    def feed_samples(self, samples: list[float], sample_rate: int) -> bool:
        with self._lock:
            if not self._enabled or self._spotter is None or self._stream is None:
                return False
            self._stream.accept_waveform(sample_rate, [max(-1.0, min(1.0, float(s))) for s in samples])
            while self._spotter.is_ready(self._stream):
                self._spotter.decode_stream(self._stream)
                result = self._spotter.get_result(self._stream)
                if result:
                    self._spotter.reset_stream(self._stream)
                    return True
            return False

    def disable(self) -> None:
        with self._lock:
            self._enabled = False
            self._stream = None
            self._spotter = None
            self._error = None
