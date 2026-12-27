"""Typed Pydantic API contracts mirroring shared/contracts.json and shared/api_types.ts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RiskTier = Literal[0, 1, 2, 3]
WindowSurface = Literal["main", "hud"]
MessageRole = Literal["user", "assistant", "system"]


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ok"] = "ok"


ProviderState = Literal[
    "ollama_connected",
    "model_loaded",
    "generating",
    "offline",
    "model_unavailable",
    "mock_active",
]


class SystemStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ok"] = "ok"
    provider: str
    provider_state: ProviderState = "mock_active"
    model_name: str | None = None
    model_loaded: bool = False
    fallback_active: bool = False
    provider_detail: str = ""
    local_mode: bool
    persistence_mode: Literal["ephemeral-memory", "sqlite"]
    encryption_decision: Literal["pending-D1", "sqlcipher", "os-protected"]
    cloud_enabled: Literal[False] = False
    telemetry_enabled: Literal[False] = False
    allow_shell_exec: Literal[False] = False


class ConversationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(max_length=200)
    created_at: str
    updated_at: str
    message_count: int = Field(ge=0)


class CreateConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=200)


class MessageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    conversation_id: str
    role: MessageRole
    content: str
    provider: str
    created_at: str


class ConversationListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversations: list[ConversationSummary]


class ConversationHistoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation: ConversationSummary
    messages: list[MessageRecord]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=32768)
    surface: WindowSurface = "main"
    request_id: str | None = Field(default=None, max_length=128)


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str
    message_id: str
    reply: str
    provider: str
    pending_approval_ids: list[str] = Field(default_factory=list)
    tool_proposals: list[ToolProposalResponse] = Field(default_factory=list)


class ChatCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=128)


class ChatCancelResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str
    cancelled: bool


class SettingsSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    data_dir_planned: str
    persistence_mode: str
    encryption_decision: str
    cloud_enabled: bool
    telemetry_enabled: bool
    allow_shell_exec: bool
    loopback_only: bool
    auth_required: bool


class ToolDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_id: str
    description: str
    risk_tier: RiskTier
    allowed_params: list[str]
    input_schema: dict[str, Any]
    reversibility: str
    available: bool
    blocked_by_policy: bool = False


class ToolListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tools: list[ToolDescriptor]


class ToolProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: str = Field(min_length=1, max_length=80)
    arguments: dict[str, Any] = Field(default_factory=dict)
    conversation_id: str | None = Field(default=None, max_length=128)
    surface: WindowSurface = "main"


class ApprovalPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str = Field(min_length=1)
    tool_name: str = Field(min_length=1)
    summary: str
    target: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)
    expected_effect: str = ""
    reversibility: str = ""
    potential_consequences: str = ""
    risk_tier: RiskTier
    action_hash: str = Field(min_length=64, max_length=64)
    expires_at: str
    requires_main_window: bool


class ToolProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["executed", "pending_approval", "blocked"]
    tool_name: str
    risk_tier: RiskTier
    action_hash: str
    result: dict[str, Any] | None = None
    approval_preview: ApprovalPreview | None = None
    reason: str | None = None


class PendingApprovalsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approvals: list[ApprovalPreview]


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str = Field(min_length=1, max_length=128)
    decision: Literal["approve", "deny"]
    action_hash: str = Field(min_length=64, max_length=64)
    surface: WindowSurface


class ApprovalDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str
    status: Literal["executed", "rejected", "expired", "failed"]
    tool_name: str
    risk_tier: RiskTier
    ticket_id: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


class AuditEventRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    ts: str
    event_type: str
    tool_name: str | None = None
    risk_tier: int | None = None
    action_hash: str | None = None
    ticket_id: str | None = None
    decision: str | None = None
    result_status: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class AuditListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[AuditEventRecord]


class HardwareStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_ram_gb: float = Field(ge=0)
    available_ram_gb: float = Field(ge=0)
    free_disk_a_gb: float | None = Field(default=None, ge=0)
    free_disk_c_gb: float | None = Field(default=None, ge=0)
    has_nvidia_cuda: bool = False
    recommended_model_tier: Literal["1b-3b-cpu", "4b-7b-conditional", "mock-only"]
