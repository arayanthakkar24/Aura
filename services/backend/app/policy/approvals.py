"""Risk-based approval policy helpers (model output never executes shell commands)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.api.schemas import RiskTier, WindowSurface


def canonical_action_hash(tool_name: str, args: dict[str, Any], risk_tier: RiskTier, nonce: str) -> str:
    """Compute SHA-256 hash binding an approval ticket to exact canonicalized parameters."""
    payload = json.dumps(
        {"tool_name": tool_name, "args": args, "risk_tier": risk_tier, "nonce": nonce},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def surface_allowed_for_tier(surface: WindowSurface, risk_tier: RiskTier) -> bool:
    """Tier 2 and Tier 3 actions MUST be approved in the main window only."""
    if risk_tier >= 2:
        return surface == "main"
    return surface in ("main", "hud")
