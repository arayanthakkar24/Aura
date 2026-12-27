"""Prompt 8 Stage 3 tests: Offline Whisper Base INT8 STT, Silero VAD pipeline, privacy & security."""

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
from app.voice.contracts import AudioInputDevice, AudioOutputDevice
from app.voice.device_manager import DeviceManager
from app.voice.errors import AudioBufferOverflowError, VoiceError
from app.voice.manager import VoiceManager
from app.voice.stt_config import SttConfig
from app.voice.stt_engine import SherpaWhisperSttEngine, SttEngine, SttResult, SttUnavailableError
from app.voice.stt_models import discover_whisper_files
from app.voice.stt_pipeline import SttPipeline
from app.voice.stt_session import SttSession
from app.voice.vad_engine import VoiceActivityDetector

WHISPER_DIR = Path(r"A:\AuraModels\speech\stt\sherpa-onnx-whisper-base")
SILERO_MODEL = Path(r"A:\AuraModels\speech\vad\silero_vad.onnx")


def _load_wav_mono_16k(path: Path) -> tuple[list[float], int]:
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    assert sw == 2, f"Expected 16-bit PCM WAV, got width {sw}"
    ints = [s[0] for s in struct.iter_unpack("<h", raw)]
    if ch > 1:
        ints = ints[::ch]
    return [v / 32768.0 for v in ints], sr


def _fake_devices() -> DeviceManager:
    return DeviceManager(
        probe_fn=lambda: (
            [AudioInputDevice(id="mic-1", name="Test Mic", sample_rate=16000, channels=1)],
            [AudioOutputDevice(id="spk-1", name="Test Speaker")],
        )
    )


class _StubVad(VoiceActivityDetector):
    def __init__(self, speech: bool = True) -> None:
        self.speech = speech

    def is_model_present(self) -> bool:
        return True

    def is_loaded(self) -> bool:
        return False

    def accept_waveform(self, samples: list[float], sample_rate: int) -> tuple[bool, bool]:
        _ = (samples, sample_rate)
        return self.speech, not self.speech

    def reset(self) -> None:
        pass

    def release(self) -> None:
        pass


class _StubStt(SttEngine):
    def __init__(self, text: str = "Hello Aura") -> None:
        self.text = text
        self.calls = 0
        self.unloaded = 0

    def is_model_present(self) -> bool:
        return True

    def is_loaded(self) -> bool:
        return self.calls > 0

    def is_quantized(self) -> bool:
        return True

    def transcribe(self, samples, sample_rate, *, language="auto", cancel_event=None) -> SttResult:
        _ = (sample_rate, cancel_event)
        self.calls += 1
        return SttResult(
            text=self.text,
            language=language,
            duration_seconds=round(len(samples) / 16000.0, 2),
            inference_ms=42.0,
        )

    def unload(self) -> None:
        self.unloaded += 1


def test_whisper_model_discovery_prefers_int8_and_missing_dir_fails(tmp_path: Path) -> None:
    files = discover_whisper_files(WHISPER_DIR)
    assert files is not None
    assert files.quantized_int8 is True
    assert files.encoder.name.endswith(".int8.onnx")
    assert files.decoder.name.endswith(".int8.onnx")
    assert files.tokens.is_file()

    assert discover_whisper_files(tmp_path / "missing") is None
    engine = SherpaWhisperSttEngine(SttConfig(model_dir=tmp_path / "missing"))
    with pytest.raises(SttUnavailableError):
        engine.transcribe([0.1] * 1600, 16000)


def test_low_ram_oom_guard_blocks_model_load() -> None:
    engine = SherpaWhisperSttEngine(
        SttConfig(model_dir=WHISPER_DIR, min_free_ram_gb=2.0),
        ram_probe=lambda: 0.4,
    )
    with pytest.raises(SttUnavailableError, match="Insufficient free RAM"):
        engine.transcribe([0.1] * 1600, 16000)
    assert engine.is_loaded() is False


def test_stt_session_bounds_invalid_rate_and_cleanup() -> None:
    sess = SttSession(max_seconds=1, sample_rate=16000)
    sess.start()
    with pytest.raises(VoiceError):
        sess.append([0.0] * 100, 44100, speech_detected=False)
    sess.append([0.1] * 10000, 16000, speech_detected=True)
    with pytest.raises(AudioBufferOverflowError):
        sess.append([0.1] * 10000, 16000, speech_detected=True)
    assert sess.buffered_seconds() == 0.0
    assert sess.speech_seen() is False


def test_pipeline_silence_skip_cancel_and_api_auth(tmp_path: Path) -> None:
    vm = VoiceManager(
        device_manager=_fake_devices(),
        vad=_StubVad(speech=False),
        consent_checker=lambda: "allow",
    )
    stub_stt = _StubStt("Check Aura status")
    pipe = SttPipeline(voice_manager=vm, engine=stub_stt)

    # Pure digital silence skips STT load completely (returns empty transcript).
    pipe.start_ptt()
    pipe.push_audio_chunk([0.0] * 512, 16000)
    res_sil = pipe.finish_and_transcribe()
    assert res_sil.text == ""
    assert stub_stt.calls == 0

    # Cancel clears buffer and sets state back to muted.
    pipe.start_ptt()
    pipe.push_audio_chunk([0.2] * 512, 16000)
    st_c = pipe.cancel_or_mute()
    assert st_c.state == "muted"
    assert st_c.buffered_seconds == 0.0

    # API auth & full flow (never saves audio files, never auto-executes tools).
    token = secrets.token_hex(32)
    hdrs = {"Authorization": f"Bearer {token}", "Host": "127.0.0.1:47821"}
    app = create_app(
        session_token=token,
        settings=AuraSettings(data_dir=tmp_path),
        voice_manager=vm,
        stt_pipeline=pipe,
    )
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    assert client.get("/api/voice/stt/status", headers={"Host": "127.0.0.1:47821"}).status_code == 401
    assert client.post("/api/voice/stt/start", headers={"Host": "127.0.0.1:47821"}).status_code == 401

    assert client.post("/api/voice/stt/start", headers=hdrs).status_code == 200
    assert client.post("/api/voice/stt/chunk", headers=hdrs, json={"samples": [0.25] * 512, "sample_rate": 16000}).status_code == 200
    fin = client.post("/api/voice/stt/finish", headers=hdrs, json={"language": "en"})
    assert fin.status_code == 200
    assert fin.json()["text"] == "Check Aura status"
    assert list(tmp_path.rglob("*.wav")) == []
    assert list(tmp_path.rglob("*.pcm")) == []


def test_real_whisper_base_int8_english_sample_and_technical_phrase(tmp_path: Path) -> None:
    engine = SherpaWhisperSttEngine(SttConfig(model_dir=WHISPER_DIR, num_threads=2, min_free_ram_gb=0.5))
    try:
        # 1. Official English test_wavs/0.wav
        wav0 = WHISPER_DIR / "test_wavs" / "0.wav"
        samples, sr = _load_wav_mono_16k(wav0)
        res = engine.transcribe(samples, sr, language="en")
        assert len(res.text) > 10
        assert "after early nightfall" in res.text.lower() or "yellow lamps" in res.text.lower()

        # 2. Technical phrase via Windows SAPI WAV (zero mic access!)
        if sys.platform == "win32":
            tech_wav = tmp_path / "tech.wav"
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono); "
                f"$s.SetOutputToWaveFile('{tech_wav}', $fmt); "
                "$s.Speak('Aura uses Python FastAPI and SQLite encryption locally.'); "
                "$s.Dispose()"
            )
            subprocess.check_call(["powershell", "-NoProfile", "-Command", ps], timeout=15)
            tech_pcm, tech_sr = _load_wav_mono_16k(tech_wav)
            tech_res = engine.transcribe(tech_pcm, tech_sr, language="en")
            assert len(tech_res.text) > 5
    finally:
        engine.unload()
