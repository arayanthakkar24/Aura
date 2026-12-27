"""SQLCipher-only encrypted local database foundation (WAL, foreign keys, migrations, FTS5).

Decision D-1 Option 1: Uses ``sqlcipher3.dbapi2`` (SQLCipher 4.x AES-256) exclusively.
NEVER silently falls back to unencrypted standard-library ``sqlite3``.
"""

from __future__ import annotations

import contextlib
import re
from pathlib import Path
from typing import Any

import sqlcipher3.dbapi2 as sqlcipher

SCHEMA_VERSION = 2
_RAW_HEX_KEY_RE = re.compile(r"^[0-9a-f]{64}$")

MIGRATION_V1_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    provider TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
    ON messages(conversation_id, created_at);

CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    source TEXT NOT NULL,
    sensitivity_tag TEXT NOT NULL DEFAULT 'normal',
    user_editable INTEGER NOT NULL DEFAULT 1 CHECK(user_editable IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tool_proposals (
    id TEXT PRIMARY KEY,
    conversation_id TEXT,
    tool_name TEXT NOT NULL,
    canonical_args_json TEXT NOT NULL,
    risk_tier INTEGER NOT NULL CHECK(risk_tier IN (0, 1, 2, 3)),
    action_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'denied', 'expired', 'executed')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS approval_tickets (
    ticket_id TEXT PRIMARY KEY,
    proposal_id TEXT NOT NULL,
    action_hash TEXT NOT NULL,
    surface TEXT NOT NULL CHECK(surface IN ('main', 'hud')),
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    consumed_at TEXT,
    FOREIGN KEY(proposal_id) REFERENCES tool_proposals(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    event_type TEXT NOT NULL,
    tool_name TEXT,
    risk_tier INTEGER,
    action_hash TEXT,
    decision TEXT,
    outcome TEXT
);

CREATE TABLE IF NOT EXISTS paired_devices (
    device_id TEXT PRIMARY KEY,
    public_key TEXT NOT NULL,
    scopes TEXT NOT NULL,
    paired_at TEXT NOT NULL,
    last_seen TEXT,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    message_id UNINDEXED,
    conversation_id UNINDEXED,
    content,
    tokenize='unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    memory_id UNINDEXED,
    content,
    tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS trg_messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(message_id, conversation_id, content)
    VALUES (new.id, new.conversation_id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS trg_messages_ad AFTER DELETE ON messages BEGIN
    DELETE FROM messages_fts WHERE message_id = old.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(memory_id, content)
    VALUES (new.id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS trg_memories_au AFTER UPDATE ON memories BEGIN
    DELETE FROM memories_fts WHERE memory_id = old.id;
    INSERT INTO memories_fts(memory_id, content)
    VALUES (new.id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS trg_memories_ad AFTER DELETE ON memories BEGIN
    DELETE FROM memories_fts WHERE memory_id = old.id;
END;
"""

MIGRATION_V2_SQL = """
ALTER TABLE tool_proposals ADD COLUMN session_id TEXT NOT NULL DEFAULT '';
ALTER TABLE tool_proposals ADD COLUMN summary TEXT NOT NULL DEFAULT '';
ALTER TABLE tool_proposals ADD COLUMN target TEXT NOT NULL DEFAULT '';
ALTER TABLE tool_proposals ADD COLUMN reversibility TEXT NOT NULL DEFAULT '';
ALTER TABLE tool_proposals ADD COLUMN consequences TEXT NOT NULL DEFAULT '';
ALTER TABLE approval_tickets ADD COLUMN session_id TEXT NOT NULL DEFAULT '';

CREATE TRIGGER IF NOT EXISTS trg_audit_no_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events is append-only');
END;
"""


def validate_db_key_hex(db_key_hex: str | None) -> str:
    """Validate raw 256-bit SQLCipher key is exactly 64 lowercase hexadecimal characters."""
    if not isinstance(db_key_hex, str) or not _RAW_HEX_KEY_RE.fullmatch(db_key_hex):
        raise ValueError("Database encryption key must be exactly 64 lowercase hex characters.")
    return db_key_hex


def get_cipher_version(conn: Any) -> str:
    """Return active SQLCipher version string; fail closed if empty."""
    row = conn.execute("PRAGMA cipher_version;").fetchone()
    version = str(row[0]).strip() if row and row[0] else ""
    if not version:
        raise RuntimeError("SQLCipher encryption is not active on this connection.")
    return version


def connect_encrypted_sqlite(db_path: Path, db_key_hex: str) -> sqlcipher.Connection:
    """Open an encrypted SQLCipher 4 database and verify key before enabling WAL/FKs.

    The database is created encrypted from byte zero. Never logs or echoes the key.
    """
    validated_key = validate_db_key_hex(db_key_hex)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlcipher.connect(str(db_path), timeout=10.0, check_same_thread=False)
    try:
        conn.row_factory = sqlcipher.Row
        # MUST be the very first statement before any WAL, PRAGMA, or schema operation.
        conn.execute(f"PRAGMA key = \"x'{validated_key}'\";")
        # Confirm SQLCipher library is active (not plaintext SQLite).
        get_cipher_version(conn)
        # Force header/page decryption check immediately — fails closed on wrong key.
        conn.execute("SELECT count(*) FROM sqlite_master;").fetchone()
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        return conn
    except Exception as exc:
        with contextlib.suppress(sqlcipher.Error, OSError):
            conn.close()
        if isinstance(exc, (ValueError, RuntimeError)):
            raise
        raise RuntimeError("Failed to open or decrypt the SQLCipher database.") from None


def apply_migrations(conn: Any, *, applied_at: str) -> int:
    """Apply pending schema migrations inside a transaction. Returns current version."""
    current = 0
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if row is not None:
        vrow = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
        current = int(vrow[0]) if vrow else 0

    if current < 1:
        with conn:
            conn.executescript(MIGRATION_V1_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (1, applied_at),
            )
        current = 1

    if current < 2:
        with conn:
            conn.executescript(MIGRATION_V2_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (2, applied_at),
            )
        current = 2
    return current
