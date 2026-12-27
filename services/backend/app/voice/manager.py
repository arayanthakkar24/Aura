"""VoiceManager orchestrating default-muted Push-to-Talk, VAD, SAPI fallback, and cleanup."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from app.voice.audio_capture import AudioCapture, BoundedInMemoryCapture
from app.voice.audio_output import AudioPlayback, WindowsSapiPlayback
from app.voice.config import VoiceConfig
from app.voice.contracts import (
    MicConsentStatus,
    VadProcessResponse,
    VoiceDeviceListResponse,
    VoiceSession,
    VoiceState,
    VoiceStatusResponse,
)
from app.voice.device_manager import DeviceManager
from app.voice.errors import (
    DeviceDisconnectedError,
    MicrophonePermissionDeniedError,
    VadUnavailableError,
    VoiceError,
)
from app.voice.privacy import check_windows_mic_consent_readonly, zeroize_pcm_buffer
from app.voice.vad_engine import SileroVadEngine, VoiceActivityDetector


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class VoiceManager:
    """Thread-safe lifecycle coordinator for Aura's offline voice foundation.

    Strict privacy defaults:
      - ``voice_enabled = False``
      - ``microphone_muted = True``
      - ``wake_word_enabled = False``
      - ``audio_recording_enabled = False``
    """

    def __init__(
        self,
        *,
        config: VoiceConfig | None = None,
        device_manager: DeviceManager | None = None,
        capture: AudioCapture | None = None,
        playback: AudioPlayback | None = None,
        vad: VoiceActivityDetector | None = None,
        consent_checker: Callable[[], MicConsentStatus] | None = None,
    ) -> None:
        self._cfg = config or VoiceConfig()
        self._devices = device_manager or DeviceManager()
        self._capture = capture or BoundedInMemoryCapture(
            max_buffer_seconds=self._cfg.max_buffer_seconds,
            sample_rate=self._cfg.sample_rate,
        )
        self._playback = playback or WindowsSapiPlayback()
        self._vad = vad or SileroVadEngine(
            model_path=self._cfg.vad_model_path,
            sample_rate=self._cfg.sample_rate,
            threshold=self._cfg.vad_threshold,
            min_silence_duration_s=self._cfg.min_silence_duration_s,
            min_speech_duration_s=self._cfg.min_speech_duration_s,
            buffer_size_seconds=self._cfg.max_buffer_seconds,
            num_threads=self._cfg.num_threads,
        )
        self._consent_checker = consent_checker or check_windows_mic_consent_readonly
        self._lock = threading.Lock()
        self._voice_enabled = False
        self._muted = True
        self._state: VoiceState = "disabled"
        self._selected_input: str | None = None
        self._selected_output: str | None = None
        self._session: VoiceSession | None = None
        self._error: str | None = None

    def get_status(self) -> VoiceStatusResponse:
        consent = self._consent_checker()
        sapi_voices = self._playback.list_voices()
        with self._lock:
            return VoiceStatusResponse(
                state=self._state,
                voice_enabled=self._voice_enabled,
                microphone_muted=self._muted,
                wake_word_enabled=False,
                audio_recording_enabled=False,
                stt_available=False,
                tts_engine="windows_sapi_en_only" if sapi_voices else "unavailable",
                mic_consent=consent,
                selected_input_device=self._selected_input,
                selected_output_device=self._selected_output,
                vad_model_present=self._vad.is_model_present(),
                vad_loaded=self._vad.is_loaded(),
                sapi_voices=sapi_voices,
                active_session=self._session,
                error=self._error,
            )

    def list_devices(self) -> VoiceDeviceListResponse:
        inputs, outputs = self._devices.list_devices()
        return VoiceDeviceListResponse(
            inputs=inputs,
            outputs=outputs,
            mic_consent=self._consent_checker(),
        )

    def select_input_device(self, device_id: str) -> VoiceStatusResponse:
        if not self._devices.has_input_device(device_id):
            raise DeviceDisconnectedError("Selected microphone device is not connected.")
        with self._lock:
            self._selected_input = device_id
            self._error = None
        return self.get_status()

    def select_output_device(self, device_id: str) -> VoiceStatusResponse:
        if not self._devices.has_output_device(device_id):
            raise DeviceDisconnectedError("Selected audio output device is not connected.")
        with self._lock:
            self._selected_output = device_id
            self._error = None
        return self.get_status()

    def set_enabled(self, enabled: bool) -> VoiceStatusResponse:
        if not enabled:
            self.shutdown()
            return self.get_status()
        with self._lock:
            self._voice_enabled = True
            self._muted = True
            self._state = "muted"
            self._error = None
        return self.get_status()

    def mute(self) -> VoiceStatusResponse:
        self._capture.stop()
        self._vad.reset()
        self._playback.stop()
        with self._lock:
            self._muted = True
            self._session = None
            self._state = "muted" if self._voice_enabled else "disabled"
        return self.get_status()

    def start_ptt(self) -> VoiceStatusResponse:
        consent = self._consent_checker()
        if consent == "deny":
            with self._lock:
                self._state = "error"
                self._error = (
                    "Windows microphone permission is denied. Enable Microphone access in "
                    "Windows Settings → Privacy & security → Microphone, then retry."
                )
            raise MicrophonePermissionDeniedError(self._error)

        inputs, _ = self._devices.list_devices()
        with self._lock:
            chosen = self._selected_input
        if chosen is None:
            if not inputs:
                with self._lock:
                    self._state = "error"
                    self._error = "No microphone input device detected."
                raise DeviceDisconnectedError("No microphone input device detected.")
            chosen = inputs[0].id
        elif not any(d.id == chosen and d.available for d in inputs):
            with self._lock:
                self._state = "error"
                self._error = "Selected microphone was disconnected."
            raise DeviceDisconnectedError("Selected microphone was disconnected.")

        self._playback.stop()
        self._vad.reset()
        self._capture.start(chosen, self._cfg.sample_rate, self._cfg.channels)
        session = VoiceSession(
            session_id=str(uuid.uuid4()),
            state="listening",
            input_device_id=chosen,
            started_at=_utc_now(),
        )
        with self._lock:
            self._voice_enabled = True
            self._muted = False
            self._selected_input = chosen
            self._session = session
            self._state = "listening"
            self._error = None
        return self.get_status()

    def stop_ptt(self) -> VoiceStatusResponse:
        self._capture.stop()
        self._vad.reset()
        with self._lock:
            self._muted = True
            self._session = None
            self._state = "muted" if self._voice_enabled else "disabled"
            self._error = None
        return self.get_status()

    def cancel(self) -> VoiceStatusResponse:
        self._capture.stop()
        self._vad.reset()
        self._vad.release()
        self._playback.stop()
        with self._lock:
            self._muted = True
            self._session = None
            self._state = "muted" if self._voice_enabled else "disabled"
            self._error = None
        return self.get_status()

    def process_pcm_chunk(self, samples: list[float], sample_rate: int) -> VadProcessResponse:
        with self._lock:
            if not self._capture.is_active() or self._muted:
                raise VoiceError("Push-to-Talk session is not active; microphone is muted.")
            sess = self._session
        buf = list(samples)
        try:
            self._capture.append_samples(buf)
            speech, silence = self._vad.accept_waveform(buf, sample_rate)
            new_state: VoiceState = (
                "speech_detected" if speech else ("silence_detected" if silence else "listening")
            )
            with self._lock:
                self._state = new_state
                if sess is not None:
                    self._session = sess.model_copy(
                        update={
                            "state": new_state,
                            "chunks_processed": sess.chunks_processed + 1,
                            "speech_detected": sess.speech_detected or speech,
                        }
                    )
            return VadProcessResponse(
                state=new_state,
                speech_detected=speech,
                silence_detected=silence,
                samples_processed=len(samples),
            )
        except (VadUnavailableError, VoiceError) as exc:
            with self._lock:
                self._state = "error"
                self._error = str(exc)
            raise
        finally:
            zeroize_pcm_buffer(buf)

    def speak_english(self, text: str, voice_name: str | None = None) -> str:
        return self._playback.speak_english(text, voice_name=voice_name)

    def stop_speaking(self) -> None:
        self._playback.stop()

    def shutdown(self) -> None:
        self._capture.stop()
        self._vad.release()
        self._playback.stop()
        with self._lock:
            self._voice_enabled = False
            self._muted = True
            self._session = None
            self._state = "disabled"
            self._error = None
