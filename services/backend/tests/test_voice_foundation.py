"""Prompt 8 Stage 2 tests: VoiceManager, PTT, Silero VAD (synthetic only), SAPI, privacy."""

from __future__ import annotations

import secrets
import struct
import subprocess
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import AuraSettings
from app.main import create_app
from app.voice.audio_capture import BoundedInMemoryCapture
from app.voice.audio_output import WindowsSapiPlayback
from app.voice.config import VoiceConfig
from app.voice.contracts import AudioInputDevice, AudioOutputDevice, MicConsentStatus
from app.voice.device_manager import DeviceManager
from app.voice.errors import (
    AudioBufferOverflowError,
    DeviceDisconnectedError,
    MicrophonePermissionDeniedError,
    SapiUnavailableError,
    VadUnavailableError,
    VoiceError,
)
from app.voice.manager import VoiceManager
from app.voice.privacy import zeroize_pcm_buffer
from app.voice.vad_engine import SileroVadEngine, VoiceActivityDetector

SILERO_MODEL = Path(r"A:\AuraModels\speech\vad\silero_vad.onnx")


def _fake_devices(inputs_ok: bool = True) -> DeviceManager:
    def probe() -> tuple[list[AudioInputDevice], list[AudioOutputDevice]]:
        ins = (
            [AudioInputDevice(id="mic-1", name="Test Mic Array", sample_rate=16000, channels=1)]
            if inputs_ok
            else []
        )
        outs = [AudioOutputDevice(id="spk-1", name="Test Speakers")]
        return ins, outs

    return DeviceManager(probe_fn=probe)


class _StubVad(VoiceActivityDetector):
    def __init__(self, *, present: bool = True, speech: bool = False) -> None:
        self.present = present
        self.speech = speech
        self.loaded = False
        self.reset_calls = 0
        self.release_calls = 0

    def is_model_present(self) -> bool:
        return self.present

    def is_loaded(self) -> bool:
        return self.loaded

    def accept_waveform(self, samples: list[float], sample_rate: int) -> tuple[bool, bool]:
        _ = (samples, sample_rate)
        if not self.present:
            raise VadUnavailableError("VAD model missing.")
        self.loaded = True
        return self.speech, not self.speech

    def reset(self) -> None:
        self.reset_calls += 1

    def release(self) -> None:
        self.loaded = False
        self.release_calls += 1


class _StubPlayback(WindowsSapiPlayback):
    def __init__(self, voices: list[str] | None = None) -> None:
        super().__init__(voice_probe=voices if voices is not None else ["Microsoft Zira Desktop"])
        self.spoken: list[tuple[str, str]] = []
        self.stopped = 0

    def speak_english(self, text: str, voice_name: str | None = None) -> str:
        voices = self.list_voices()
        if not voices:
            raise SapiUnavailableError("No SAPI voices.")
        chosen = voice_name or voices[0]
        if chosen not in voices:
            raise SapiUnavailableError("Unknown voice.")
        self.spoken.append((chosen, text))
        return chosen

    def stop(self) -> None:
        self.stopped += 1


def _token() -> str:
    return secrets.token_hex(32)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Host": "127.0.0.1:47821"}


def test_default_privacy_state_is_disabled_and_muted() -> None:
    vm = VoiceManager(
        device_manager=_fake_devices(),
        playback=_StubPlayback(),
        vad=_StubVad(),
        consent_checker=lambda: "allow",
    )
    st = vm.get_status()
    assert st.state == "disabled"
    assert st.voice_enabled is False
    assert st.microphone_muted is True
    assert st.wake_word_enabled is False
    assert st.audio_recording_enabled is False
    assert st.stt_available is False
    assert st.active_session is None


def test_ptt_transitions_speech_silence_mute_cancel_and_cleanup() -> None:
    vad = _StubVad(speech=True)
    pb = _StubPlayback()
    vm = VoiceManager(
        device_manager=_fake_devices(),
        playback=pb,
        vad=vad,
        consent_checker=lambda: "allow",
    )
    # Cannot process PCM while muted.
    with pytest.raises(VoiceError):
        vm.process_pcm_chunk([0.0] * 512, 16000)

    st = vm.start_ptt()
    assert st.state == "listening"
    assert st.microphone_muted is False
    assert st.active_session is not None

    r1 = vm.process_pcm_chunk([0.1] * 512, 16000)
    assert r1.speech_detected is True
    assert r1.state == "speech_detected"

    vad.speech = False
    r2 = vm.process_pcm_chunk([0.0] * 512, 16000)
    assert r2.speech_detected is False
    assert r2.silence_detected is True
    assert r2.state == "silence_detected"

    m = vm.mute()
    assert m.microphone_muted is True
    assert m.active_session is None
    assert pb.stopped >= 1

    # Cancel releases VAD resources and clears session.
    vm.start_ptt()
    c = vm.cancel()
    assert c.microphone_muted is True
    assert vad.release_calls >= 1

    # Shutdown disables voice completely.
    vm.start_ptt()
    vm.shutdown()
    fin = vm.get_status()
    assert fin.state == "disabled"
    assert fin.voice_enabled is False
    assert fin.microphone_muted is True


def test_mic_permission_denied_and_device_disconnection() -> None:
    consent: MicConsentStatus = "deny"
    vm_denied = VoiceManager(
        device_manager=_fake_devices(),
        playback=_StubPlayback(),
        vad=_StubVad(),
        consent_checker=lambda: consent,
    )
    with pytest.raises(MicrophonePermissionDeniedError):
        vm_denied.start_ptt()
    assert vm_denied.get_status().state == "error"

    vm_disc = VoiceManager(
        device_manager=_fake_devices(inputs_ok=False),
        playback=_StubPlayback(),
        vad=_StubVad(),
        consent_checker=lambda: "allow",
    )
    with pytest.raises(DeviceDisconnectedError):
        vm_disc.select_input_device("mic-1")
    with pytest.raises(DeviceDisconnectedError):
        vm_disc.start_ptt()


def test_bounded_buffer_overflow_and_zeroization() -> None:
    cap = BoundedInMemoryCapture(max_buffer_seconds=1, sample_rate=16000)
    cap.start("mic-1", 16000, 1)
    cap.append_samples([0.2] * 10000)
    with pytest.raises(AudioBufferOverflowError):
        cap.append_samples([0.2] * 10000)
    # After overflow, buffer must have been cleared.
    assert cap.drain_samples() == []

    # Reject non-mono capture.
    with pytest.raises(VoiceError):
        cap.start("mic-1", 16000, 2)

    buf = bytearray(b"secretpcm")
    zeroize_pcm_buffer(buf)
    assert buf == bytearray()


def test_silero_vad_real_onnx_synthetic_silence_and_sapi_wav(tmp_path: Path) -> None:
    assert SILERO_MODEL.is_file(), "Silero VAD ONNX model must be installed on A:\\AuraModels\\speech\\vad\\"
    vad = SileroVadEngine(model_path=SILERO_MODEL, sample_rate=16000, threshold=0.5)
    try:
        assert vad.is_model_present() is True
        assert vad.is_loaded() is False  # Lazy load!

        # 1. Pure silence -> no speech detected
        speech, _ = vad.accept_waveform([0.0] * 16000, 16000)
        assert speech is False
        assert vad.is_loaded() is True

        # 2. Synthetic speech synthesized into a temp WAV via Windows SAPI (zero mic access!)
        if sys.platform == "win32":
            wav_path = tmp_path / "synth_test.wav"
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono); "
                f"$s.SetOutputToWaveFile('{wav_path}', $fmt); "
                "$s.Speak('Hello Aura, this is a synthetic speech activity test for local voice detection.'); "
                "$s.Dispose()"
            )
            subprocess.check_call(["powershell", "-NoProfile", "-Command", ps], timeout=15)
            with wave.open(str(wav_path), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
            pcm = [s[0] / 32768.0 for s in struct.iter_unpack("<h", raw)]
            vad.reset()
            detected_any = False
            for i in range(0, len(pcm), 512):
                sp, _ = vad.accept_waveform(pcm[i : i + 512], 16000)
                if sp:
                    detected_any = True
            assert detected_any is True

        # 3. Reset clears internal state & release frees ONNX handle
        vad.reset()
        speech_after_reset, _ = vad.accept_waveform([0.0] * 4096, 16000)
        assert speech_after_reset is False
        vad.release()
        assert vad.is_loaded() is False
    finally:
        vad.release()


def test_missing_vad_model_fails_cleanly(tmp_path: Path) -> None:
    vad = SileroVadEngine(model_path=tmp_path / "does_not_exist.onnx")
    assert vad.is_model_present() is False
    with pytest.raises(VadUnavailableError):
        vad.accept_waveform([0.0] * 512, 16000)


def test_sapi_playback_availability_and_stop() -> None:
    pb = WindowsSapiPlayback()
    if sys.platform == "win32":
        voices = pb.list_voices()
        assert len(voices) >= 1
        assert any("David" in v or "Zira" in v or "Hazel" in v for v in voices)
    with pytest.raises(SapiUnavailableError):
        pb.speak_english("   ")


def test_voice_api_auth_privacy_and_zero_disk_recordings(tmp_path: Path) -> None:
    vm = VoiceManager(
        config=VoiceConfig(vad_model_path=SILERO_MODEL),
        device_manager=_fake_devices(),
        playback=_StubPlayback(),
        vad=_StubVad(speech=False),
        consent_checker=lambda: "allow",
    )
    token = _token()
    app = create_app(
        session_token=token,
        settings=AuraSettings(data_dir=tmp_path),
        voice_manager=vm,
    )
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    hdrs = _headers(token)

    # Unauthenticated voice routes rejected (401).
    assert client.get("/api/voice/status", headers={"Host": "127.0.0.1:47821"}).status_code == 401
    assert client.post("/api/voice/ptt/start", headers={"Host": "127.0.0.1:47821"}).status_code == 401

    # Devices & status succeed with auth.
    assert client.get("/api/voice/status", headers=hdrs).json()["microphone_muted"] is True
    devs = client.get("/api/voice/devices", headers=hdrs).json()
    assert len(devs["inputs"]) == 1
    assert client.post("/api/voice/devices/input", headers=hdrs, json={"device_id": "mic-1"}).status_code == 200
    assert client.post("/api/voice/devices/input", headers=hdrs, json={"device_id": "missing"}).status_code == 404

    # Hindi SAPI request rejected cleanly by schema (language must be 'en').
    bad_lang = client.post("/api/voice/sapi/speak", headers=hdrs, json={"text": "namaste", "language": "hi"})
    assert bad_lang.status_code == 422

    # Valid PTT + VAD + stop writes ZERO audio files to disk.
    assert client.post("/api/voice/ptt/start", headers=hdrs).status_code == 200
    assert client.post("/api/voice/vad/process", headers=hdrs, json={"samples": [0.0] * 512, "sample_rate": 16000}).status_code == 200
    assert client.post("/api/voice/stop", headers=hdrs).status_code == 200
    assert list(tmp_path.rglob("*.wav")) == []
    assert list(tmp_path.rglob("*.pcm")) == []
