"""Offline English-only Windows SAPI playback adapter (zero extra packages, instant stop)."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from abc import ABC, abstractmethod

from app.voice.errors import SapiUnavailableError


class AudioPlayback(ABC):
    @abstractmethod
    def list_voices(self) -> list[str]: ...

    @abstractmethod
    def speak_english(self, text: str, voice_name: str | None = None) -> str: ...

    @abstractmethod
    def stop(self) -> None: ...


class WindowsSapiPlayback(AudioPlayback):
    """Built-in Windows SAPI (System.Speech) English-only fallback adapter.

    Honest scope: installed Windows voices on this PC are English-only
    (David / Hazel / Zira). Hindi TTS is NOT supported by this adapter.
    """

    def __init__(self, *, voice_probe: list[str] | None = None) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._cached_voices: list[str] | None = voice_probe

    def list_voices(self) -> list[str]:
        if self._cached_voices is not None:
            return list(self._cached_voices)
        if sys.platform != "win32":
            self._cached_voices = []
            return []
        cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$vs = @($s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'en-*' } | "
            "ForEach-Object { $_.VoiceInfo.Name }); "
            "$s.Dispose(); "
            "$vs | ConvertTo-Json -Compress"
        )
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", cmd],
                text=True,
                timeout=5,
                stderr=subprocess.DEVNULL,
            ).strip()
            if not out:
                self._cached_voices = []
                return []
            parsed = json.loads(out)
            voices = [str(v) for v in (parsed if isinstance(parsed, list) else [parsed])]
            self._cached_voices = voices
            return list(voices)
        except (subprocess.SubprocessError, OSError, json.JSONDecodeError):
            self._cached_voices = []
            return []

    def speak_english(self, text: str, voice_name: str | None = None) -> str:
        clean_text = text.strip()[:500]
        if not clean_text:
            raise SapiUnavailableError("Cannot speak empty text.")
        voices = self.list_voices()
        if not voices:
            raise SapiUnavailableError("No enabled English Windows SAPI voices found.")
        chosen = voice_name if (voice_name and voice_name in voices) else voices[0]
        if voice_name and voice_name not in voices:
            raise SapiUnavailableError(f"Requested English SAPI voice is unavailable: {voice_name}")

        self.stop()
        if sys.platform != "win32":
            return chosen

        # Pass spoken text & voice strictly over stdin (never interpolated into PowerShell command text!).
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$voice = [Console]::In.ReadLine(); "
            "$text = [Console]::In.ReadToEnd(); "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "if ($voice) { $s.SelectVoice($voice) }; "
            "$s.Speak($text); "
            "$s.Dispose()"
        )
        with self._lock:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_script],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            if proc.stdin is not None:
                proc.stdin.write(f"{chosen}\n{clean_text}")
                proc.stdin.flush()
                proc.stdin.close()
            self._proc = proc
        return chosen

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass
