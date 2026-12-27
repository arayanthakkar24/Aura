"""Backend API, authentication, Host/Origin, schema, and MockProvider tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import AuraSettings
from app.main import create_app

TEST_TOKEN = "a" * 64
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def _client() -> TestClient:
    app = create_app(
        session_token=TEST_TOKEN,
        allowed_hosts=frozenset({"127.0.0.1", "localhost", "::1"}),
    )
    return TestClient(app, base_url="http://127.0.0.1:47821")


def test_create_app_rejects_weak_token() -> None:
    with pytest.raises(ValueError):
        create_app(session_token="")
    with pytest.raises(ValueError):
        create_app(session_token="short")


def test_health_is_minimal_and_unauthenticated() -> None:
    client = _client()
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/status"),
        ("GET", "/api/settings"),
        ("GET", "/api/conversations"),
        ("POST", "/api/conversations"),
        ("GET", "/api/conversations/search?q=hi"),
        ("GET", "/api/conversations/abc/messages"),
        ("POST", "/api/chat"),
    ],
)
def test_missing_auth_rejected(method: str, path: str) -> None:
    client = _client()
    res = client.request(method, path)
    assert res.status_code == 401


def test_invalid_auth_rejected() -> None:
    client = _client()
    res = client.get("/api/status", headers={"Authorization": "Bearer wrong-token"})
    assert res.status_code == 401


def test_host_header_validation_blocks_dns_rebinding() -> None:
    client = _client()
    res = client.get("/health", headers={"Host": "evil.example.com"})
    assert res.status_code == 403


def test_origin_validation_blocks_foreign_origin() -> None:
    client = _client()
    res = client.get(
        "/api/status",
        headers={**AUTH_HEADERS, "Origin": "https://attacker.example"},
    )
    assert res.status_code == 403


def test_origin_validation_allows_tauri_origin() -> None:
    client = _client()
    res = client.get(
        "/api/status",
        headers={**AUTH_HEADERS, "Origin": "http://tauri.localhost"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["provider"] == "mock"
    assert body["persistence_mode"] == "ephemeral-memory"
    assert body["encryption_decision"] == "pending-D1"
    assert body["cloud_enabled"] is False
    assert body["telemetry_enabled"] is False
    assert body["allow_shell_exec"] is False


def test_authenticated_chat_mock_provider_and_history() -> None:
    client = _client()
    chat_res = client.post(
        "/api/chat",
        headers=AUTH_HEADERS,
        json={"conversation_id": "conv-1", "message": "Hello Aura", "surface": "main"},
    )
    assert chat_res.status_code == 200
    data = chat_res.json()
    assert data["reply"] == "Hello! I'm Aura, your local personal assistant. How can I help you?"
    assert data["provider"] == "mock"

    hist_res = client.get("/api/conversations/conv-1/messages", headers=AUTH_HEADERS)
    assert hist_res.status_code == 200
    assert len(hist_res.json()["messages"]) == 2

    search_res = client.get("/api/conversations/search?q=Hello", headers=AUTH_HEADERS)
    assert search_res.status_code == 200
    assert len(search_res.json()["conversations"]) == 1


def test_invalid_schema_rejected() -> None:
    client = _client()
    bad_extra = client.post(
        "/api/chat",
        headers=AUTH_HEADERS,
        json={"conversation_id": "c1", "message": "hi", "extra_field": 123},
    )
    assert bad_extra.status_code == 422

    bad_empty = client.post(
        "/api/chat",
        headers=AUTH_HEADERS,
        json={"conversation_id": "c1", "message": ""},
    )
    assert bad_empty.status_code == 422


def test_oversized_payload_rejected() -> None:
    client = _client()
    res = client.post(
        "/api/chat",
        headers=AUTH_HEADERS,
        json={"conversation_id": "c1", "message": "x" * 70_000},
    )
    assert res.status_code == 413


def test_ollama_host_validator_blocks_lan_and_external() -> None:
    assert AuraSettings(ollama_host="http://127.0.0.1:11434").ollama_host == "http://127.0.0.1:11434"
    assert AuraSettings(ollama_host="http://[::1]:11434").ollama_host == "http://[::1]:11434"
    for bad in ("http://0.0.0.0:11434", "https://example.com", "ftp://127.0.0.1:11434"):
        with pytest.raises(ValidationError):
            AuraSettings(ollama_host=bad)
