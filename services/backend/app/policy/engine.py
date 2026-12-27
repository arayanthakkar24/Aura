"""Deterministic backend policy engine (model output can never override policy)."""

from __future__ import annotations

from dataclasses import dataclass

from app.api.schemas import RiskTier, WindowSurface
from app.policy.approvals import surface_allowed_for_tier
from app.tools.registry import ToolSpec


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    requires_main_window: bool
    risk_tier: RiskTier
    reason: str


class PolicyEngine:
    """Authoritative backend risk classifier and gatekeeper."""

    def evaluate(self, spec: ToolSpec, surface: WindowSurface) -> PolicyDecision:
        tier = spec.risk_tier

        # Tier 3 / policy-blocked tools are NEVER allowed regardless of prompt or surface.
        if spec.blocked_by_policy or tier == 3 or spec.handler is None:
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                requires_main_window=True,
                risk_tier=tier,
                reason="Operation is blocked by Aura security policy (Tier 3 / unavailable).",
            )

        if tier in (0, 1):
            return PolicyDecision(
                allowed=True,
                requires_approval=False,
                requires_main_window=False,
                risk_tier=tier,
                reason=f"Tier {tier} read-only allowlisted tool permitted.",
            )

        # Tier 2: explicit Main-Window-only user approval with single-use ticket required.
        if not surface_allowed_for_tier(surface, tier):
            return PolicyDecision(
                allowed=False,
                requires_approval=True,
                requires_main_window=True,
                risk_tier=tier,
                reason="Tier 2 actions must be initiated and approved from the Aura Main Window.",
            )

        return PolicyDecision(
            allowed=True,
            requires_approval=True,
            requires_main_window=True,
            risk_tier=tier,
            reason="Explicit Main Window approval ticket required before execution.",
        )
