"""Stage 4: Bounded offline TTS queue manager with encrypted settings persistence."""

from __future__ import annotations

import re
import threading
from collections import deque

from app.db.repository import ConversationRepository
from app.voice.tts_config import TtsPreferences, TtsStatusResponse
from app.voice.tts_engine import (
    KokoroSherpaTtsEngine,
    TtsEngine,
    TtsUnavailableError,
    WindowsSapiTtsAdapter,
)

_SETTINGS_KEY = "voice.tts_preferences"
_MAX_QUEUE_ITEMS = 8
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")


class TtsManager:
    """Thread-safe offline TTS playback queue (zero cloud, immediate cancel, clean shutdown)."""

    def __init__(
        self,
        *,
        repository: ConversationRepository | None = None,
        kokoro: KokoroSherpaTtsEngine | None = None,
        sapi: WindowsSapiTtsAdapter | None = None,
    ) -> None:
        self._repo = repository
        self._kokoro = kokoro or KokoroSherpaTtsEngine()
        self._sapi = sapi or WindowsSapiTtsAdapter()
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._queue: deque[tuple[str, str | None, float, float]] = deque()
        self._speaking = False
        self._paused = False
        self._error: str | None = None
        self._worker: threading.Thread | None = None
        self._prefs = self._load_prefs()

    def _load_prefs(self) -> TtsPreferences:
        if self._repo is not None:
            saved = self._repo.get_setting(_SETTINGS_KEY)
            if saved is not None:
                try:
                    return TtsPreferences.model_validate(saved)
                except ValueError:
                    pass
        voices = self._sapi.list_voices()
        default_voice = voices[0] if voices else "af_heart"
        return TtsPreferences(voice=default_voice)

    def get_preferences(self) -> TtsPreferences:
        with self._lock:
            return self._prefs.model_copy()

    def update_preferences(self, prefs: TtsPreferences) -> TtsStatusResponse:
        with self._lock:
            self._prefs = prefs.model_copy()
            self._error = None
        if self._repo is not None:
            self._repo.set_setting(_SETTINGS_KEY, prefs.model_dump())
        return self.get_status()

    def _resolve_engine(self) -> TtsEngine | None:
        choice = self._prefs.engine
        if choice == "kokoro":
            return self._kokoro if self._kokoro.is_available() else None
        if choice == "sapi":
            return self._sapi if self._sapi.is_available() else None
        if self._kokoro.is_available():
            return self._kokoro
        if self._sapi.is_available():
            return self._sapi
        return None

    def get_status(self) -> TtsStatusResponse:
        engine = self._resolve_engine()
        active_name = (
            "kokoro"
            if isinstance(engine, KokoroSherpaTtsEngine)
            else ("windows_sapi_en_only" if isinstance(engine, WindowsSapiTtsAdapter) else "unavailable")
        )
        voices: list[str] = []
        if self._kokoro.is_available():
            voices.extend(self._kokoro.list_voices())
        voices.extend(self._sapi.list_voices())
        with self._lock:
            return TtsStatusResponse(
                engine_selected=self._prefs.engine,
                active_engine=active_name,
                kokoro_model_present=self._kokoro.is_available(),
                kokoro_loaded=self._kokoro.is_loaded(),
                speaking=self._speaking,
                paused=self._paused,
                hindi_tts_available=self._kokoro.is_available(),
                queue_depth=len(self._queue),
                preferences=self._prefs.model_copy(),
                available_voices=voices,
                error=self._error,
            )

    def enqueue(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float | None = None,
        volume: float | None = None,
    ) -> int:
        engine = self._resolve_engine()
        if engine is None:
            raise TtsUnavailableError("No offline TTS engine is currently available.")
        chunks = [c.strip() for c in _SENTENCE_SPLIT_RE.split(text.strip()) if c.strip()]
        if not chunks:
            return 0
        with self._lock:
            self._cancel_event.clear()
            self._paused = False
            eff_voice = voice or self._prefs.voice
            eff_speed = speed if speed is not None else self._prefs.speed
            eff_vol = volume if volume is not None else self._prefs.volume
            added = 0
            for chunk in chunks[:_MAX_QUEUE_ITEMS]:
                if len(self._queue) >= _MAX_QUEUE_ITEMS:
                    self._queue.popleft()
                self._queue.append((chunk, eff_voice, eff_speed, eff_vol))
                added += 1
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._run_queue, name="aura-tts-queue", daemon=True
                )
                self._worker.start()
            return added

    def _run_queue(self) -> None:
        while True:
            if self._cancel_event.is_set():
                break
            with self._lock:
                if not self._queue:
                    self._speaking = False
                    return
                text, voice, speed, volume = self._queue.popleft()
                self._speaking = True
            engine = self._resolve_engine()
            if engine is None:
                with self._lock:
                    self._error = "No offline TTS engine available."
                    self._speaking = False
                return
            try:
                engine.speak(
                    text,
                    voice=voice,
                    speed=speed,
                    volume=volume,
                    cancel_event=self._cancel_event,
                )
            except Exception as exc:  # noqa: BLE001 — isolate TTS failure from chat/app
                with self._lock:
                    self._error = str(exc)[:200]
            if self._cancel_event.is_set():
                break
        with self._lock:
            self._speaking = False

    def stop(self) -> TtsStatusResponse:
        self._cancel_event.set()
        with self._lock:
            self._queue.clear()
            self._speaking = False
            self._paused = False
        self._kokoro.stop()
        self._sapi.stop()
        return self.get_status()

    def shutdown(self) -> None:
        self.stop()
        self._kokoro.unload()
        self._sapi.unload()
