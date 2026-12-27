"""Repository abstraction separating chat logic from encrypted SQLCipher persistence.

Live startup (`app/server.py`) uses ``SQLiteConversationRepository`` backed by
SQLCipher 4 AES-256 with the 256-bit key provided exclusively over stdin pipe
from Windows Credential Manager. ``InMemoryConversationRepository`` remains
available for lightweight unit tests that do not require disk persistence.
"""

from __future__ import annotations

import json
import threading
import uuid
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from app.api.schemas import ConversationSummary, MessageRecord, MessageRole
from app.db.schema import apply_migrations, connect_encrypted_sqlite, get_cipher_version

PersistenceMode = Literal["ephemeral-memory", "sqlite"]
EncryptionStatus = Literal["pending-D1", "sqlcipher", "os-protected"]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _derive_title(text: str) -> str:
    clean = " ".join(text.strip().split())
    if not clean:
        return "New conversation"
    return clean if len(clean) <= 60 else clean[:57].rstrip() + "..."


class ConversationRepository(ABC):
    persistence_mode: PersistenceMode
    encryption_decision: EncryptionStatus

    @abstractmethod
    def create_conversation(
        self, title: str = "", conversation_id: str | None = None
    ) -> ConversationSummary: ...

    @abstractmethod
    def get_conversation(self, conversation_id: str) -> ConversationSummary | None: ...

    @abstractmethod
    def list_conversations(self, limit: int = 50) -> list[ConversationSummary]: ...

    @abstractmethod
    def search_conversations(self, query: str, limit: int = 20) -> list[ConversationSummary]: ...

    @abstractmethod
    def add_message(
        self, conversation_id: str, role: MessageRole, content: str, provider: str
    ) -> MessageRecord: ...

    @abstractmethod
    def get_messages(self, conversation_id: str, limit: int = 200) -> list[MessageRecord]: ...

    @abstractmethod
    def get_setting(self, key: str) -> dict[str, object] | None: ...

    @abstractmethod
    def set_setting(self, key: str, value: dict[str, object]) -> None: ...


class InMemoryConversationRepository(ConversationRepository):
    """Ephemeral session-only storage for tests and non-persistent runs."""

    persistence_mode: PersistenceMode = "ephemeral-memory"
    encryption_decision: EncryptionStatus = "pending-D1"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._conversations: dict[str, dict[str, str]] = {}
        self._messages: dict[str, list[MessageRecord]] = {}
        self._settings: dict[str, dict[str, object]] = {}

    def create_conversation(
        self, title: str = "", conversation_id: str | None = None
    ) -> ConversationSummary:
        cid = conversation_id or str(uuid.uuid4())
        now = _utc_now()
        clean_title = title.strip()[:200] or "New conversation"
        with self._lock:
            existing = self._conversations.get(cid)
            if existing is None:
                self._conversations[cid] = {
                    "id": cid,
                    "title": clean_title,
                    "created_at": now,
                    "updated_at": now,
                }
                self._messages[cid] = []
                existing = self._conversations[cid]
            return ConversationSummary(
                id=existing["id"],
                title=existing["title"],
                created_at=existing["created_at"],
                updated_at=existing["updated_at"],
                message_count=len(self._messages[cid]),
            )

    def get_conversation(self, conversation_id: str) -> ConversationSummary | None:
        with self._lock:
            meta = self._conversations.get(conversation_id)
            if meta is None:
                return None
            return ConversationSummary(
                id=meta["id"],
                title=meta["title"],
                created_at=meta["created_at"],
                updated_at=meta["updated_at"],
                message_count=len(self._messages.get(conversation_id, [])),
            )

    def list_conversations(self, limit: int = 50) -> list[ConversationSummary]:
        capped = max(1, min(limit, 200))
        with self._lock:
            ordered = sorted(
                self._conversations.values(), key=lambda c: c["updated_at"], reverse=True
            )[:capped]
            return [
                ConversationSummary(
                    id=c["id"],
                    title=c["title"],
                    created_at=c["created_at"],
                    updated_at=c["updated_at"],
                    message_count=len(self._messages.get(c["id"], [])),
                )
                for c in ordered
            ]

    def search_conversations(self, query: str, limit: int = 20) -> list[ConversationSummary]:
        needle = query.strip().lower()
        if not needle:
            return self.list_conversations(limit=limit)
        capped = max(1, min(limit, 100))
        with self._lock:
            matches: list[ConversationSummary] = []
            for c in sorted(
                self._conversations.values(), key=lambda item: item["updated_at"], reverse=True
            ):
                msgs = self._messages.get(c["id"], [])
                if needle in c["title"].lower() or any(needle in m.content.lower() for m in msgs):
                    matches.append(
                        ConversationSummary(
                            id=c["id"],
                            title=c["title"],
                            created_at=c["created_at"],
                            updated_at=c["updated_at"],
                            message_count=len(msgs),
                        )
                    )
                if len(matches) >= capped:
                    break
            return matches

    def add_message(
        self, conversation_id: str, role: MessageRole, content: str, provider: str
    ) -> MessageRecord:
        now = _utc_now()
        with self._lock:
            meta = self._conversations.get(conversation_id)
            if meta is None:
                meta = {
                    "id": conversation_id,
                    "title": _derive_title(content) if role == "user" else "New conversation",
                    "created_at": now,
                    "updated_at": now,
                }
                self._conversations[conversation_id] = meta
                self._messages[conversation_id] = []
            elif meta["title"] == "New conversation" and role == "user":
                meta["title"] = _derive_title(content)
            meta["updated_at"] = now
            record = MessageRecord(
                id=str(uuid.uuid4()),
                conversation_id=conversation_id,
                role=role,
                content=content,
                provider=provider,
                created_at=now,
            )
            self._messages[conversation_id].append(record)
            return record

    def get_messages(self, conversation_id: str, limit: int = 200) -> list[MessageRecord]:
        capped = max(1, min(limit, 500))
        with self._lock:
            return list(self._messages.get(conversation_id, [])[-capped:])

    def get_setting(self, key: str) -> dict[str, object] | None:
        with self._lock:
            val = self._settings.get(key)
            return dict(val) if val is not None else None

    def set_setting(self, key: str, value: dict[str, object]) -> None:
        with self._lock:
            self._settings[key] = dict(value)


class SQLiteConversationRepository(ConversationRepository):
    """SQLCipher 4 AES-256 encrypted repository with WAL mode, FTS5, and parameterized SQL."""

    persistence_mode: PersistenceMode = "sqlite"
    encryption_decision: EncryptionStatus = "sqlcipher"

    def __init__(self, db_path: Path, *, db_key_hex: str) -> None:
        self._lock = threading.Lock()
        self._conn = connect_encrypted_sqlite(db_path, db_key_hex)
        self.cipher_version = get_cipher_version(self._conn)
        apply_migrations(self._conn, applied_at=_utc_now())

    @property
    def conn(self):
        """Return underlying encrypted SQLCipher connection for sibling repositories/stores."""
        return self._conn

    @property
    def lock(self) -> threading.Lock:
        """Return shared connection mutex so multi-store writes stay serialized."""
        return self._lock

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def create_conversation(
        self, title: str = "", conversation_id: str | None = None
    ) -> ConversationSummary:
        cid = conversation_id or str(uuid.uuid4())
        now = _utc_now()
        clean_title = title.strip()[:200] or "New conversation"
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO conversations(id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (cid, clean_title, now, now),
            )
            row = self._conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at, COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                WHERE c.id = ?
                GROUP BY c.id
                """,
                (cid,),
            ).fetchone()
        return ConversationSummary(**dict(row))

    def get_conversation(self, conversation_id: str) -> ConversationSummary | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at, COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                WHERE c.id = ?
                GROUP BY c.id
                """,
                (conversation_id,),
            ).fetchone()
        return ConversationSummary(**dict(row)) if row else None

    def list_conversations(self, limit: int = 50) -> list[ConversationSummary]:
        capped = max(1, min(limit, 200))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at, COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (capped,),
            ).fetchall()
        return [ConversationSummary(**dict(r)) for r in rows]

    def search_conversations(self, query: str, limit: int = 20) -> list[ConversationSummary]:
        needle = query.strip()
        if not needle:
            return self.list_conversations(limit=limit)
        capped = max(1, min(limit, 100))
        escaped = '"' + needle.replace('"', '""') + '"'
        like_pat = f"%{needle}%"
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at,
                       (SELECT COUNT(*) FROM messages mm WHERE mm.conversation_id = c.id) AS message_count
                FROM conversations c
                WHERE c.title LIKE ?
                   OR c.id IN (SELECT conversation_id FROM messages_fts WHERE messages_fts MATCH ?)
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (like_pat, escaped, capped),
            ).fetchall()
        return [ConversationSummary(**dict(r)) for r in rows]

    def add_message(
        self, conversation_id: str, role: MessageRole, content: str, provider: str
    ) -> MessageRecord:
        now = _utc_now()
        msg_id = str(uuid.uuid4())
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT title FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if existing is None:
                title = _derive_title(content) if role == "user" else "New conversation"
                self._conn.execute(
                    "INSERT INTO conversations(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (conversation_id, title, now, now),
                )
            elif existing["title"] == "New conversation" and role == "user":
                self._conn.execute(
                    "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (_derive_title(content), now, conversation_id),
                )
            else:
                self._conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conversation_id),
                )
            self._conn.execute(
                """
                INSERT INTO messages(id, conversation_id, role, content, provider, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (msg_id, conversation_id, role, content, provider, now),
            )
        return MessageRecord(
            id=msg_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            provider=provider,
            created_at=now,
        )

    def get_messages(self, conversation_id: str, limit: int = 200) -> list[MessageRecord]:
        capped = max(1, min(limit, 500))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, conversation_id, role, content, provider, created_at
                FROM (
                    SELECT id, conversation_id, role, content, provider, created_at
                    FROM messages
                    WHERE conversation_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                )
                ORDER BY created_at ASC
                """,
                (conversation_id, capped),
            ).fetchall()
        return [MessageRecord(**dict(r)) for r in rows]

    def get_setting(self, key: str) -> dict[str, object] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value_json FROM settings WHERE key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        try:
            parsed = json.loads(str(row["value_json"]))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None

    def set_setting(self, key: str, value: dict[str, object]) -> None:
        encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
        now = _utc_now()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO settings(key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, encoded, now),
            )
