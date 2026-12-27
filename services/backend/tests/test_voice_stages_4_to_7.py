"""Tests for Prompt 8 Stages 4-7: Offline TTS, Voice Conversation Engine, Wake Word, Auth & Security."""

from __future__ import annotations

import secrets
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import AuraSettings
from app.db.repository import SQLiteConversationRepository
from app.main import create_app
from app.voice.conversation_engine import VoiceConversationEngine
from app.voice.manager import VoiceManager
from app.voice.stt_pipeline import SttPipeline
from app.voice.tts_config import TtsPreferences
from app.voice.tts_engine import KokoroSherpaTtsEngine, WindowsSapiTtsAdapter
from app.voice.tts_manager import TtsManager
from app.voice.wake_word import SherpaKwsWakeWordEngine, WakeWordConfig, WakeWordUnavailableError


class _FakeSapi(WindowsSapiTtsAdapter):
    def __init__(self) -> None:
        super().__init__(voice_probe=["Microsoft Zira Desktop", "Microsoft David Desktop"])
        self.spoken: list[tuple[str, float, float]] = []
        self.stopped = 0

    def speak(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float = 1.0,
        volume: float = 0.9,
        cancel_event: threading.Event | None = None,
    ) -> str:
        _ = (voice, cancel_event)
        self.spoken.append((text, speed, volume))
        return "Microsoft Zira Desktop"

    def stop(self) -> None:
        self.stopped += 1


def _token() -> str:
    return secrets.token_hex(32)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Host": "127.0.0.1:47821"}


def test_tts_preferences_persist_in_sqlcipher_and_queue_bounded(tmp_path: Path) -> None:
    repo = SQLiteConversationRepository(tmp_path / "aura.db", db_key_hex=secrets.token_hex(32))
    sapi = _FakeSapi()
    kokoro = KokoroSherpaTtsEngine(model_dir=tmp_path / "missing_kokoro")
    mgr = TtsManager(repository=repo, kokoro=kokoro, sapi=sapi)
    try:
        st0 = mgr.get_status()
        assert st0.active_engine == "windows_sapi_en_only"
        assert st0.kokoro_model_present is False
        assert st0.hindi_tts_available is False
        assert st0.preferences.auto_speak is False

        # Persist non-secret preferences inside encrypted SQLCipher settings table.
        updated = mgr.update_preferences(
            TtsPreferences(
                engine="sapi",
                voice="Microsoft David Desktop",
                speed=1.3,
                volume=0.7,
                auto_speak=True,
            )
        )
        assert updated.preferences.speed == 1.3
        assert updated.preferences.auto_speak is True

        # Reloading from the same encrypted DB recovers exact preferences.
        reloaded = TtsManager(repository=repo, kokoro=kokoro, sapi=sapi)
        assert reloaded.get_preferences().voice == "Microsoft David Desktop"
        assert reloaded.get_preferences().volume == 0.7

        # Sentence-chunked bounded enqueue & immediate stop.
        long_text = " ".join(f"Sentence number {i}." for i in range(20))
        added = mgr.enqueue(long_text)
        assert added <= 8
        stopped = mgr.stop()
        assert stopped.queue_depth == 0
        assert sapi.stopped >= 1
    finally:
        mgr.shutdown()
        repo.close()


def test_kokoro_missing_model_fails_cleanly(tmp_path: Path) -> None:
    kokoro = KokoroSherpaTtsEngine(model_dir=tmp_path / "no_kokoro")
    assert kokoro.is_available() is False
    assert kokoro.list_voices() == []
    sapi = _FakeSapi()
    mgr = TtsManager(kokoro=kokoro, sapi=sapi)
    mgr.update_preferences(TtsPreferences(engine="kokoro", voice="hf_alpha"))
    assert mgr.get_status().active_engine == "unavailable"


def test_voice_conversation_dedup_auto_speak_and_barge_in() -> None:
    vm = VoiceManager(consent_checker=lambda: "allow")
    stt = SttPipeline(voice_manager=vm)
    sapi = _FakeSapi()
    tts = TtsManager(kokoro=KokoroSherpaTtsEngine(model_dir=Path(r"A:\AuraModels\nonexistent")), sapi=sapi)
    conv = VoiceConversationEngine(stt_pipeline=stt, tts_manager=tts)

    st = conv.start_session()
    assert st.session_id is not None
    assert st.auto_speak is False

    # Auto-speak OFF -> does not speak.
    assert conv.on_assistant_reply("Hello there", request_id="r1") is False

    # Enable auto-speak -> speaks once, duplicate request_id ignored!
    tts.update_preferences(TtsPreferences(auto_speak=True))
    assert conv.on_assistant_reply("Reply two", request_id="r2") is True
    assert conv.on_assistant_reply("Reply two duplicate", request_id="r2") is False

    # Barge-in stops TTS and mutes STT.
    intr = conv.interrupt()
    assert intr.state == "interrupted"
    assert sapi.stopped >= 1
    assert stt.get_status().state == "muted"


def test_wake_word_strictly_default_off_and_ram_gated(tmp_path: Path) -> None:
    ww = SherpaKwsWakeWordEngine(model_dir=tmp_path / "no_kws", ram_probe=lambda: 0.4)
    st = ww.get_status()
    assert st.enabled is False
    assert st.model_present is False
    assert st.model_loaded is False

    # Missing model fails cleanly.
    with pytest.raises(WakeWordUnavailableError):
        ww.enable(WakeWordConfig(enabled=True))
    assert ww.get_status().enabled is False

    # Simulate model files present, but low RAM blocks enable.
    fake_dir = tmp_path / "kws"
    fake_dir.mkdir()
    for fname in ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"):
        (fake_dir / fname).write_bytes(b"fake")
    ww_low = SherpaKwsWakeWordEngine(model_dir=fake_dir, ram_probe=lambda: 0.3)
    with pytest.raises(WakeWordUnavailableError, match="Insufficient free RAM"):
        ww_low.enable(WakeWordConfig(enabled=True, min_free_ram_gb=1.0))
    assert ww_low.get_status().enabled is False

    # Disable is always safe & idempotent.
    ww_low.disable()
    assert ww_low.is_loaded() is False


def test_all_new_voice_endpoints_require_auth_and_preserve_prompt6(tmp_path: Path) -> None:
    token = _token()
    hdrs = _headers(token)
    repo = SQLiteConversationRepository(tmp_path / "api.db", db_key_hex=secrets.token_hex(32))
    tts = TtsManager(repository=repo, kokoro=KokoroSherpaTtsEngine(model_dir=tmp_path / "no_k"), sapi=_FakeSapi())
    ww = SherpaKwsWakeWordEngine(model_dir=tmp_path / "no_w")
    app = create_app(
        session_token=token,
        settings=AuraSettings(data_dir=tmp_path),
        repository=repo,
        tts_manager=tts,
        wake_word_engine=ww,
    )
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    unauth = {"Host": "127.0.0.1:47821"}
    try:
        for path in (
            "/api/voice/tts/status",
            "/api/voice/conversation/status",
            "/api/voice/wake-word/status",
        ):
            assert client.get(path, headers=unauth).status_code == 401
            assert client.get(path, headers=hdrs).status_code == 200

        # Wake word missing model -> 503 honest error.
        assert (
            client.post("/api/voice/wake-word/configure", headers=hdrs, json={"enabled": True}).status_code
            == 503
        )
        # Wake word disable -> 200 OFF.
        assert client.post("/api/voice/wake-word/disable", headers=hdrs).json()["enabled"] is False

        # Barge-in endpoint works cleanly.
        assert client.post("/api/voice/conversation/interrupt", headers=hdrs).json()["state"] == "interrupted"

        # Prompt 6 still blocks Tier 3 unconditionally.
        t3 = client.post(
            "/api/tools/propose",
            headers=hdrs,
            json={"tool_name": "aura.delete_system_data", "arguments": {"target": "all"}, "surface": "main"},
        )
        assert t3.status_code == 200 and t3.json()["status"] == "blocked"
    finally:
        tts.shutdown()
        repo.close()
