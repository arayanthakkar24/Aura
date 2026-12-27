"""Append-only redacted security audit logger (encrypted SQLCipher backend).

Honest security boundary: SQLite BEFORE UPDATE / BEFORE DELETE triggers prevent
ordinary application code from altering or deleting historical audit events.
They are NOT cryptographically tamper-proof against an attacker who possesses
the SQLCipher database encryption key itself.
"""

from __future__ import annotations

import json
import re
import threading
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

from app.api.schemas import AuditEventRecord

_SENSITIVE_KEY_PARTS = (
    "token",
    "secret",
    "password",
    "passwd",
    "key",
    "auth",
    "cookie",
    "credential",
    "bearer",
    "private",
    "content",
)
_HEX_SECRET_RE = re.compile(r"\b[0-9a-fA-F]{32,}\b")
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}")
_REDACTED = "[REDACTED]"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def redact_value(value: Any, *, key_name: str = "") -> Any:
    """Recursively redact sensitive fields and secret-like token strings."""
    lower_key = key_name.lower()
    if lower_key and any(part in lower_key for part in _SENSITIVE_KEY_PARTS):
        return _REDACTED
    if isinstance(value, dict):
        return {str(k): redact_value(v, key_name=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(item) for item in value[:20]]
    if isinstance(value, str):
        cleaned = _BEARER_RE.sub(r"\1" + _REDACTED, value)
        cleaned = _HEX_SECRET_RE.sub(_REDACTED, cleaned)
        return cleaned[:240]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:120]


class AuditLogger(ABC):
    @abstractmethod
    def record(
        self,
        event_type: str,
        *,
        tool_name: str | None = None,
        risk_tier: int | None = None,
        action_hash: str | None = None,
        decision: str | None = None,
        outcome: str | None = None,
        ticket_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> int: ...

    @abstractmethod
    def list_recent(self, limit: int = 50) -> list[AuditEventRecord]: ...


def _pack_outcome(outcome: str | None, ticket_id: str | None, metadata: dict[str, Any] | None) -> str:
    payload: dict[str, Any] = {"status": outcome or ""}
    if ticket_id:
        payload["ticket_id"] = ticket_id
    if metadata:
        payload["meta"] = redact_value(metadata)
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)[:1000]


class SQLiteAuditLogger(AuditLogger):
    """Append-only audit logger persisting into the encrypted SQLCipher ``audit_events`` table."""

    def __init__(self, conn: Any, lock: threading.Lock) -> None:
        self._conn = conn
        self._lock = lock

    def record(
        self,
        event_type: str,
        *,
        tool_name: str | None = None,
        risk_tier: int | None = None,
        action_hash: str | None = None,
        decision: str | None = None,
        outcome: str | None = None,
        ticket_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        ts = _utc_now()
        packed = _pack_outcome(outcome, ticket_id, metadata)
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO audit_events(ts, event_type, tool_name, risk_tier, action_hash, decision, outcome)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, event_type, tool_name, risk_tier, action_hash, decision, packed),
            )
            return int(cur.lastrowid)

    def list_recent(self, limit: int = 50) -> list[AuditEventRecord]:
        capped = max(1, min(limit, 100))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, ts, event_type, tool_name, risk_tier, action_hash, decision, outcome
                FROM audit_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (capped,),
            ).fetchall()
        events: list[AuditEventRecord] = []
        for r in rows:
            ticket_id: str | None = None
            result_status = ""
            meta: dict[str, Any] = {}
            raw_outcome = r["outcome"] or ""
            try:
                parsed = json.loads(raw_outcome)
                if isinstance(parsed, dict):
                    result_status = str(parsed.get("status", ""))
                    t = parsed.get("ticket_id")
                    ticket_id = str(t) if t else None
                    m = parsed.get("meta")
                    if isinstance(m, dict):
                        meta = m
                else:
                    result_status = raw_outcome[:120]
            except json.JSONDecodeError:
                result_status = raw_outcome[:120]
            events.append(
                AuditEventRecord(
                    id=int(r["id"]),
                    ts=str(r["ts"]),
                    event_type=str(r["event_type"]),
                    tool_name=r["tool_name"],
                    risk_tier=r["risk_tier"],
                    action_hash=r["action_hash"],
                    ticket_id=ticket_id,
                    decision=r["decision"],
                    result_status=result_status,
                    metadata=meta,
                )
            )
        return events


class InMemoryAuditLogger(AuditLogger):
    """Volatile append-only audit logger for unit tests without disk DB."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: list[AuditEventRecord] = []

    def record(
        self,
        event_type: str,
        *,
        tool_name: str | None = None,
        risk_tier: int | None = None,
        action_hash: str | None = None,
        decision: str | None = None,
        outcome: str | None = None,
        ticket_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        with self._lock:
            event_id = len(self._events) + 1
            safe_meta = redact_value(metadata) if metadata else {}
            self._events.append(
                AuditEventRecord(
                    id=event_id,
                    ts=_utc_now(),
                    event_type=event_type,
                    tool_name=tool_name,
                    risk_tier=risk_tier,
                    action_hash=action_hash,
                    ticket_id=ticket_id,
                    decision=decision,
                    result_status=outcome or "",
                    metadata=safe_meta if isinstance(safe_meta, dict) else {},
                )
            )
            return event_id

    def list_recent(self, limit: int = 50) -> list[AuditEventRecord]:
        capped = max(1, min(limit, 100))
        with self._lock:
            return list(reversed(self._events[-capped:]))
