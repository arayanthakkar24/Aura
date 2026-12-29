"""REST endpoints for managing multiple encrypted API keys in Settings."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ultron.core import api_keys

router = APIRouter(prefix="/v1/keys", tags=["api-keys"])


class AddKeyRequest(BaseModel):
    provider: str
    api_key: str = Field(min_length=1)
    label: str = ""
    base_url: str = ""
    model: str = ""
    enabled: bool = True


class UpdateKeyRequest(BaseModel):
    enabled: Optional[bool] = None
    label: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None


class ReorderRequest(BaseModel):
    ids: list[str]


@router.get("")
def get_keys() -> dict:
    return {
        "keys": api_keys.list_keys(),
        "providers": api_keys.PROVIDER_DEFAULTS,
        "storage": api_keys.storage_info(),
    }


@router.post("")
def create_key(body: AddKeyRequest) -> dict:
    try:
        entry = api_keys.add_key(
            provider=body.provider,
            api_key=body.api_key,
            label=body.label,
            base_url=body.base_url,
            model=body.model,
            enabled=body.enabled,
        )
        return {"key": entry}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{key_id}")
def remove_key(key_id: str) -> dict:
    if not api_keys.delete_key(key_id):
        raise HTTPException(status_code=404, detail="Key not found")
    return {"deleted": True}


@router.patch("/{key_id}")
def patch_key(key_id: str, body: UpdateKeyRequest) -> dict:
    try:
        entry = api_keys.update_key(
            key_id,
            enabled=body.enabled,
            label=body.label,
            model=body.model,
            base_url=body.base_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if entry is None:
        raise HTTPException(status_code=404, detail="Key not found")
    return {"key": entry}


@router.post("/reorder")
def reorder(body: ReorderRequest) -> dict:
    return {"keys": api_keys.reorder_keys(body.ids)}


@router.post("/{key_id}/test")
def test_saved_key(key_id: str) -> dict:
    try:
        return api_keys.test_key(key_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Key not found") from exc


__all__ = ["router"]
