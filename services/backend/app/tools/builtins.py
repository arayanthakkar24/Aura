"""Initial strictly allowlisted safe Aura tools (zero shell, eval, delete, or web access)."""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.tools.registry import ToolExecutionContext, ToolRegistry, ToolSpec

_ALLOWED_WRITE_EXTS = frozenset({".txt", ".md", ".json"})
_SENSITIVE_NAMES = frozenset(
    {
        ".env",
        "aura.db",
        "aura.db-wal",
        "aura.db-shm",
        "credentials.toml",
        "cloud-keys.env",
        "id_rsa",
        "id_ed25519",
    }
)
_REL_PATH_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,120}$")


def _resolve_sandbox_path(sandbox_dir: str, relative_path: str) -> Path:
    """Resolve a strictly relative path inside Aura's sandbox; block traversal and symlinks."""
    raw = relative_path.strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ":" in raw or "\x00" in raw or not _REL_PATH_RE.fullmatch(raw):
        raise ValueError("Path must be a simple relative path inside the Aura sandbox.")
    parts = raw.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError("Path traversal segments are forbidden.")

    leaf = parts[-1].lower()
    if leaf in _SENSITIVE_NAMES or leaf.startswith(".env.") or leaf.endswith((".key", ".pem", ".pfx")):
        raise ValueError("Access to sensitive filenames is blocked by policy.")

    root = Path(sandbox_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    candidate = root / Path(*parts)

    # Check symlink components before resolution.
    check = root
    for part in parts:
        check = check / part
        if check.is_symlink():
            raise ValueError("Symlinks are not allowed inside the Aura sandbox.")

    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root) or resolved == root:
        raise ValueError("Resolved path escapes the Aura sandbox.")
    return resolved


# --- Tool input schemas (strict extra="forbid") ---

class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReadSandboxFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relative_path: str = Field(min_length=1, max_length=120)


class CreateSandboxFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relative_path: str = Field(min_length=1, max_length=120)
    content: str = Field(max_length=16_384)


class BlockedDestructiveArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str = Field(min_length=1, max_length=120)


# --- Tool handlers ---

def _handle_get_status(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    _ = args
    return {
        "status": "ok",
        "provider": ctx.provider_name,
        "persistence_mode": ctx.persistence_mode,
        "encryption_active": ctx.encryption_active,
        "loopback_only": True,
        "cloud_enabled": False,
        "telemetry_enabled": False,
        "allow_shell_exec": False,
    }


def _handle_get_local_time(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    _ = (args, ctx)
    now_local = datetime.now().astimezone()
    now_utc = datetime.now(UTC)
    return {
        "local_iso": now_local.isoformat(),
        "utc_iso": now_utc.isoformat(),
        "timezone": str(now_local.tzinfo),
    }


def _handle_get_app_info(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    _ = args
    return {
        "name": "Aura",
        "version": "0.2.0",
        "architecture": "Tauri 2 + React + FastAPI + SQLCipher 4",
        "sandbox_dir": ctx.sandbox_dir,
        "shell_execution": "permanently_disabled",
    }


def _handle_read_sandbox_file(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, ReadSandboxFileArgs)
    path = _resolve_sandbox_path(ctx.sandbox_dir, args.relative_path)
    if not path.exists() or not path.is_file():
        return {"exists": False, "relative_path": args.relative_path, "content": ""}
    size = path.stat().st_size
    if size > 32_768:
        raise ValueError("File exceeds maximum read size (32 KB).")
    text = path.read_text(encoding="utf-8", errors="replace")
    return {"exists": True, "relative_path": args.relative_path, "size_bytes": size, "content": text}


def _handle_create_sandbox_file(args: BaseModel, ctx: ToolExecutionContext) -> dict[str, Any]:
    assert isinstance(args, CreateSandboxFileArgs)
    path = _resolve_sandbox_path(ctx.sandbox_dir, args.relative_path)
    if path.suffix.lower() not in _ALLOWED_WRITE_EXTS:
        raise ValueError("Only .txt, .md, and .json files may be created in the Aura sandbox.")
    encoded = args.content.encode("utf-8")
    if len(encoded) > 16_384:
        raise ValueError("File content exceeds maximum size (16 KB).")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic exclusive create prevents silent overwrite and TOCTOU symlink races.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_BINARY", 0)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(str(path), flags, 0o600)
    except FileExistsError:
        raise ValueError("Refusing to overwrite an existing file in the Aura sandbox.") from None
    with os.fdopen(fd, "wb") as handle:
        handle.write(encoded)
    return {
        "created": True,
        "relative_path": args.relative_path,
        "size_bytes": len(encoded),
    }


def _sandbox_target(args: BaseModel, ctx: ToolExecutionContext) -> str:
    rel = getattr(args, "relative_path", "")
    return str(Path(ctx.sandbox_dir) / rel)


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()

    registry.register(
        ToolSpec(
            tool_id="aura.get_status",
            description="Read Aura's non-secret runtime and security status.",
            risk_tier=0,
            input_model=EmptyArgs,
            reversibility="Read-only (no state change)",
            potential_consequences="None. Exposes only non-secret status flags.",
            expected_effect="Returns local runtime status JSON.",
            handler=_handle_get_status,
        )
    )
    registry.register(
        ToolSpec(
            tool_id="aura.get_local_time",
            description="Read the PC's current local and UTC time.",
            risk_tier=0,
            input_model=EmptyArgs,
            reversibility="Read-only (no state change)",
            potential_consequences="None.",
            expected_effect="Returns current local and UTC ISO timestamps.",
            handler=_handle_get_local_time,
        )
    )
    registry.register(
        ToolSpec(
            tool_id="aura.get_app_info",
            description="Read Aura version and non-secret architecture metadata.",
            risk_tier=0,
            input_model=EmptyArgs,
            reversibility="Read-only (no state change)",
            potential_consequences="None.",
            expected_effect="Returns Aura version and security posture summary.",
            handler=_handle_get_app_info,
        )
    )
    registry.register(
        ToolSpec(
            tool_id="aura.read_sandbox_file",
            description="Read a text file strictly inside Aura's dedicated sandbox folder.",
            risk_tier=1,
            input_model=ReadSandboxFileArgs,
            reversibility="Read-only (no state change)",
            potential_consequences="Reads file contents up to 32 KB inside the sandbox only.",
            expected_effect="Returns text content of the specified sandbox file.",
            handler=_handle_read_sandbox_file,
            target_builder=_sandbox_target,
        )
    )
    registry.register(
        ToolSpec(
            tool_id="aura.create_sandbox_file",
            description="Create a new .txt, .md, or .json file inside Aura's dedicated sandbox (no overwrite).",
            risk_tier=2,
            input_model=CreateSandboxFileArgs,
            reversibility="Reversible (new file created inside sandbox; no existing file overwritten)",
            potential_consequences="Writes up to 16 KB of new data into the Aura sandbox directory.",
            expected_effect="Creates the specified new file inside the Aura sandbox.",
            handler=_handle_create_sandbox_file,
            target_builder=_sandbox_target,
        )
    )
    registry.register(
        ToolSpec(
            tool_id="aura.delete_system_data",
            description="Blocked Tier 3 placeholder — destructive operations are prohibited by policy.",
            risk_tier=3,
            input_model=BlockedDestructiveArgs,
            reversibility="Irreversible / destructive",
            potential_consequences="Potential permanent data loss. Blocked unconditionally by policy.",
            expected_effect="None (blocked).",
            handler=None,
            blocked_by_policy=True,
        )
    )

    return registry
