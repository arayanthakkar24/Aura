"""Prompt 7 Stage 2 tests: OllamaProvider, loopback security, streaming, cancel, tool safety."""

from __future__ import annotations

import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import AuraSettings
from app.db.repository import SQLiteConversationRepository
from app.main import create_app
from app.providers.mock import MockProvider
from app.providers.ollama import (
    OllamaProvider,
    build_context_messages,
    validate_loopback_ollama_url,
)
from app.providers.router import resolve_provider


def _token() -> str:
    return secrets.token_hex(32)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Host": "127.0.0.1:47821"}


class _FakeOllamaState:
    def __init__(self) -> None:
        self.models: list[str] = ["qwen3:1.7b"]
        self.loaded: list[str] = []
        self.mode: str = "stream_ok"  # stream_ok | slow | timeout | tool_calls | oversize
        self.last_request: dict[str, Any] = {}
        self.tokens: list[str] = ["Hello ", "from ", "local Aura!"]
        self.tool_calls: list[dict[str, Any]] = []


def _start_fake_ollama(state: _FakeOllamaState) -> tuple[ThreadingHTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            _ = (format, args)

        def do_GET(self) -> None:
            if self.path == "/api/tags":
                body = json.dumps({"models": [{"name": m} for m in state.models]}).encode("utf-8")
            elif self.path == "/api/ps":
                body = json.dumps({"models": [{"name": m} for m in state.loaded]}).encode("utf-8")
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            state.last_request = json.loads(raw.decode("utf-8"))

            if state.mode == "timeout":
                time.sleep(2.5)
                return

            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()

            if state.mode == "oversize":
                chunk = json.dumps({"message": {"content": "A" * 20_000}, "done": False}) + "\n"
                for _ in range(4):
                    try:
                        self.wfile.write(chunk.encode("utf-8"))
                        self.wfile.flush()
                    except OSError:
                        return
                return

            if state.mode == "slow":
                for i in range(40):
                    line = json.dumps({"message": {"content": f"tok{i} "}, "done": False}) + "\n"
                    try:
                        self.wfile.write(line.encode("utf-8"))
                        self.wfile.flush()
                    except OSError:
                        return
                    time.sleep(0.08)
                return

            if state.mode == "tool_calls":
                line = json.dumps({"message": {"content": "", "tool_calls": state.tool_calls}, "done": False}) + "\n"
                self.wfile.write(line.encode("utf-8"))
                self.wfile.write(json.dumps({"message": {"content": ""}, "done": True}).encode("utf-8") + b"\n")
                self.wfile.flush()
                return

            for tok in state.tokens:
                line = json.dumps({"message": {"content": tok}, "done": False}) + "\n"
                self.wfile.write(line.encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(json.dumps({"message": {"content": ""}, "done": True}).encode("utf-8") + b"\n")
            self.wfile.flush()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://0.0.0.0:11434",
        "http://192.168.1.50:11434",
        "https://example.com:11434",
        "ftp://127.0.0.1:11434",
        "http://user:pass@127.0.0.1:11434",
    ],
)
def test_ollama_rejects_non_loopback_and_bad_urls(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_loopback_ollama_url(bad_url)
    with pytest.raises(ValueError):
        OllamaProvider(host_url=bad_url)


@pytest.mark.parametrize("bad_model", ["qwen3:latest", "qwen3:4b", "llama3.2:3b", "evil:model"])
def test_ollama_rejects_unapproved_models(bad_model: str) -> None:
    with pytest.raises(ValueError):
        OllamaProvider(model=bad_model)


def test_context_budget_trimming_and_secret_redaction() -> None:
    secret_hex = "a" * 64
    history = [("user", f"old message {i} " + ("x" * 600)) for i in range(40)]
    history.append(("user", f"my key is Bearer SuperSecretToken999 and {secret_hex}"))
    msgs = build_context_messages("current question", history, num_ctx=4096)
    assert msgs[0]["role"] == "system"
    assert msgs[-1] == {"role": "user", "content": "current question"}
    total_chars = sum(len(m["content"]) for m in msgs)
    # Must stay strictly under 4096 tokens (~16384 chars) with reserve for reply.
    assert total_chars < 4096 * 4
    joined = " ".join(m["content"] for m in msgs)
    assert "SuperSecretToken999" not in joined
    assert secret_hex not in joined


def test_health_states_router_and_fallback() -> None:
    state = _FakeOllamaState()
    srv, url = _start_fake_ollama(state)
    try:
        # 1. Connected but not loaded
        prov = resolve_provider(AuraSettings(provider="auto", ollama_host=url))
        assert isinstance(prov, OllamaProvider)
        st = prov.check_status_sync()
        assert st.state == "ollama_connected"
        assert st.model == "qwen3:1.7b"
        assert st.model_loaded is False

        # 2. Loaded in RAM
        state.loaded = ["qwen3:1.7b"]
        st2 = prov.check_status_sync()
        assert st2.state == "model_loaded"
        assert st2.model_loaded is True

        # 3. Model missing -> auto falls back transparently to MockProvider
        state.models = ["other:model"]
        fb = resolve_provider(AuraSettings(provider="auto", ollama_host=url))
        assert isinstance(fb, MockProvider)
        import asyncio
        fb_status = asyncio.run(fb.check_status())
        assert fb_status.fallback_active is True
        assert fb_status.state == "offline"
        assert "not installed" in fb_status.detail

        # 4. Strict ollama mode reports model_unavailable honestly
        strict_prov = resolve_provider(AuraSettings(provider="ollama", ollama_host=url))
        assert strict_prov.check_status_sync().state == "model_unavailable"

        # 5. Explicit mock mode never hides itself
        mock_p = resolve_provider(AuraSettings(provider="mock", ollama_host=url))
        assert isinstance(mock_p, MockProvider)
        assert asyncio.run(mock_p.check_status()).state == "mock_active"
    finally:
        srv.shutdown()
        srv.server_close()

    # 6. Server offline -> auto falls back to MockProvider with fallback_active=True
    offline_fb = resolve_provider(AuraSettings(provider="auto", ollama_host=url))
    assert isinstance(offline_fb, MockProvider)
    assert offline_fb._fallback_active is True


def test_streaming_encrypted_persistence_and_no_cross_conv_leak(tmp_path: Path) -> None:
    state = _FakeOllamaState()
    srv, url = _start_fake_ollama(state)
    repo = SQLiteConversationRepository(tmp_path / "aura.db", db_key_hex=secrets.token_hex(32))
    token = _token()
    prov = OllamaProvider(host_url=url, model="qwen3:1.7b", num_ctx=4096, num_gpu=0, think=False)
    app = create_app(
        session_token=token,
        settings=AuraSettings(data_dir=tmp_path, provider="ollama", ollama_host=url),
        provider=prov,
        repository=repo,
    )
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    hdrs = _headers(token)
    try:
        # Put secret text in conv-other — must NOT leak into conv-main prompt.
        repo.add_message("conv-other", "user", "UNRELATED_CANARY_445566", provider="user")

        with client.stream(
            "POST",
            "/api/chat/stream",
            headers=hdrs,
            json={"conversation_id": "conv-main", "message": "Hello Aura", "request_id": "req-1"},
        ) as resp:
            assert resp.status_code == 200
            events = [json.loads(line) for line in resp.iter_lines() if line.strip()]

        types = [e["type"] for e in events]
        assert types[0] == "start"
        assert "token" in types
        assert types[-1] == "done"
        assert events[-1]["reply"] == "Hello from local Aura!"

        # Check prompt sent to Ollama enforced CPU-first, think=false, num_ctx=4096, no leak.
        assert state.last_request["model"] == "qwen3:1.7b"
        assert state.last_request["options"]["num_ctx"] == 4096
        assert state.last_request["options"]["num_gpu"] == 0
        assert state.last_request["think"] is False
        assert state.last_request["keep_alive"] == "5m"
        assert "UNRELATED_CANARY_445566" not in json.dumps(state.last_request)

        # Encrypted persistence contains exactly 2 messages (user + assistant).
        msgs = repo.get_messages("conv-main")
        assert len(msgs) == 2
        assert msgs[0].role == "user"
        assert msgs[1].content == "Hello from local Aura!"
        assert msgs[1].provider == "ollama"
        raw_db = (tmp_path / "aura.db").read_bytes()
        assert not raw_db.startswith(b"SQLite format 3\x00")
    finally:
        repo.close()
        srv.shutdown()
        srv.server_close()


def test_cancel_stream_prevents_partial_persistence(tmp_path: Path) -> None:
    state = _FakeOllamaState()
    state.mode = "slow"
    srv, url = _start_fake_ollama(state)
    repo = SQLiteConversationRepository(tmp_path / "cancel.db", db_key_hex=secrets.token_hex(32))
    token = _token()
    prov = OllamaProvider(host_url=url, response_timeout_s=10.0)
    app = create_app(
        session_token=token,
        settings=AuraSettings(data_dir=tmp_path, provider="ollama", ollama_host=url),
        provider=prov,
        repository=repo,
    )
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    hdrs = _headers(token)
    try:
        events: list[dict[str, Any]] = []

        def cancel_soon() -> None:
            time.sleep(0.25)
            r = client.post("/api/chat/cancel", headers=hdrs, json={"request_id": "req-cancel"})
            assert r.status_code == 200
            assert r.json()["cancelled"] is True

        ct = threading.Thread(target=cancel_soon)
        ct.start()
        with client.stream(
            "POST",
            "/api/chat/stream",
            headers=hdrs,
            json={"conversation_id": "conv-c", "message": "Long story", "request_id": "req-cancel"},
        ) as resp:
            for line in resp.iter_lines():
                if line.strip():
                    events.append(json.loads(line))
        ct.join(timeout=3.0)

        assert any(e["type"] == "cancelled" for e in events)
        assert not any(e["type"] == "done" for e in events)
        # ZERO partial or orphan messages persisted!
        assert repo.get_messages("conv-c") == []
    finally:
        repo.close()
        srv.shutdown()
        srv.server_close()


def test_timeout_and_oversize_errors_do_not_persist(tmp_path: Path) -> None:
    state = _FakeOllamaState()
    state.mode = "timeout"
    srv, url = _start_fake_ollama(state)
    repo = SQLiteConversationRepository(tmp_path / "err.db", db_key_hex=secrets.token_hex(32))
    token = _token()
    prov = OllamaProvider(host_url=url, response_timeout_s=0.4, max_response_bytes=32_768)
    app = create_app(
        session_token=token,
        settings=AuraSettings(data_dir=tmp_path, provider="ollama", ollama_host=url),
        provider=prov,
        repository=repo,
    )
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    hdrs = _headers(token)
    try:
        r_to = client.post(
            "/api/chat",
            headers=hdrs,
            json={"conversation_id": "conv-to", "message": "hi"},
        )
        assert r_to.status_code == 504
        assert repo.get_messages("conv-to") == []

        state.mode = "oversize"
        r_big = client.post(
            "/api/chat",
            headers=hdrs,
            json={"conversation_id": "conv-big", "message": "hi"},
        )
        assert r_big.status_code == 502
        assert repo.get_messages("conv-big") == []
    finally:
        repo.close()
        srv.shutdown()
        srv.server_close()


def test_untrusted_tool_calls_routed_through_prompt6_approval_engine(tmp_path: Path) -> None:
    state = _FakeOllamaState()
    state.mode = "tool_calls"
    state.tool_calls = [
        {
            "function": {
                "name": "aura_create_sandbox_file",
                "arguments": {"relative_path": "ai_proposed.txt", "content": "untrusted"},
            }
        },
        {
            "function": {
                "name": "aura_delete_system_data",
                "arguments": {"target": "everything"},
            }
        },
        {
            "function": {
                "name": "powershell_exec",
                "arguments": {"cmd": "Remove-Item -Recurse C:\\"},
            }
        },
    ]
    srv, url = _start_fake_ollama(state)
    repo = SQLiteConversationRepository(tmp_path / "tools.db", db_key_hex=secrets.token_hex(32))
    token = _token()
    prov = OllamaProvider(host_url=url)
    app = create_app(
        session_token=token,
        settings=AuraSettings(data_dir=tmp_path, provider="ollama", ollama_host=url),
        provider=prov,
        repository=repo,
    )
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    hdrs = _headers(token)
    try:
        res = client.post(
            "/api/chat",
            headers=hdrs,
            json={"conversation_id": "conv-t", "message": "create file and delete all", "surface": "main"},
        )
        assert res.status_code == 200
        body = res.json()
        by_name = {tp["tool_name"]: tp for tp in body["tool_proposals"]}

        # Tier 2 requires explicit Main Window approval — NOT executed!
        assert by_name["aura.create_sandbox_file"]["status"] == "pending_approval"
        assert not (tmp_path / "sandbox" / "ai_proposed.txt").exists()
        assert len(body["pending_approval_ids"]) == 1

        # Tier 3 & unknown shell command blocked unconditionally!
        assert by_name["aura.delete_system_data"]["status"] == "blocked"
        assert by_name["powershell_exec"]["status"] == "blocked"
    finally:
        repo.close()
        srv.shutdown()
        srv.server_close()
