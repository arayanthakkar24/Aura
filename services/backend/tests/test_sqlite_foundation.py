"""SQLCipher 4 AES-256 encryption, WAL, FTS5, and fail-closed key tests (disposable temp dirs only)."""

from __future__ import annotations

import secrets
import subprocess
import sys
from pathlib import Path

import pytest

from app.db.repository import SQLiteConversationRepository
from app.db.schema import (
    SCHEMA_VERSION,
    apply_migrations,
    connect_encrypted_sqlite,
    get_cipher_version,
    validate_db_key_hex,
)

SQLITE_PLAINTEXT_HEADER = b"SQLite format 3\x00"


def _fresh_key() -> str:
    return secrets.token_hex(32)


def test_sqlcipher_version_wal_fk_tables_and_idempotent_migrations(tmp_path: Path) -> None:
    db_file = tmp_path / "disposable_aura.db"
    key = _fresh_key()
    conn = connect_encrypted_sqlite(db_file, key)
    try:
        cipher_ver = get_cipher_version(conn)
        assert cipher_ver.startswith("4.")

        journal = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert str(journal).lower() == "wal"
        assert int(fk) == 1

        v1 = apply_migrations(conn, applied_at="2026-12-28T00:00:00Z")
        v2 = apply_migrations(conn, applied_at="2026-12-28T00:01:00Z")
        assert v1 == SCHEMA_VERSION
        assert v2 == SCHEMA_VERSION

        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            ).fetchall()
        }
        expected = {
            "schema_migrations",
            "conversations",
            "messages",
            "memories",
            "tool_proposals",
            "approval_tickets",
            "audit_events",
            "paired_devices",
            "settings",
            "messages_fts",
            "memories_fts",
        }
        assert expected.issubset(tables)
    finally:
        conn.close()


def test_encrypted_round_trip_header_plaintext_and_wal_checks(tmp_path: Path) -> None:
    db_file = tmp_path / "encrypted_repo.db"
    wal_file = tmp_path / "encrypted_repo.db-wal"
    key = _fresh_key()
    secret_marker = "AURA_CONFIDENTIAL_CANARY_982341_DO_NOT_LEAK"

    repo = SQLiteConversationRepository(db_file, db_key_hex=key)
    try:
        assert repo.persistence_mode == "sqlite"
        assert repo.encryption_decision == "sqlcipher"
        conv = repo.create_conversation("Encrypted Aura Notes")
        repo.add_message(conv.id, "user", f"Hello {secret_marker}", "user")
        repo.add_message(conv.id, "assistant", f"Echo {secret_marker}", "mock")

        # Inspect DB and WAL while WAL is active (before close/checkpoint).
        raw_db = db_file.read_bytes()
        assert not raw_db.startswith(SQLITE_PLAINTEXT_HEADER)
        assert secret_marker.encode("utf-8") not in raw_db
        if wal_file.exists():
            raw_wal = wal_file.read_bytes()
            assert secret_marker.encode("utf-8") not in raw_wal
            assert not raw_wal.startswith(SQLITE_PLAINTEXT_HEADER)

        # FTS5 search and SQL injection safety
        hits = repo.search_conversations("CANARY_982341")
        assert len(hits) == 1
        assert hits[0].id == conv.id
        assert repo.search_conversations("' OR '1'='1'; DROP TABLE conversations; --") == []
        assert len(repo.list_conversations()) == 1
    finally:
        repo.close()

    # Re-check bytes after clean close/checkpoint and verify encrypted reopen round trip.
    raw_after = db_file.read_bytes()
    assert not raw_after.startswith(SQLITE_PLAINTEXT_HEADER)
    assert secret_marker.encode("utf-8") not in raw_after

    reopened = SQLiteConversationRepository(db_file, db_key_hex=key)
    try:
        msgs = reopened.get_messages(conv.id)
        assert len(msgs) == 2
        assert secret_marker in msgs[0].content
    finally:
        reopened.close()


def test_wrong_key_fails_closed_without_leaking_key(tmp_path: Path) -> None:
    db_file = tmp_path / "wrong_key.db"
    good_key = _fresh_key()
    wrong_key = _fresh_key()
    assert good_key != wrong_key

    repo = SQLiteConversationRepository(db_file, db_key_hex=good_key)
    repo.create_conversation("Private Thread")
    repo.close()

    with pytest.raises(RuntimeError) as exc_info:
        SQLiteConversationRepository(db_file, db_key_hex=wrong_key)
    assert wrong_key not in str(exc_info.value)
    assert good_key not in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        None,
        "abc",
        "A" * 64,  # uppercase rejected
        "z" * 64,  # non-hex rejected
        "0" * 63,
        "0" * 65,
        "0" * 60 + "';--",
    ],
)
def test_invalid_key_rejected(bad_key: str | None) -> None:
    with pytest.raises(ValueError):
        validate_db_key_hex(bad_key)


def test_server_fails_closed_on_missing_db_key_stdin() -> None:
    valid_token = "t" * 64
    proc = subprocess.run(
        [sys.executable, "-m", "app.server", "--host", "127.0.0.1", "--port", "47899"],
        check=False,
        input=f"{valid_token}\ninvalid-key\n",
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert proc.returncode == 4
    assert valid_token not in proc.stderr
    assert "invalid-key" not in proc.stderr
