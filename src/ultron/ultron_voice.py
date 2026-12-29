"""Aura's voice engine: curated Edge neural voices, gender-preserving language switching,
automatic script/Hinglish/Gujlish detection, and optional metallic FX.

Used by the desktop app, the HUD (/v1/ultron/speak), and Voice Settings previews.
"""

from __future__ import annotations

import asyncio
import functools
import io
import json
import os
import re
import threading
from typing import Any

import numpy as np

from ultron import languages
from ultron.core.paths import get_config_dir

# Live-verified Edge TTS catalog: 4 curated male + 4 curated female English voices.
VOICE_CATALOG: dict[str, list[dict[str, str]]] = {
    "male": [
        {"id": "en-IN-PrabhatNeural", "label": "Prabhat", "locale": "en-IN", "desc": "Indian English · clear"},
        {"id": "en-US-AndrewMultilingualNeural", "label": "Andrew", "locale": "en-US", "desc": "Multilingual · warm"},
        {"id": "en-US-ChristopherNeural", "label": "Christopher", "locale": "en-US", "desc": "US English · deep"},
        {"id": "en-US-BrianMultilingualNeural", "label": "Brian", "locale": "en-US", "desc": "Multilingual · calm"},
    ],
    "female": [
        {"id": "en-IN-NeerjaExpressiveNeural", "label": "Neerja", "locale": "en-IN", "desc": "Indian English · expressive"},
        {"id": "en-US-AvaMultilingualNeural", "label": "Ava", "locale": "en-US", "desc": "Multilingual · natural"},
        {"id": "en-US-EmmaMultilingualNeural", "label": "Emma", "locale": "en-US", "desc": "Multilingual · bright"},
        {"id": "en-GB-HollieNeural", "label": "Hollie", "locale": "en-GB", "desc": "British English · crisp"},
    ],
}

# Real live-checked Edge TTS voices per regional language (keeps chosen gender on switch).
LANGUAGE_VOICES: dict[str, dict[str, str]] = {
    "hi": {"name": "Hindi", "male": "hi-IN-MadhurNeural", "female": "hi-IN-SwaraNeural"},
    "gu": {"name": "Gujarati", "male": "gu-IN-NiranjanNeural", "female": "gu-IN-DhwaniNeural"},
    "mr": {"name": "Marathi", "male": "mr-IN-ManoharNeural", "female": "mr-IN-AarohiNeural"},
    "ta": {"name": "Tamil", "male": "ta-IN-ValluvarNeural", "female": "ta-IN-PallaviNeural"},
    "te": {"name": "Telugu", "male": "te-IN-MohanNeural", "female": "te-IN-ShrutiNeural"},
    "bn": {"name": "Bengali", "male": "bn-IN-BashkarNeural", "female": "bn-IN-TanishaaNeural"},
}

_SCRIPT_REGEX: list[tuple[str, re.Pattern[str]]] = [
    ("gu", re.compile(r"[\u0a80-\u0aff]")),
    ("hi", re.compile(r"[\u0900-\u097f]")),
    ("bn", re.compile(r"[\u0980-\u09ff]")),
    ("ta", re.compile(r"[\u0b80-\u0bff]")),
    ("te", re.compile(r"[\u0c00-\u0c7f]")),
]

VOICE = os.environ.get("ULTRON_VOICE", "en-IN-PrabhatNeural")
PITCH = os.environ.get("ULTRON_PITCH", "+0Hz")
RATE = os.environ.get("ULTRON_RATE", "+0%")
HINDI_VOICE = os.environ.get("ULTRON_HINDI_VOICE", languages.get("hi")["tts_voice"])

_HINGLISH = set(languages.get("hi")["latin_words"])
_GUJLISH = set(languages.get("gu")["latin_words"]) if "gu" in languages.packs() else set()
_PREFS_LOCK = threading.RLock()


def _prefs_path():
    return get_config_dir() / "voice_prefs.json"


def _all_catalog_ids() -> dict[str, str]:
    out: dict[str, str] = {}
    for gender, items in VOICE_CATALOG.items():
        for item in items:
            out[item["id"]] = gender
    return out


def get_voice_prefs() -> dict[str, Any]:
    """Load persisted voice choice (defaults to Prabhat / male / natural FX=0)."""
    defaults = {
        "voice_id": VOICE if VOICE in _all_catalog_ids() else "en-IN-PrabhatNeural",
        "gender": _all_catalog_ids().get(VOICE, "male"),
        "fx": 0.0,
    }
    p = _prefs_path()
    with _PREFS_LOCK:
        if not p.exists():
            return defaults
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            gender = str(raw.get("gender", defaults["gender"])).lower()
            if gender not in ("male", "female"):
                gender = "male"
            vid = str(raw.get("voice_id", defaults["voice_id"]))
            if vid in _all_catalog_ids():
                gender = _all_catalog_ids()[vid]
            fx_val = float(raw.get("fx", defaults["fx"]))
            fx_val = max(0.0, min(2.0, fx_val))
            return {"voice_id": vid, "gender": gender, "fx": fx_val}
        except Exception:
            return defaults


def save_voice_prefs(*, voice_id: str | None = None, gender: str | None = None, fx: float | None = None) -> dict[str, Any]:
    cur = get_voice_prefs()
    if voice_id:
        cur["voice_id"] = voice_id.strip()
        if cur["voice_id"] in _all_catalog_ids():
            cur["gender"] = _all_catalog_ids()[cur["voice_id"]]
    if gender in ("male", "female"):
        cur["gender"] = gender
    if fx is not None:
        cur["fx"] = max(0.0, min(2.0, float(fx)))
    p = _prefs_path()
    with _PREFS_LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return cur


def detect_language(text: str) -> str:
    """Detect script or Romanized Hindi (Hinglish) / Gujarati (Gujlish)."""
    for code, pat in _SCRIPT_REGEX:
        if pat.search(text):
            return code
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return "en"
    gu_hits = sum(w in _GUJLISH for w in words)
    hi_hits = sum(w in _HINGLISH for w in words)
    if gu_hits >= 2 and gu_hits >= hi_hits and gu_hits >= 0.22 * len(words):
        return "gu"
    if gu_hits == 1 and hi_hits == 0 and len(words) <= 3:
        return "gu"
    if hi_hits >= 2 and hi_hits >= 0.22 * len(words):
        return "hi"
    if hi_hits == 1 and len(words) <= 3:
        return "hi"
    return "en"


def is_hindi(text: str) -> bool:
    """Devanagari, or mostly Hindi words written in Latin letters."""
    return detect_language(text) == "hi"


def pick_voice(text: str, voice: str | None = None, gender: str | None = None) -> str:
    """Select the voice matching the detected language while preserving gender."""
    prefs = get_voice_prefs()
    chosen_gender = gender if gender in ("male", "female") else prefs["gender"]
    chosen_voice = voice or prefs["voice_id"]
    if chosen_voice in _all_catalog_ids() and gender is None:
        chosen_gender = _all_catalog_ids()[chosen_voice]
    lang = detect_language(text)
    if lang in LANGUAGE_VOICES:
        return LANGUAGE_VOICES[lang][chosen_gender]
    return chosen_voice or VOICE


def fx(audio: np.ndarray, sr: int, amount: float | None = None) -> np.ndarray:
    """Optional metallic effect (0 = clean natural voice, 1 = layered robotic)."""
    k = float(os.environ.get("ULTRON_FX", str(get_voice_prefs()["fx"]))) if amount is None else amount
    x = audio.mean(axis=1) if audio.ndim > 1 else audio
    x = x.astype(np.float32)
    if k <= 0:
        return x
    from scipy.signal import butter, lfilter

    d = int(sr * 0.0085)
    a = np.zeros(d + 1)
    a[0], a[d] = 1.0, -0.5
    comb = lfilter([1.0], a, x)
    late = np.concatenate([np.zeros(int(sr * 0.021), np.float32), x])[: len(x)]
    b, a2 = butter(2, 260 / (sr / 2))
    low = lfilter(b, a2, x)
    t = np.arange(len(x)) / sr
    ring = x * np.sin(2 * np.pi * 46 * t)
    y = x + k * (0.32 * comb + 0.28 * late + 0.55 * low + 0.12 * ring)
    peak = float(np.max(np.abs(y))) or 1.0
    return (y / peak * 0.9).astype(np.float32)


def trim(audio: np.ndarray, sr: int) -> np.ndarray:
    loud = np.flatnonzero(
        np.abs(audio if audio.ndim == 1 else audio.mean(axis=1)) > 0.01
    )
    if not len(loud):
        return audio
    return audio[max(0, loud[0] - int(sr * 0.03)) : loud[-1] + int(sr * 0.2)]


def warm() -> None:
    def load() -> None:
        import edge_tts  # noqa: F401
        import soundfile  # noqa: F401

    threading.Thread(target=load, name="ultron-voice-warm", daemon=True).start()


def synth(
    text: str,
    voice: str | None = None,
    *,
    gender: str | None = None,
    fx_amount: float | None = None,
) -> tuple[np.ndarray, int]:
    resolved_voice = pick_voice(text, voice=voice, gender=gender)
    resolved_fx = get_voice_prefs()["fx"] if fx_amount is None else float(fx_amount)
    if len(text) <= 60:
        return _short(text, resolved_voice, resolved_fx)
    return _synth(text, resolved_voice, resolved_fx)


@functools.lru_cache(maxsize=64)
def _short(text: str, voice: str, fx_amount: float) -> tuple[np.ndarray, int]:
    audio, sr = _synth(text, voice, fx_amount)
    audio.flags.writeable = False
    return audio, sr


def _synth(text: str, voice: str, fx_amount: float) -> tuple[np.ndarray, int]:
    import edge_tts
    import soundfile as sf

    async def grab() -> bytes:
        buf = b""
        async for chunk in edge_tts.Communicate(
            text,
            voice,
            rate=RATE,
            pitch=PITCH,
        ).stream():
            if chunk["type"] == "audio":
                buf += chunk["data"]
        return buf

    data, sr = sf.read(io.BytesIO(asyncio.run(grab())), dtype="float32")
    return fx(trim(data, sr), sr, amount=fx_amount), sr


def wav_bytes(
    audio: np.ndarray, sr: int, fmt: str = "WAV", subtype: str | None = None
) -> bytes:
    import soundfile as sf

    out = io.BytesIO()
    sf.write(out, audio, sr, format=fmt, subtype=subtype)
    return out.getvalue()
