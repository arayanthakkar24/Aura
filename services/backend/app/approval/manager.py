"""Proposal lifecycle, canonical hashing, atomic single-use tickets, and execution gate."""

from __future__ import annotations

import json
import secrets
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from app.api.schemas import (
    ApprovalDecisionResponse,
    ApprovalPreview,
    RiskTier,
    ToolProposalResponse,
    WindowSurface,
)
from app.audit.logger import AuditLogger, redact_value
from app.policy.approvals import canonical_action_hash, surface_allowed_for_tier
from app.policy.engine import PolicyEngine
from app.tools.builtins import _resolve_sandbox_path
from app.tools.registry import ToolExecutionContext, ToolRegistry, ToolSpec


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


@dataclass
class StoredProposal:
    id: str
    conversation_id: str | None
    session_id: str
    tool_name: str
    canonical_args_json: str
    risk_tier: RiskTier
    action_hash: str
    status: str
    summary: str
    target: str
    reversibility: str
    consequences: str
    created_at: str
    expires_at: str


class ProposalStore(ABC):
    @abstractmethod
    def save(self, proposal: StoredProposal) -> None: ...

    @abstractmethod
    def get(self, approval_id: str) -> StoredProposal | None: ...

    @abstractmethod
    def list_pending(self, session_id: str, now_iso: str) -> list[StoredProposal]: ...

    @abstractmethod
    def mark_status_if_pending(self, approval_id: str, new_status: str) -> bool: ...

    @abstractmethod
    def issue_and_consume_ticket(
        self,
        *,
        proposal_id: str,
        action_hash: str,
        session_id: str,
        surface: WindowSurface,
        now_iso: str,
        expires_at_iso: str,
    ) -> str | None:
        """Atomically approve proposal and consume a single-use ticket (returns ticket_id or None)."""


class SQLiteProposalStore(ProposalStore):
    """Encrypted SQLCipher-backed proposal & single-use ticket store."""

    def __init__(self, conn: Any, lock: threading.Lock) -> None:
        self._conn = conn
        self._lock = lock

    def save(self, proposal: StoredProposal) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO tool_proposals(
                    id, conversation_id, session_id, tool_name, canonical_args_json,
                    risk_tier, action_hash, status, summary, target, reversibility,
                    consequences, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal.id,
                    proposal.conversation_id,
                    proposal.session_id,
                    proposal.tool_name,
                    proposal.canonical_args_json,
                    proposal.risk_tier,
                    proposal.action_hash,
                    proposal.status,
                    proposal.summary,
                    proposal.target,
                    proposal.reversibility,
                    proposal.consequences,
                    proposal.created_at,
                    proposal.expires_at,
                ),
            )

    def _row_to_proposal(self, row: Any) -> StoredProposal:
        return StoredProposal(
            id=str(row["id"]),
            conversation_id=row["conversation_id"],
            session_id=str(row["session_id"]),
            tool_name=str(row["tool_name"]),
            canonical_args_json=str(row["canonical_args_json"]),
            risk_tier=int(row["risk_tier"]),  # type: ignore[arg-type]
            action_hash=str(row["action_hash"]),
            status=str(row["status"]),
            summary=str(row["summary"]),
            target=str(row["target"]),
            reversibility=str(row["reversibility"]),
            consequences=str(row["consequences"]),
            created_at=str(row["created_at"]),
            expires_at=str(row["expires_at"]),
        )

    def get(self, approval_id: str) -> StoredProposal | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tool_proposals WHERE id = ?", (approval_id,)
            ).fetchone()
        return self._row_to_proposal(row) if row else None

    def list_pending(self, session_id: str, now_iso: str) -> list[StoredProposal]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM tool_proposals
                WHERE status = 'pending' AND session_id = ? AND expires_at > ?
                ORDER BY created_at DESC
                """,
                (session_id, now_iso),
            ).fetchall()
        return [self._row_to_proposal(r) for r in rows]

    def mark_status_if_pending(self, approval_id: str, new_status: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE tool_proposals SET status = ? WHERE id = ? AND status = 'pending'",
                (new_status, approval_id),
            )
            return cur.rowcount == 1

    def issue_and_consume_ticket(
        self,
        *,
        proposal_id: str,
        action_hash: str,
        session_id: str,
        surface: WindowSurface,
        now_iso: str,
        expires_at_iso: str,
    ) -> str | None:
        ticket_id = str(uuid.uuid4())
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                UPDATE tool_proposals
                SET status = 'approved'
                WHERE id = ?
                  AND status = 'pending'
                  AND action_hash = ?
                  AND session_id = ?
                  AND expires_at > ?
                """,
                (proposal_id, action_hash, session_id, now_iso),
            )
            if cur.rowcount != 1:
                return None
            # Record single-use ticket already atomically consumed inside the same transaction.
            self._conn.execute(
                """
                INSERT INTO approval_tickets(
                    ticket_id, proposal_id, action_hash, surface, session_id,
                    issued_at, expires_at, consumed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    proposal_id,
                    action_hash,
                    surface,
                    session_id,
                    now_iso,
                    expires_at_iso,
                    now_iso,
                ),
            )
            self._conn.execute(
                "UPDATE tool_proposals SET status = 'executed' WHERE id = ? AND status = 'approved'",
                (proposal_id,),
            )
            return ticket_id


class InMemoryProposalStore(ProposalStore):
    """Thread-safe volatile proposal store for unit tests without disk DB."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proposals: dict[str, StoredProposal] = {}
        self._tickets: set[str] = set()

    def save(self, proposal: StoredProposal) -> None:
        with self._lock:
            self._proposals[proposal.id] = proposal

    def get(self, approval_id: str) -> StoredProposal | None:
        with self._lock:
            return self._proposals.get(approval_id)

    def list_pending(self, session_id: str, now_iso: str) -> list[StoredProposal]:
        with self._lock:
            return [
                p
                for p in self._proposals.values()
                if p.status == "pending" and p.session_id == session_id and p.expires_at > now_iso
            ]

    def mark_status_if_pending(self, approval_id: str, new_status: str) -> bool:
        with self._lock:
            p = self._proposals.get(approval_id)
            if p is None or p.status != "pending":
                return False
            p.status = new_status
            return True

    def issue_and_consume_ticket(
        self,
        *,
        proposal_id: str,
        action_hash: str,
        session_id: str,
        surface: WindowSurface,
        now_iso: str,
        expires_at_iso: str,
    ) -> str | None:
        _ = (surface, expires_at_iso)
        with self._lock:
            p = self._proposals.get(proposal_id)
            if (
                p is None
                or p.status != "pending"
                or p.action_hash != action_hash
                or p.session_id != session_id
                or p.expires_at <= now_iso
                or proposal_id in self._tickets
            ):
                return None
            p.status = "executed"
            self._tickets.add(proposal_id)
            return str(uuid.uuid4())


class ApprovalManager:
    """Validates proposals, enforces policy, issues/consumes single-use tickets, executes tools."""

    def __init__(
        self,
        *,
        registry: ToolRegistry,
        policy: PolicyEngine,
        store: ProposalStore,
        audit: AuditLogger,
        context: ToolExecutionContext,
        session_id: str,
        ticket_ttl_seconds: int = 90,
    ) -> None:
        self._registry = registry
        self._policy = policy
        self._store = store
        self._audit = audit
        self._context = context
        self._session_id = session_id
        self._ttl = max(15, min(ticket_ttl_seconds, 300))

    def _to_preview(self, p: StoredProposal) -> ApprovalPreview:
        spec = self._registry.get(p.tool_name)
        params = json.loads(p.canonical_args_json)
        safe_params = redact_value(params) if isinstance(params, dict) else {}
        return ApprovalPreview(
            approval_id=p.id,
            tool_name=p.tool_name,
            summary=p.summary,
            target=p.target,
            parameters=safe_params if isinstance(safe_params, dict) else {},
            expected_effect=spec.expected_effect if spec else "",
            reversibility=p.reversibility,
            potential_consequences=p.consequences,
            risk_tier=p.risk_tier,
            action_hash=p.action_hash,
            expires_at=p.expires_at,
            requires_main_window=p.risk_tier >= 2,
        )

    def _revalidate_tool_args(self, spec: ToolSpec, args: dict[str, Any]) -> Any:
        parsed = spec.input_model.model_validate(args)
        # Re-check sandbox path policy immediately before execution to defeat TOCTOU issues.
        if hasattr(parsed, "relative_path"):
            _resolve_sandbox_path(self._context.sandbox_dir, str(parsed.relative_path))
        return parsed

    def propose(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        surface: WindowSurface,
        conversation_id: str | None = None,
    ) -> ToolProposalResponse:
        spec = self._registry.get(tool_name)
        if spec is None:
            self._audit.record(
                "tool_blocked",
                tool_name=tool_name[:80],
                decision="blocked",
                outcome="unknown_tool",
                metadata={"surface": surface},
            )
            return ToolProposalResponse(
                status="blocked",
                tool_name=tool_name[:80],
                risk_tier=3,
                action_hash="",
                reason="Unknown or unallowlisted tool.",
            )

        try:
            validated = self._revalidate_tool_args(spec, arguments)
        except (ValidationError, ValueError) as exc:
            self._audit.record(
                "tool_blocked",
                tool_name=spec.tool_id,
                risk_tier=spec.risk_tier,
                decision="blocked",
                outcome="invalid_arguments",
                metadata={"surface": surface, "error_type": type(exc).__name__},
            )
            raise ValueError(str(exc)[:240]) from None

        canonical_args = validated.model_dump()
        canonical_json = json.dumps(
            canonical_args, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        nonce = secrets.token_hex(16)
        action_hash = canonical_action_hash(spec.tool_id, canonical_args, spec.risk_tier, nonce)

        self._audit.record(
            "tool_proposal_created",
            tool_name=spec.tool_id,
            risk_tier=spec.risk_tier,
            action_hash=action_hash,
            metadata={"surface": surface},
        )

        decision = self._policy.evaluate(spec, surface)
        self._audit.record(
            "policy_evaluated",
            tool_name=spec.tool_id,
            risk_tier=decision.risk_tier,
            action_hash=action_hash,
            decision="allow" if decision.allowed else "block",
            outcome=decision.reason,
        )

        if not decision.allowed:
            self._audit.record(
                "tool_blocked",
                tool_name=spec.tool_id,
                risk_tier=decision.risk_tier,
                action_hash=action_hash,
                decision="blocked",
                outcome=decision.reason,
            )
            return ToolProposalResponse(
                status="blocked",
                tool_name=spec.tool_id,
                risk_tier=decision.risk_tier,
                action_hash=action_hash,
                reason=decision.reason,
            )

        if not decision.requires_approval:
            assert spec.handler is not None
            self._audit.record(
                "tool_execution_started",
                tool_name=spec.tool_id,
                risk_tier=decision.risk_tier,
                action_hash=action_hash,
            )
            try:
                result = spec.handler(validated, self._context)
            except Exception as exc:
                self._audit.record(
                    "tool_execution_failed",
                    tool_name=spec.tool_id,
                    risk_tier=decision.risk_tier,
                    action_hash=action_hash,
                    outcome=type(exc).__name__,
                )
                raise
            self._audit.record(
                "tool_execution_completed",
                tool_name=spec.tool_id,
                risk_tier=decision.risk_tier,
                action_hash=action_hash,
                outcome="ok",
            )
            return ToolProposalResponse(
                status="executed",
                tool_name=spec.tool_id,
                risk_tier=decision.risk_tier,
                action_hash=action_hash,
                result=result,
            )

        # Tier 2: create pending proposal and return approval preview.
        now = _utc_now()
        expires = now + timedelta(seconds=self._ttl)
        target = (
            spec.target_builder(validated, self._context)
            if spec.target_builder is not None
            else spec.tool_id
        )
        proposal = StoredProposal(
            id=str(uuid.uuid4()),
            conversation_id=conversation_id,
            session_id=self._session_id,
            tool_name=spec.tool_id,
            canonical_args_json=canonical_json,
            risk_tier=spec.risk_tier,
            action_hash=action_hash,
            status="pending",
            summary=spec.description,
            target=target,
            reversibility=spec.reversibility,
            consequences=spec.potential_consequences,
            created_at=_iso(now),
            expires_at=_iso(expires),
        )
        self._store.save(proposal)
        self._audit.record(
            "approval_requested",
            tool_name=spec.tool_id,
            risk_tier=spec.risk_tier,
            action_hash=action_hash,
            outcome="pending",
            metadata={"approval_id": proposal.id, "target": target},
        )
        return ToolProposalResponse(
            status="pending_approval",
            tool_name=spec.tool_id,
            risk_tier=spec.risk_tier,
            action_hash=action_hash,
            approval_preview=self._to_preview(proposal),
        )

    def list_pending(self) -> list[ApprovalPreview]:
        now_iso = _iso(_utc_now())
        return [self._to_preview(p) for p in self._store.list_pending(self._session_id, now_iso)]

    def decide(
        self,
        *,
        approval_id: str,
        decision: str,
        action_hash: str,
        surface: WindowSurface,
        caller_session_id: str | None = None,
    ) -> ApprovalDecisionResponse:
        effective_session = caller_session_id or self._session_id
        proposal = self._store.get(approval_id)
        if proposal is None:
            raise KeyError("Approval proposal not found.")

        if proposal.session_id != effective_session:
            self._audit.record(
                "tool_blocked",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                decision="blocked",
                outcome="session_mismatch",
            )
            raise PermissionError("Approval belongs to a different session.")

        if not surface_allowed_for_tier(surface, proposal.risk_tier):
            self._audit.record(
                "tool_blocked",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                decision="blocked",
                outcome="surface_forbidden",
                metadata={"surface": surface},
            )
            raise PermissionError("Tier 2/3 approvals must originate from the Aura Main Window.")

        if proposal.action_hash != action_hash:
            self._audit.record(
                "tool_blocked",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                decision="blocked",
                outcome="action_hash_mismatch",
            )
            raise ValueError("Approval action hash does not match the proposed action.")

        now = _utc_now()
        if _parse_iso(proposal.expires_at) <= now:
            self._store.mark_status_if_pending(proposal.id, "expired")
            self._audit.record(
                "approval_expired",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                outcome="expired",
            )
            return ApprovalDecisionResponse(
                approval_id=proposal.id,
                status="expired",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                error="Approval ticket expired.",
            )

        if decision == "deny":
            changed = self._store.mark_status_if_pending(proposal.id, "denied")
            if not changed:
                raise ValueError("Approval proposal is no longer pending.")
            self._audit.record(
                "approval_rejected",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                decision="deny",
                outcome="rejected",
            )
            return ApprovalDecisionResponse(
                approval_id=proposal.id,
                status="rejected",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
            )

        spec = self._registry.get(proposal.tool_name)
        if spec is None or spec.handler is None or spec.blocked_by_policy:
            self._audit.record(
                "tool_blocked",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                decision="blocked",
                outcome="tool_unavailable",
            )
            raise PermissionError("Tool is blocked or unavailable.")

        # Revalidate canonical arguments & path policy BEFORE consuming ticket/executing.
        raw_args = json.loads(proposal.canonical_args_json)
        validated = self._revalidate_tool_args(spec, raw_args)

        # Atomic single-use ticket issue + consumption (prevents concurrent replay).
        ticket_id = self._store.issue_and_consume_ticket(
            proposal_id=proposal.id,
            action_hash=action_hash,
            session_id=effective_session,
            surface=surface,
            now_iso=_iso(now),
            expires_at_iso=proposal.expires_at,
        )
        if ticket_id is None:
            self._audit.record(
                "tool_blocked",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                decision="blocked",
                outcome="replay_or_race_rejected",
            )
            raise ValueError("Approval ticket already used, expired, or invalid.")

        self._audit.record(
            "approval_granted",
            tool_name=proposal.tool_name,
            risk_tier=proposal.risk_tier,
            action_hash=proposal.action_hash,
            decision="approve",
            outcome="granted",
            ticket_id=ticket_id,
            metadata={"surface": surface},
        )
        self._audit.record(
            "tool_execution_started",
            tool_name=proposal.tool_name,
            risk_tier=proposal.risk_tier,
            action_hash=proposal.action_hash,
            ticket_id=ticket_id,
        )
        try:
            result = spec.handler(validated, self._context)
        except Exception as exc:  # noqa: BLE001 — fail closed and audit any unexpected tool error
            self._audit.record(
                "tool_execution_failed",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                action_hash=proposal.action_hash,
                ticket_id=ticket_id,
                outcome=type(exc).__name__,
            )
            return ApprovalDecisionResponse(
                approval_id=proposal.id,
                status="failed",
                tool_name=proposal.tool_name,
                risk_tier=proposal.risk_tier,
                ticket_id=ticket_id,
                error=str(exc)[:200],
            )

        self._audit.record(
            "tool_execution_completed",
            tool_name=proposal.tool_name,
            risk_tier=proposal.risk_tier,
            action_hash=proposal.action_hash,
            ticket_id=ticket_id,
            outcome="ok",
        )
        return ApprovalDecisionResponse(
            approval_id=proposal.id,
            status="executed",
            tool_name=proposal.tool_name,
            risk_tier=proposal.risk_tier,
            ticket_id=ticket_id,
            result=result,
        )
