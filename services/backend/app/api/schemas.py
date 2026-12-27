"""Typed Pydantic API contracts mirroring shared/contracts.json and shared/api_types.ts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiskTier = Literal[0, 1, 2, 3]
WindowSurface = Literal["main", "hud"]


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ok"] = "ok"


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=32768)
    surface: WindowSurface = "main"


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str
    message_id: str
    reply: str
    provider: str
    pending_approval_ids: list[str] = Field(default_factory=list)


class ApprovalPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str
    tool_name: str
    summary: str
    risk_tier: RiskTier
    action_hash: str = Field(min_length=64, max_length=64)
    expires_at: str
    requires_main_window: bool


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str
    decision: Literal["approve", "deny"]
    action_hash: str = Field(min_length=64, max_length=64)
    surface: WindowSurface


class HardwareStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_ram_gb: float
    available_ram_gb: float
    free_disk_a_gb: float | None = None
    free_disk_c_gb: float | None = None
    has_nvidia_cuda: bool = False
    recommended_model_tier: Literal["1b-3b-cpu", "4b-7b-conditional", "mock-only"]
