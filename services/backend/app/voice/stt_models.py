"""Model file discovery and OS free-RAM check for offline Whisper INT8 ONNX."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WhisperModelFiles:
    encoder: Path
    decoder: Path
    tokens: Path
    quantized_int8: bool


def discover_whisper_files(model_dir: Path) -> WhisperModelFiles | None:
    """Locate encoder, decoder, and tokens inside model_dir (preferring INT8 quantized ONNX)."""
    root = Path(model_dir)
    if not root.is_dir():
        return None
    tokens_candidates = sorted(root.glob("*tokens.txt"))
    if not tokens_candidates:
        return None

    enc_int8 = sorted(root.glob("*encoder.int8.onnx"))
    dec_int8 = sorted(root.glob("*decoder.int8.onnx"))
    if enc_int8 and dec_int8:
        return WhisperModelFiles(
            encoder=enc_int8[0],
            decoder=dec_int8[0],
            tokens=tokens_candidates[0],
            quantized_int8=True,
        )

    enc_fp = [p for p in sorted(root.glob("*encoder.onnx")) if ".int8." not in p.name]
    dec_fp = [p for p in sorted(root.glob("*decoder.onnx")) if ".int8." not in p.name]
    if enc_fp and dec_fp:
        return WhisperModelFiles(
            encoder=enc_fp[0],
            decoder=dec_fp[0],
            tokens=tokens_candidates[0],
            quantized_int8=False,
        )
    return None


def read_available_ram_gb() -> float | None:
    """Read current OS available physical RAM in GiB (read-only, Windows kernel32)."""
    if sys.platform != "win32":
        return None

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return round(m.ullAvailPhys / (1024**3), 2)
    except OSError:
        return None
    return None
