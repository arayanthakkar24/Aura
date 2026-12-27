"""Privacy helpers: read-only Windows mic consent check and in-memory PCM zeroization."""

from __future__ import annotations

import sys
from typing import Any

from app.voice.contracts import MicConsentStatus


def check_windows_mic_consent_readonly() -> MicConsentStatus:
    """Read Windows microphone privacy consent strictly read-only (never modifies settings)."""
    if sys.platform != "win32":
        return "unknown"
    try:
        import winreg

        base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, "Value")
            norm = str(val).strip().lower()
            if norm == "allow":
                return "allow"
            if norm == "deny":
                return "deny"
        return "unknown"
    except OSError:
        return "unknown"


def zeroize_pcm_buffer(buf: Any) -> None:
    """Overwrite mutable audio sample buffers with zeros before dropping references."""
    if isinstance(buf, bytearray):
        for i in range(len(buf)):
            buf[i] = 0
        buf.clear()
    elif isinstance(buf, list):
        for i in range(len(buf)):
            buf[i] = 0.0
        buf.clear()
