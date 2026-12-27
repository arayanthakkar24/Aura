"""Comprehensive tests for Prompt 6: Risk-Based Approval Engine, Safe Tools & Audit Logging."""

from __future__ import annotations

import hashlib
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlcipher3.dbapi2 as sqlcipher
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from app.approval.manager import ApprovalManager, InMemoryProposalStore, SQLiteProposalStore
from app.audit.logger import InMemoryAuditLogger, SQLiteAuditLogger, redact_value
from app.core.config import AuraSettings
from app.db.repository import SQLiteConversationRepository
from app.db.schema import (
    MIGRATION_V1_SQL,
    SCHEMA_VERSION,
    apply_migrations,
    connect_encrypted_sqlite,
)
from app.main import create_app
from app.policy.engine import PolicyEngine
from app.tools.builtins import build_default_registry
from app.tools.registry import ToolExecutionContext, ToolRegistry, ToolSpec


def _make_token() -> str:
    return secrets.token_hex(32)


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Host": "127.0.0.1:47821"}


def _make_encrypted_app(tmp_path: Path) -> tuple[TestClient, str, SQLiteConversationRepository, Path]:
    token = _make_token()
    data_dir = tmp_path / "data"
    db_path = data_dir / "aura.db"
    key = secrets.token_hex(32)
    repo = SQLiteConversationRepository(db_path, db_key_hex=key)
    cfg = AuraSettings(data_dir=data_dir, ticket_ttl_seconds=60)
    app = create_app(session_token=token, settings=cfg, repository=repo)
    client = TestClient(app, base_url="http://127.0.0.1:47821")
    return client, token, repo, data_dir / "sandbox"


def test_unauthorized_requests_rejected_on_all_new_endpoints(tmp_path: Path) -> None:
    client, token, repo, _ = _make_encrypted_app(tmp_path)
    try:
        bad = {"Host": "127.0.0.1:47821"}
        assert client.get("/api/tools", headers=bad).status_code == 401
        assert client.post("/api/tools/propose", headers=bad, json={"tool_name": "aura.get_status"}).status_code == 401
        assert client.get("/api/approvals/pending", headers=bad).status_code == 401
        assert (
            client.post(
                "/api/approvals/decide",
                headers=bad,
                json={"approval_id": "x", "decision": "deny", "action_hash": "a" * 64, "surface": "main"},
            ).status_code
            == 401
        )
        assert client.get("/api/audit", headers=bad).status_code == 401

        # Sanity check valid auth works.
        ok = client.get("/api/tools", headers=_auth_headers(token))
        assert ok.status_code == 200
        ids = {t["tool_id"] for t in ok.json()["tools"]}
        assert "aura.get_status" in ids
        assert "aura.create_sandbox_file" in ids
        assert "aura.delete_system_data" in ids
    finally:
        repo.close()


def test_tier_classification_and_unknown_tool_rejection(tmp_path: Path) -> None:
    client, token, repo, _ = _make_encrypted_app(tmp_path)
    headers = _auth_headers(token)
    try:
        tools = {t["tool_id"]: t for t in client.get("/api/tools", headers=headers).json()["tools"]}
        assert tools["aura.get_status"]["risk_tier"] == 0
        assert tools["aura.get_local_time"]["risk_tier"] == 0
        assert tools["aura.get_app_info"]["risk_tier"] == 0
        assert tools["aura.read_sandbox_file"]["risk_tier"] == 1
        assert tools["aura.create_sandbox_file"]["risk_tier"] == 2
        assert tools["aura.delete_system_data"]["risk_tier"] == 3
        assert tools["aura.delete_system_data"]["blocked_by_policy"] is True
        assert tools["aura.delete_system_data"]["available"] is False

        # Unknown tool blocked and audited.
        r = client.post(
            "/api/tools/propose",
            headers=headers,
            json={"tool_name": "os.system", "arguments": {"cmd": "whoami"}, "surface": "main"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "blocked"
        assert body["risk_tier"] == 3

        # Tier 3 explicitly blocked unconditionally even from Main Window.
        t3 = client.post(
            "/api/tools/propose",
            headers=headers,
            json={"tool_name": "aura.delete_system_data", "arguments": {"target": "all"}, "surface": "main"},
        )
        assert t3.status_code == 200
        assert t3.json()["status"] == "blocked"
        assert t3.json()["risk_tier"] == 3
    finally:
        repo.close()


def test_invalid_schema_extra_args_and_path_traversal_rejected(tmp_path: Path) -> None:
    client, token, repo, sandbox = _make_encrypted_app(tmp_path)
    headers = _auth_headers(token)
    try:
        # Extra unexpected field rejected by extra="forbid".
        r_extra = client.post(
            "/api/tools/propose",
            headers=headers,
            json={"tool_name": "aura.get_status", "arguments": {"shell": True}, "surface": "main"},
        )
        assert r_extra.status_code == 400

        # Path traversal, absolute path, drive letter, sensitive filenames rejected.
        for bad_path in (
            "../aura.db",
            "..\\..\\Windows\\System32\\cmd.exe",
            "C:/Windows/win.ini",
            "/etc/passwd",
            ".env",
            "aura.db",
            "sub/../../secret.txt",
            "keys/private.pem",
        ):
            res = client.post(
                "/api/tools/propose",
                headers=headers,
                json={
                    "tool_name": "aura.create_sandbox_file",
                    "arguments": {"relative_path": bad_path, "content": "nope"},
                    "surface": "main",
                },
            )
            assert res.status_code == 400, f"Expected 400 for {bad_path}, got {res.status_code}"

        # Disallowed file extension (.ps1) rejected on Tier 2 approval execution.
        p_ext = client.post(
            "/api/tools/propose",
            headers=headers,
            json={
                "tool_name": "aura.create_sandbox_file",
                "arguments": {"relative_path": "script.ps1", "content": "echo hi"},
                "surface": "main",
            },
        )
        assert p_ext.status_code == 200
        prev = p_ext.json()["approval_preview"]
        dec = client.post(
            "/api/approvals/decide",
            headers=headers,
            json={
                "approval_id": prev["approval_id"],
                "decision": "approve",
                "action_hash": prev["action_hash"],
                "surface": "main",
            },
        )
        assert dec.status_code == 200
        assert dec.json()["status"] == "failed"
        assert not (sandbox / "script.ps1").exists()
    finally:
        repo.close()


def test_tier0_and_tier1_execute_and_tier2_full_approval_flow(tmp_path: Path) -> None:
    client, token, repo, sandbox = _make_encrypted_app(tmp_path)
    headers = _auth_headers(token)
    try:
        # Tier 0 executes immediately.
        st = client.post(
            "/api/tools/propose",
            headers=headers,
            json={"tool_name": "aura.get_status", "arguments": {}, "surface": "main"},
        )
        assert st.status_code == 200
        assert st.json()["status"] == "executed"
        assert st.json()["result"]["encryption_active"] is True
        assert st.json()["result"]["allow_shell_exec"] is False

        lt = client.post(
            "/api/tools/propose",
            headers=headers,
            json={"tool_name": "aura.get_local_time", "arguments": {}, "surface": "hud"},
        )
        assert lt.status_code == 200
        assert lt.json()["status"] == "executed"
        assert "local_iso" in lt.json()["result"]

        # Tier 2 requires explicit Main Window approval; HUD proposal is blocked.
        hud_t2 = client.post(
            "/api/tools/propose",
            headers=headers,
            json={
                "tool_name": "aura.create_sandbox_file",
                "arguments": {"relative_path": "hud_blocked.txt", "content": "x"},
                "surface": "hud",
            },
        )
        assert hud_t2.status_code == 200
        assert hud_t2.json()["status"] == "blocked"
        assert not (sandbox / "hud_blocked.txt").exists()

        # Valid Tier 2 proposal from Main Window stays pending until approved.
        secret_body = "CANARY_FILE_CONTENT_DO_NOT_AUDIT_7711"
        prop = client.post(
            "/api/tools/propose",
            headers=headers,
            json={
                "tool_name": "aura.create_sandbox_file",
                "arguments": {"relative_path": "notes/welcome.txt", "content": secret_body},
                "surface": "main",
            },
        )
        assert prop.status_code == 200
        body = prop.json()
        assert body["status"] == "pending_approval"
        preview = body["approval_preview"]
        assert preview["requires_main_window"] is True
        assert preview["parameters"]["content"] == "[REDACTED]"
        assert not (sandbox / "notes" / "welcome.txt").exists()

        # Pending list exposes preview.
        pend = client.get("/api/approvals/pending", headers=headers).json()["approvals"]
        assert len(pend) == 1
        assert pend[0]["approval_id"] == preview["approval_id"]

        # HUD CANNOT approve Tier 2 proposal (403).
        hud_decide = client.post(
            "/api/approvals/decide",
            headers=headers,
            json={
                "approval_id": preview["approval_id"],
                "decision": "approve",
                "action_hash": preview["action_hash"],
                "surface": "hud",
            },
        )
        assert hud_decide.status_code == 403
        assert not (sandbox / "notes" / "welcome.txt").exists()

        # Action hash mismatch / parameter substitution rejected (400).
        bad_hash = client.post(
            "/api/approvals/decide",
            headers=headers,
            json={
                "approval_id": preview["approval_id"],
                "decision": "approve",
                "action_hash": "f" * 64,
                "surface": "main",
            },
        )
        assert bad_hash.status_code == 400
        assert not (sandbox / "notes" / "welcome.txt").exists()

        # Approve from Main Window executes and creates file inside sandbox.
        ok_dec = client.post(
            "/api/approvals/decide",
            headers=headers,
            json={
                "approval_id": preview["approval_id"],
                "decision": "approve",
                "action_hash": preview["action_hash"],
                "surface": "main",
            },
        )
        assert ok_dec.status_code == 200
        dec_body = ok_dec.json()
        assert dec_body["status"] == "executed"
        assert dec_body["ticket_id"]
        created_path = sandbox / "notes" / "welcome.txt"
        assert created_path.read_text(encoding="utf-8") == secret_body

        # Tier 1 read tool works inside sandbox.
        read_res = client.post(
            "/api/tools/propose",
            headers=headers,
            json={
                "tool_name": "aura.read_sandbox_file",
                "arguments": {"relative_path": "notes/welcome.txt"},
                "surface": "main",
            },
        )
        assert read_res.status_code == 200
        assert read_res.json()["result"]["content"] == secret_body

        # Replay of consumed ticket rejected (400).
        replay = client.post(
            "/api/approvals/decide",
            headers=headers,
            json={
                "approval_id": preview["approval_id"],
                "decision": "approve",
                "action_hash": preview["action_hash"],
                "surface": "main",
            },
        )
        assert replay.status_code == 400

        # Audit log records full lifecycle AND redacts token & file content.
        audit_res = client.get("/api/audit?limit=100", headers=headers)
        assert audit_res.status_code == 200
        events = audit_res.json()["events"]
        event_types = {e["event_type"] for e in events}
        assert {
            "tool_proposal_created",
            "policy_evaluated",
            "approval_requested",
            "approval_granted",
            "tool_execution_started",
            "tool_execution_completed",
            "tool_blocked",
        }.issubset(event_types)
        serialized = str(events)
        assert token not in serialized
        assert secret_body not in serialized
    finally:
        repo.close()


def test_reject_flow_does_not_execute(tmp_path: Path) -> None:
    client, token, repo, sandbox = _make_encrypted_app(tmp_path)
    headers = _auth_headers(token)
    try:
        prop = client.post(
            "/api/tools/propose",
            headers=headers,
            json={
                "tool_name": "aura.create_sandbox_file",
                "arguments": {"relative_path": "denied.txt", "content": "nope"},
                "surface": "main",
            },
        ).json()["approval_preview"]

        rej = client.post(
            "/api/approvals/decide",
            headers=headers,
            json={
                "approval_id": prop["approval_id"],
                "decision": "deny",
                "action_hash": prop["action_hash"],
                "surface": "main",
            },
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "rejected"
        assert not (sandbox / "denied.txt").exists()

        # Subsequent approve after reject is blocked.
        after = client.post(
            "/api/approvals/decide",
            headers=headers,
            json={
                "approval_id": prop["approval_id"],
                "decision": "approve",
                "action_hash": prop["action_hash"],
                "surface": "main",
            },
        )
        assert after.status_code == 400
    finally:
        repo.close()


def test_expired_ticket_and_session_mismatch_and_concurrent_race(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    ctx = ToolExecutionContext(
        data_dir=str(tmp_path),
        sandbox_dir=str(sandbox),
        provider_name="mock",
        persistence_mode="sqlite",
        encryption_active=True,
    )
    store = InMemoryProposalStore()
    audit = InMemoryAuditLogger()
    sess_a = hashlib.sha256(b"session-a").hexdigest()
    sess_b = hashlib.sha256(b"session-b").hexdigest()
    manager = ApprovalManager(
        registry=build_default_registry(),
        policy=PolicyEngine(),
        store=store,
        audit=audit,
        context=ctx,
        session_id=sess_a,
        ticket_ttl_seconds=60,
    )

    # 1. Expired ticket rejected.
    p_exp = manager.propose(
        tool_name="aura.create_sandbox_file",
        arguments={"relative_path": "exp.txt", "content": "x"},
        surface="main",
    ).approval_preview
    assert p_exp is not None
    stored = store.get(p_exp.approval_id)
    assert stored is not None
    stored.expires_at = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
    exp_res = manager.decide(
        approval_id=p_exp.approval_id,
        decision="approve",
        action_hash=p_exp.action_hash,
        surface="main",
    )
    assert exp_res.status == "expired"
    assert not (sandbox / "exp.txt").exists()
    assert any(e.event_type == "approval_expired" for e in audit.list_recent())

    # 2. Session mismatch rejected.
    p_sess = manager.propose(
        tool_name="aura.create_sandbox_file",
        arguments={"relative_path": "sess.txt", "content": "x"},
        surface="main",
    ).approval_preview
    assert p_sess is not None
    with pytest.raises(PermissionError):
        manager.decide(
            approval_id=p_sess.approval_id,
            decision="approve",
            action_hash=p_sess.action_hash,
            surface="main",
            caller_session_id=sess_b,
        )
    assert not (sandbox / "sess.txt").exists()

    # 3. Concurrent approval race: exactly 1 succeeds, others rejected.
    p_race = manager.propose(
        tool_name="aura.create_sandbox_file",
        arguments={"relative_path": "race.txt", "content": "once"},
        surface="main",
    ).approval_preview
    assert p_race is not None
    barrier = threading.Barrier(6)

    def attempt(_: int) -> str:
        barrier.wait()
        try:
            r = manager.decide(
                approval_id=p_race.approval_id,
                decision="approve",
                action_hash=p_race.action_hash,
                surface="main",
            )
            return r.status
        except ValueError:
            return "rejected_replay"

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(attempt, range(6)))

    assert outcomes.count("executed") == 1
    assert outcomes.count("rejected_replay") == 5
    assert (sandbox / "race.txt").read_text(encoding="utf-8") == "once"


def test_audit_append_only_triggers_and_v1_to_v2_migration(tmp_path: Path) -> None:
    db_file = tmp_path / "v1_upgrade.db"
    key = secrets.token_hex(32)
    conn = connect_encrypted_sqlite(db_file, key)
    try:
        # Simulate an existing v1 encrypted database.
        with conn:
            conn.executescript(MIGRATION_V1_SQL)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (1, '2026-12-27T00:00:00Z')"
            )
        assert apply_migrations(conn, applied_at="2026-12-28T00:00:00Z") == SCHEMA_VERSION

        # Verify append-only triggers block UPDATE and DELETE on audit_events.
        lock = threading.Lock()
        audit = SQLiteAuditLogger(conn, lock)
        evt_id = audit.record("tool_proposal_created", tool_name="aura.get_status", risk_tier=0)

        with pytest.raises(sqlcipher.IntegrityError), conn:
            conn.execute("UPDATE audit_events SET event_type = 'tampered' WHERE id = ?", (evt_id,))
        with pytest.raises(sqlcipher.IntegrityError), conn:
            conn.execute("DELETE FROM audit_events WHERE id = ?", (evt_id,))

        # Verify SQLiteProposalStore works cleanly on migrated v2 columns.
        store = SQLiteProposalStore(conn, lock)
        assert store.list_pending("sess", "2026-01-01T00:00:00Z") == []
    finally:
        conn.close()


def test_audit_redaction_strips_secrets() -> None:
    sample: dict[str, Any] = {
        "session_token": "super-secret-value",
        "db_key_hex": "a" * 64,
        "header": "Bearer abcdefghijklmnop123456",
        "content": "private user text",
        "note": "safe value",
        "embedded_hex": f"leaked={'b' * 64}",
    }
    cleaned = redact_value(sample)
    assert cleaned["session_token"] == "[REDACTED]"
    assert cleaned["db_key_hex"] == "[REDACTED]"
    assert cleaned["content"] == "[REDACTED]"
    assert "abcdefghijklmnop" not in cleaned["header"]
    assert "b" * 32 not in cleaned["embedded_hex"]
    assert cleaned["note"] == "safe value"


def test_parameter_substitution_and_failed_execution_logged(tmp_path: Path) -> None:
    class BoomArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")
        label: str

    def boom_handler(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
        _ = (args, ctx)
        raise RuntimeError("simulated handler crash")

    reg = ToolRegistry()
    reg.register(
        ToolSpec(
            tool_id="aura.test_boom",
            description="Test failing Tier 2 tool",
            risk_tier=2,
            input_model=BoomArgs,
            reversibility="None",
            potential_consequences="Simulated failure only.",
            expected_effect="Raises RuntimeError.",
            handler=boom_handler,
        )
    )
    audit = InMemoryAuditLogger()
    store = InMemoryProposalStore()
    ctx = ToolExecutionContext(
        data_dir=str(tmp_path),
        sandbox_dir=str(tmp_path / "sandbox"),
        provider_name="mock",
        persistence_mode="ephemeral-memory",
        encryption_active=False,
    )
    mgr = ApprovalManager(
        registry=reg,
        policy=PolicyEngine(),
        store=store,
        audit=audit,
        context=ctx,
        session_id="sess",
    )
    prev = mgr.propose(tool_name="aura.test_boom", arguments={"label": "a"}, surface="main").approval_preview
    assert prev is not None
    res = mgr.decide(
        approval_id=prev.approval_id,
        decision="approve",
        action_hash=prev.action_hash,
        surface="main",
    )
    assert res.status == "failed"
    assert any(e.event_type == "tool_execution_failed" for e in audit.list_recent())
