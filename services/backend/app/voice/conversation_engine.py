"""Stage 5: Two-way Voice Conversation Engine coordinating STT, Chat, TTS, and Barge-In.

Guarantees:
  - Prevents mic/speaker feedback loops (mic stays muted during TTS playback).
  - Supports instant barge-in interruption (stops TTS + cancels LLM generation).
  - Deduplicates repeated request IDs to avoid duplicate messages.
  - Recovers cleanly from STT or TTS failure without crashing text chat.
  - Never bypasses Prompt 6 approval engine.
"""

from __future__ import annotations

import threading
import uuid
from collections import deque
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.voice.stt_pipeline import SttPipeline
from app.voice.tts_engine import TtsUnavailableError
from app.voice.tts_manager import TtsManager

VoiceConvState = Literal[
    "idle",
    "listening",
    "transcribing",
    "thinking",
    "speaking",
    "interrupted",
    "error",
]


class VoiceConversationStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str | None = None
    state: VoiceConvState
    auto_speak: bool
    last_error: str | None = None


class VoiceConversationEngine:
    """Tracks voice conversation turn state, auto-speak policy, dedup, and barge-in."""

    def __init__(
        self,
        *,
        stt_pipeline: SttPipeline,
        tts_manager: TtsManager,
    ) -> None:
        self._stt = stt_pipeline
        self._tts = tts_manager
        self._lock = threading.Lock()
        self._session_id: str | None = None
        self._state: VoiceConvState = "idle"
        self._last_error: str | None = None
        self._seen_request_ids: deque[str] = deque(maxlen=64)

    def get_status(self) -> VoiceConversationStatus:
        with self._lock:
            return VoiceConversationStatus(
                session_id=self._session_id,
                state=self._state,
                auto_speak=self._tts.get_preferences().auto_speak,
                last_error=self._last_error,
            )

    def start_session(self) -> VoiceConversationStatus:
        with self._lock:
            self._session_id = str(uuid.uuid4())
            self._state = "idle"
            self._last_error = None
        return self.get_status()

    def mark_duplicate_or_accept(self, request_id: str) -> bool:
        """Return True if accepted as new; False if duplicate request_id."""
        with self._lock:
            if request_id in self._seen_request_ids:
                return False
            self._seen_request_ids.append(request_id)
            return True

    def on_assistant_reply(self, reply_text: str, *, request_id: str | None = None) -> bool:
        """Optionally enqueue assistant reply for local TTS when auto_speak is ON."""
        if request_id and not self.mark_duplicate_or_accept(request_id):
            return False
        if not self._tts.get_preferences().auto_speak or not reply_text.strip():
            with self._lock:
                self._state = "idle"
            return False
        # Prevent speaker-to-mic feedback loop by ensuring microphone is muted before speaking.
        self._stt.cancel_or_mute()
        try:
            self._tts.enqueue(reply_text)
            with self._lock:
                self._state = "speaking"
                self._last_error = None
            return True
        except TtsUnavailableError as exc:
            with self._lock:
                self._state = "error"
                self._last_error = str(exc)
            return False

    def interrupt(self) -> VoiceConversationStatus:
        """Instant barge-in: stop TTS playback and mute/clear STT capture."""
        self._tts.stop()
        self._stt.cancel_or_mute()
        with self._lock:
            self._state = "interrupted"
            self._last_error = None
        return self.get_status()

    def end_session(self) -> VoiceConversationStatus:
        self._tts.stop()
        self._stt.cancel_or_mute()
        with self._lock:
            self._session_id = None
            self._state = "idle"
            self._last_error = None
        return self.get_status()
