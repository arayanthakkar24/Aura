"""Idle timer preferences (assistant speaks first), off by default, with quiet hours.

Persists to ~/.openjarvis/idle_prefs.json (outside the repo, never in git).
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from typing import Any

from ultron.core.paths import get_config_dir

_LOCK = threading.RLock()
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "minutes": 30,
    "quiet_enabled": True,
    "quiet_start": "22:00",
    "quiet_end": "08:00",
    "message": "Hey, still around? Let me know if you need anything.",
}


def _prefs_path():
    return get_config_dir() / "idle_prefs.json"


def _parse_hhmm(val: str, fallback: str) -> str:
    s = (val or "").strip()
    return s if _TIME_RE.match(s) else fallback


def _to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def is_quiet_hours(prefs: dict[str, Any], now: datetime | None = None) -> bool:
    """Return True when `now` falls inside the configured quiet hours window."""
    if not prefs.get("quiet_enabled", True):
        return False
    start = _to_minutes(_parse_hhmm(str(prefs.get("quiet_start", "22:00")), "22:00"))
    end = _to_minutes(_parse_hhmm(str(prefs.get("quiet_end", "08:00")), "08:00"))
    if start == end:
        return False
    cur = now or datetime.now()
    cur_m = cur.hour * 60 + cur.minute
    if start < end:
        return start <= cur_m < end
    # Overnight window (e.g. 22:00 -> 08:00)
    return cur_m >= start or cur_m < end


def get_idle_prefs() -> dict[str, Any]:
    p = _prefs_path()
    with _LOCK:
        if not p.exists():
            return dict(DEFAULTS)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return dict(DEFAULTS)
            return _normalize(raw)
        except Exception:
            return dict(DEFAULTS)


def _normalize(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        minutes = int(raw.get("minutes", DEFAULTS["minutes"]))
    except (TypeError, ValueError):
        minutes = DEFAULTS["minutes"]
    minutes = max(1, min(480, minutes))
    msg = str(raw.get("message", DEFAULTS["message"])).strip()[:300] or DEFAULTS["message"]
    return {
        "enabled": bool(raw.get("enabled", False)),
        "minutes": minutes,
        "quiet_enabled": bool(raw.get("quiet_enabled", True)),
        "quiet_start": _parse_hhmm(str(raw.get("quiet_start", "22:00")), "22:00"),
        "quiet_end": _parse_hhmm(str(raw.get("quiet_end", "08:00")), "08:00"),
        "message": msg,
    }


def save_idle_prefs(patch: dict[str, Any]) -> dict[str, Any]:
    cur = get_idle_prefs()
    cur.update({k: v for k, v in patch.items() if v is not None})
    cleaned = _normalize(cur)
    p = _prefs_path()
    with _LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")
    return cleaned


__all__ = ["DEFAULTS", "get_idle_prefs", "is_quiet_hours", "save_idle_prefs"]
