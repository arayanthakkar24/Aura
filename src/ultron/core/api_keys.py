"""Secure multi-key API store with priority ordering and automatic failover.

Stores keys in ~/.openjarvis/api_keys.json (outside the repo, never in git).
On Windows, each API key is encrypted at rest using Windows DPAPI
(CryptProtectData / CryptUnprotectData via ctypes — no extra packages).
On non-Windows platforms, the file is written with 0o600 permissions.
HTTP API responses only ever expose the last 4 characters.
"""

from __future__ import annotations

import base64
import ctypes
import json
import logging
import os
import sys
import threading
import time
import uuid
from ctypes import wintypes
from typing import Any
from urllib.parse import urlparse

import httpx

from ultron.core.paths import get_config_dir
from ultron.security.file_utils import secure_write_text

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_DPAPI_PREFIX = "dpapi:"

PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-3.8-flash",
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openrouter/auto",
    },
    "custom": {
        "label": "Custom OpenAI-compatible",
        "base_url": "",
        "default_model": "",
    },
}


def _store_path():
    return get_config_dir() / "api_keys.json"


# ---------------------------------------------------------------------------
# Windows DPAPI encryption (zero external dependencies)
# ---------------------------------------------------------------------------


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(plaintext: str) -> str:
    raw = plaintext.encode("utf-8")
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    # CRYPTPROTECT_UI_FORBIDDEN = 0x1
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(in_blob), None, None, None, None, 0x1, ctypes.byref(out_blob)
    )
    if not ok:
        raise OSError("CryptProtectData failed")
    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(encoded: str) -> str:
    raw = base64.b64decode(encoded[len(_DPAPI_PREFIX) :].encode("ascii"))
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, 0x1, ctypes.byref(out_blob)
    )
    if not ok:
        raise OSError("CryptUnprotectData failed")
    try:
        decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return decrypted.decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def _encrypt_secret(secret: str) -> str:
    if sys.platform == "win32":
        try:
            return _dpapi_protect(secret)
        except Exception as exc:
            logger.warning("DPAPI encryption unavailable (%s); relying on file ACL", exc)
    return secret


def _decrypt_secret(stored: str) -> str:
    if stored.startswith(_DPAPI_PREFIX):
        if sys.platform != "win32":
            return ""
        try:
            return _dpapi_unprotect(stored)
        except Exception as exc:
            logger.warning("Could not decrypt DPAPI key entry: %s", exc)
            return ""
    return stored


# ---------------------------------------------------------------------------
# Internal file I/O
# ---------------------------------------------------------------------------


def _load_raw() -> list[dict[str, Any]]:
    path = _store_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("keys"), list):
            return [e for e in data["keys"] if isinstance(e, dict)]
        if isinstance(data, list):
            return [e for e in data if isinstance(e, dict)]
    except Exception as exc:
        logger.warning("Could not read api_keys.json: %s", exc)
    return []


def _save_raw(entries: list[dict[str, Any]]) -> None:
    path = _store_path()
    payload = json.dumps({"version": 1, "keys": entries}, indent=2)
    secure_write_text(path, payload, mode=0o600, encoding="utf-8")


def _mask_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id", ""),
        "provider": entry.get("provider", ""),
        "label": entry.get("label", ""),
        "last4": entry.get("last4", ""),
        "base_url": entry.get("base_url", ""),
        "model": entry.get("model", ""),
        "enabled": bool(entry.get("enabled", True)),
        "encrypted": str(entry.get("secret", "")).startswith(_DPAPI_PREFIX),
    }


def _clean_base_url(provider: str, base_url: str) -> str:
    raw = (base_url or "").strip().rstrip("/")
    if not raw:
        raw = PROVIDER_DEFAULTS[provider]["base_url"]
    if provider == "custom" and not raw:
        raise ValueError("Custom provider requires a base URL (e.g. https://api.example.com/v1).")
    if raw:
        parsed = urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Base URL must start with http:// or https://.")
    return raw


def _last4(secret: str) -> str:
    s = secret.strip()
    if len(s) <= 4:
        return "*" * len(s)
    return s[-4:]


# ---------------------------------------------------------------------------
# Public CRUD & runtime API
# ---------------------------------------------------------------------------


def list_keys() -> list[dict[str, Any]]:
    """Return all saved keys in priority order, showing only the last 4 chars."""
    with _LOCK:
        return [_mask_entry(e) for e in _load_raw()]


def add_key(
    *,
    provider: str,
    api_key: str,
    label: str = "",
    base_url: str = "",
    model: str = "",
    enabled: bool = True,
) -> dict[str, Any]:
    prov = (provider or "").strip().lower()
    if prov not in PROVIDER_DEFAULTS:
        raise ValueError(f"Unsupported provider: {provider!r}")
    secret = (api_key or "").strip()
    if not secret:
        raise ValueError("API key must not be empty.")
    url = _clean_base_url(prov, base_url)
    entry = {
        "id": uuid.uuid4().hex,
        "provider": prov,
        "label": (label or "").strip()[:60],
        "secret": _encrypt_secret(secret),
        "last4": _last4(secret),
        "base_url": url,
        "model": (model or "").strip()[:120],
        "enabled": bool(enabled),
        "created_at": int(time.time()),
    }
    with _LOCK:
        entries = _load_raw()
        entries.append(entry)
        _save_raw(entries)
    return _mask_entry(entry)


def delete_key(key_id: str) -> bool:
    with _LOCK:
        entries = _load_raw()
        new_entries = [e for e in entries if e.get("id") != key_id]
        if len(new_entries) == len(entries):
            return False
        _save_raw(new_entries)
        return True


def update_key(
    key_id: str,
    *,
    enabled: bool | None = None,
    label: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any] | None:
    with _LOCK:
        entries = _load_raw()
        for e in entries:
            if e.get("id") == key_id:
                if enabled is not None:
                    e["enabled"] = bool(enabled)
                if label is not None:
                    e["label"] = label.strip()[:60]
                if model is not None:
                    e["model"] = model.strip()[:120]
                if base_url is not None:
                    e["base_url"] = _clean_base_url(e["provider"], base_url)
                _save_raw(entries)
                return _mask_entry(e)
    return None


def reorder_keys(ids: list[str]) -> list[dict[str, Any]]:
    with _LOCK:
        entries = _load_raw()
        by_id = {e.get("id"): e for e in entries}
        ordered: list[dict[str, Any]] = []
        seen: set[str] = set()
        for key_id in ids:
            if key_id in by_id and key_id not in seen:
                ordered.append(by_id[key_id])
                seen.add(key_id)
        for e in entries:
            eid = e.get("id", "")
            if eid not in seen:
                ordered.append(e)
        _save_raw(ordered)
        return [_mask_entry(e) for e in ordered]


def iter_active_keys(provider: str | None = None) -> list[dict[str, str]]:
    """Return decrypted enabled keys in priority order (internal backend use only)."""
    with _LOCK:
        entries = _load_raw()
    prov_filter = provider.strip().lower() if provider else None
    out: list[dict[str, str]] = []
    for e in entries:
        if not e.get("enabled", True):
            continue
        prov = str(e.get("provider", "")).lower()
        if prov_filter and prov != prov_filter:
            continue
        secret = _decrypt_secret(str(e.get("secret", "")))
        if not secret:
            continue
        meta = PROVIDER_DEFAULTS.get(prov, PROVIDER_DEFAULTS["custom"])
        base = str(e.get("base_url") or meta["base_url"]).rstrip("/")
        model = str(e.get("model") or meta["default_model"]).strip()
        if not base:
            continue
        out.append(
            {
                "id": str(e.get("id", "")),
                "provider": prov,
                "label": str(e.get("label") or meta["label"]),
                "last4": str(e.get("last4", "")),
                "api_key": secret,
                "base_url": base,
                "model": model,
            }
        )
    return out


def has_active_keys() -> bool:
    return bool(iter_active_keys())


def storage_info() -> dict[str, Any]:
    return {
        "encryption": "Windows DPAPI" if sys.platform == "win32" else "file ACL 0600",
        "path": str(_store_path()),
        "env_override_hint": "Keys are stored outside the repository and never committed to git.",
    }


def _safe_error(text: str, secret: str) -> str:
    msg = (text or "").strip().replace("\r", " ").replace("\n", " ")
    if secret and secret in msg:
        msg = msg.replace(secret, "***")
    if len(msg) > 180:
        msg = msg[:177] + "..."
    return msg


def test_key(key_id: str) -> dict[str, Any]:
    """Send a minimal request to verify a saved key works without leaking it."""
    with _LOCK:
        entry = next((e for e in _load_raw() if e.get("id") == key_id), None)
    if entry is None:
        raise KeyError("Key not found")
    secret = _decrypt_secret(str(entry.get("secret", "")))
    if not secret:
        return {"ok": False, "latency_ms": 0, "message": "Could not decrypt stored key."}

    prov = str(entry.get("provider", "custom")).lower()
    meta = PROVIDER_DEFAULTS.get(prov, PROVIDER_DEFAULTS["custom"])
    base = str(entry.get("base_url") or meta["base_url"]).rstrip("/")
    model = str(entry.get("model") or meta["default_model"]).strip()
    headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}

    t0 = time.monotonic()
    try:
        with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            r = client.get(f"{base}/models", headers=headers)
            # Some OpenAI-compatible endpoints omit /models; try a 1-token chat if needed.
            if r.status_code in (404, 405) and model:
                r = client.post(
                    f"{base}/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": "hi"}],
                        "max_tokens": 1,
                    },
                )
        ms = int((time.monotonic() - t0) * 1000)
        if 200 <= r.status_code < 300:
            return {
                "ok": True,
                "status_code": r.status_code,
                "latency_ms": ms,
                "message": f"Connected ({ms} ms)",
            }
        detail = _safe_error(r.text, secret)
        if r.status_code in (401, 403):
            msg = f"Auth failed ({r.status_code}): check this key"
        elif r.status_code == 429:
            msg = f"Rate limited (429): quota reached or busy"
        else:
            msg = f"HTTP {r.status_code}: {detail or 'request failed'}"
        return {"ok": False, "status_code": r.status_code, "latency_ms": ms, "message": msg}
    except httpx.TimeoutException:
        return {"ok": False, "latency_ms": int((time.monotonic() - t0) * 1000), "message": "Timed out connecting to provider"}
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "message": _safe_error(str(exc), secret) or type(exc).__name__,
        }


__all__ = [
    "PROVIDER_DEFAULTS",
    "add_key",
    "delete_key",
    "has_active_keys",
    "iter_active_keys",
    "list_keys",
    "reorder_keys",
    "storage_info",
    "test_key",
    "update_key",
]
