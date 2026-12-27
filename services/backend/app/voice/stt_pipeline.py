"""Coordinated Push-to-Talk -> VAD -> Offline Whisper STT pipeline (reuses VoiceManager).

Guarantees:
  - Microphone stays muted until explicit Push-to-Talk start.
  - Zero raw PCM audio written to disk or sent to Ollama/cloud.
  - PCM buffers zeroized immediately after transcription or cancel.
  - Never directly executes tools or bypasses Prompt 6 approvals.
"""

from __future__ import annotations

import threading
import time

from app.voice.errors import VoiceError
from app.voice.manager import VoiceManager
from app.voice.privacy import zeroize_pcm_buffer
from app.voice.stt_config import SttConfig, SttLanguage
from app.voice.stt_engine import (
    SherpaWhisperSttEngine,
    SttCancelledError,
    SttEngine,
    SttUnavailableError,
)
from app.voice.stt_session import (
    SttChunkResponse,
    SttSession,
    SttStatusResponse,
    SttTranscribeResponse,
    SttUiState,
)


class SttPipeline:
    """Coordinates existing VoiceManager/Silero VAD with lazy CPU-only Whisper STT."""

    def __init__(
        self,
        *,
        voice_manager: VoiceManager,
        config: SttConfig | None = None,
        engine: SttEngine | None = None,
    ) -> None:
        self._vm = voice_manager
        self._cfg = config or SttConfig()
        self._engine = engine or SherpaWhisperSttEngine(self._cfg)
        self._session = SttSession(
            max_seconds=self._cfg.max_audio_seconds,
            sample_rate=self._cfg.sample_rate,
        )
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._state: SttUiState = "muted"
        self._language: SttLanguage = self._cfg.language
        self._last_transcript = ""
        self._last_detected_lang = ""
        self._last_infer_ms = 0.0
        self._error: str | None = None

    def get_status(self) -> SttStatusResponse:
        with self._lock:
            return SttStatusResponse(
                state=self._state,
                model_present=self._engine.is_model_present(),
                model_loaded=self._engine.is_loaded(),
                quantized_int8=self._engine.is_quantized(),
                language=self._language,
                buffered_seconds=self._session.buffered_seconds(),
                speech_detected=self._session.speech_seen(),
                last_transcript=self._last_transcript,
                last_detected_language=self._last_detected_lang,
                last_inference_ms=self._last_infer_ms,
                error=self._error,
            )

    def set_language(self, language: SttLanguage) -> SttStatusResponse:
        with self._lock:
            self._language = language
        return self.get_status()

    def start_ptt(self) -> SttStatusResponse:
        self._cancel_event.clear()
        self._vm.start_ptt()
        self._session.start()
        with self._lock:
            self._state = "listening"
            self._error = None
        return self.get_status()

    def push_audio_chunk(self, samples: list[float], sample_rate: int) -> SttChunkResponse:
        if self._cancel_event.is_set():
            return SttChunkResponse(state="muted", speech_detected=False, buffered_seconds=0.0, preview="")
        try:
            vad_res = self._vm.process_pcm_chunk(samples, sample_rate)
            secs = self._session.append(
                samples, sample_rate, speech_detected=vad_res.speech_detected
            )
            new_state: SttUiState = "speech_detected" if vad_res.speech_detected else "listening"
            with self._lock:
                self._state = new_state
                self._error = None
            preview = (
                "Speech detected — release to transcribe…"
                if vad_res.speech_detected
                else ("Listening…" if secs < 0.2 else f"Listening ({secs:.1f}s buffered)…")
            )
            return SttChunkResponse(
                state=new_state,
                speech_detected=vad_res.speech_detected,
                buffered_seconds=secs,
                preview=preview,
            )
        except VoiceError as exc:
            self._session.clear()
            with self._lock:
                self._state = "error"
                self._error = str(exc)
            raise

    def finish_and_transcribe(self, language: SttLanguage | None = None) -> SttTranscribeResponse:
        samples, speech_seen = self._session.drain()
        self._vm.stop_ptt()
        chosen_lang = language or self._language
        try:
            if not samples:
                with self._lock:
                    self._state = "completed"
                    self._last_transcript = ""
                    self._error = None
                return SttTranscribeResponse(
                    state="completed", text="", language=chosen_lang, duration_seconds=0.0, inference_ms=0.0
                )

            with self._lock:
                self._state = "transcribing"
                self._error = None

            # If audio is non-trivial but VAD never triggered, still allow transcription of explicit PTT clip
            # only if energy is non-zero; pure digital silence skips model load completely.
            max_amp = max((abs(s) for s in samples), default=0.0)
            if not speech_seen and max_amp < 1e-3:
                with self._lock:
                    self._state = "completed"
                    self._last_transcript = ""
                    self._last_detected_lang = chosen_lang
                    self._last_infer_ms = 0.0
                return SttTranscribeResponse(
                    state="completed",
                    text="",
                    language=chosen_lang,
                    duration_seconds=round(len(samples) / self._cfg.sample_rate, 3),
                    inference_ms=0.0,
                )

            res = self._engine.transcribe(
                samples,
                self._cfg.sample_rate,
                language=chosen_lang,
                cancel_event=self._cancel_event,
            )
            with self._lock:
                self._state = "completed"
                self._last_transcript = res.text
                self._last_detected_lang = res.language
                self._last_infer_ms = res.inference_ms
                self._error = None
            return SttTranscribeResponse(
                state="completed",
                text=res.text,
                language=res.language,
                duration_seconds=res.duration_seconds,
                inference_ms=res.inference_ms,
            )
        except SttCancelledError:
            with self._lock:
                self._state = "muted"
                self._error = None
            return SttTranscribeResponse(
                state="muted", text="", language=chosen_lang, duration_seconds=0.0, inference_ms=0.0
            )
        except (SttUnavailableError, VoiceError) as exc:
            with self._lock:
                self._state = "error"
                self._error = str(exc)
            raise
        finally:
            zeroize_pcm_buffer(samples)

    def clear_transcript(self) -> SttStatusResponse:
        with self._lock:
            self._last_transcript = ""
            self._last_detected_lang = ""
            self._last_infer_ms = 0.0
            self._error = None
            if self._state == "completed":
                self._state = "muted"
        return self.get_status()

    def cancel_or_mute(self) -> SttStatusResponse:
        self._cancel_event.set()
        self._session.clear()
        self._vm.cancel()
        with self._lock:
            self._state = "muted"
            self._error = None
        return self.get_status()

    def release_if_idle(self) -> None:
        if isinstance(self._engine, SherpaWhisperSttEngine) and self._engine.is_loaded():
            idle_s = time.monotonic() - self._engine.last_used_monotonic()
            if idle_s >= self._cfg.idle_unload_seconds:
                self._engine.unload()

    def shutdown(self) -> None:
        self._cancel_event.set()
        self._session.clear()
        self._engine.unload()
        self._vm.shutdown()
        with self._lock:
            self._state = "muted"
            self._error = None
