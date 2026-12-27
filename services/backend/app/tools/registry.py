"""Strict allowlisted tool registry (zero dynamic imports, shell, eval, or exec)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.api.schemas import RiskTier, ToolDescriptor

ToolHandler = Callable[[BaseModel, "ToolExecutionContext"], dict[str, Any]]


@dataclass(frozen=True)
class ToolExecutionContext:
    data_dir: str
    sandbox_dir: str
    provider_name: str
    persistence_mode: str
    encryption_active: bool


@dataclass(frozen=True)
class ToolSpec:
    tool_id: str
    description: str
    risk_tier: RiskTier
    input_model: type[BaseModel]
    reversibility: str
    potential_consequences: str
    expected_effect: str
    handler: ToolHandler | None
    timeout_seconds: float = 5.0
    max_output_bytes: int = 32_768
    blocked_by_policy: bool = False
    target_builder: Callable[[BaseModel, ToolExecutionContext], str] | None = None

    def to_descriptor(self) -> ToolDescriptor:
        schema = self.input_model.model_json_schema()
        allowed = list(self.input_model.model_fields.keys())
        return ToolDescriptor(
            tool_id=self.tool_id,
            description=self.description,
            risk_tier=self.risk_tier,
            allowed_params=allowed,
            input_schema=schema,
            reversibility=self.reversibility,
            available=(self.handler is not None and not self.blocked_by_policy),
            blocked_by_policy=self.blocked_by_policy,
        )


class ToolRegistry:
    """Explicit static allowlist of typed Aura tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.tool_id in self._tools:
            raise ValueError(f"Duplicate tool id: {spec.tool_id}")
        self._tools[spec.tool_id] = spec

    def get(self, tool_id: str) -> ToolSpec | None:
        return self._tools.get(tool_id)

    def list_descriptors(self) -> list[ToolDescriptor]:
        return [self._tools[k].to_descriptor() for k in sorted(self._tools)]
