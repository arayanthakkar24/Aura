"""Stage 4: Offline TTS engine adapters (Kokoro-82M via sherpa-onnx + Windows SAPI EN fallback)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from app.voice.errors import VoiceError
from app.voice.stt_models import read_available_ram_gb
from app.voice.tts_config import DEFAULT_KOKORO_DIR, KOKORO_VOICES


class TtsUnavailableError(VoiceError):
    """Raised when no compatible offline TTS engine/voice is available."""


class TtsEngine(ABC):
    name: str

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def list_voices(self) -> list[str]: ...

    @abstractmethod
    def speak(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float = 1.0,
        volume: float = 0.9,
        cancel_event: threading.Event | None = None,
    ) -> str: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def unload(self) -> None: ...


class WindowsSapiTtsAdapter(TtsEngine):
    """Offline Windows SAPI (System.Speech) EN-only engine with real Rate & Volume control."""

    name = "windows_sapi_en_only"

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

    def is_available(self) -> bool:
        return len(self.list_voices()) > 0

    def speak(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float = 1.0,
        volume: float = 0.9,
        cancel_event: threading.Event | None = None,
    ) -> str:
        clean = text.strip()[:2000]
        if not clean:
            raise TtsUnavailableError("Cannot speak empty text.")
        if cancel_event is not None and cancel_event.is_set():
            return ""
        voices = self.list_voices()
        if not voices:
            raise TtsUnavailableError("No enabled English Windows SAPI voices found.")
        chosen = voice if (voice and voice in voices) else voices[0]
        # Map 0.5..2.0 speed -> SAPI Rate -5..+6; 0.0..1.0 -> Volume 0..100
        sapi_rate = max(-10, min(10, round((speed - 1.0) * 6)))
        sapi_vol = max(0, min(100, round(volume * 100)))

        self.stop()
        if sys.platform != "win32":
            return chosen

        # Pass parameters & text strictly over stdin (never interpolated into PowerShell!).
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$voice = [Console]::In.ReadLine(); "
            "$rate = [int]([Console]::In.ReadLine()); "
            "$vol = [int]([Console]::In.ReadLine()); "
            "$text = [Console]::In.ReadToEnd(); "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "if ($voice) { $s.SelectVoice($voice) }; "
            "$s.Rate = $rate; $s.Volume = $vol; "
            "$s.Speak($text); $s.Dispose()"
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
                proc.stdin.write(f"{chosen}\n{sapi_rate}\n{sapi_vol}\n{clean}")
                proc.stdin.flush()
                proc.stdin.close()
            self._proc = proc
        try:
            while proc.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    self.stop()
                    return chosen
                threading.Event().wait(0.05)
        finally:
            with self._lock:
                if self._proc is proc:
                    self._proc = None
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

    def unload(self) -> None:
        self.stop()


class KokoroSherpaTtsEngine(TtsEngine):
    """Offline Kokoro-82M v1.0 ONNX adapter via sherpa-onnx (EN + Hindi voices when installed).

    NOTE: Model download is NOT performed automatically. Requires user approval due to
    GPL-3.0 ``espeak-ng-data`` bundled for Hindi/multilingual phonemization.
    """

    name = "kokoro"

    def __init__(
        self,
        *,
        model_dir: Path = DEFAULT_KOKORO_DIR,
        num_threads: int = 2,
        min_free_ram_gb: float = 0.8,
    ) -> None:
        self._model_dir = Path(model_dir)
        self._num_threads = num_threads
        self._min_free_ram_gb = min_free_ram_gb
        self._lock = threading.Lock()
        self._tts: Any | None = None
        self._stop_event = threading.Event()

    def _model_files_ok(self) -> bool:
        return (
            (self._model_dir / "model.onnx").is_file()
            and (self._model_dir / "voices.bin").is_file()
            and (self._model_dir / "tokens.txt").is_file()
        )

    def is_available(self) -> bool:
        return self._model_files_ok()

    def is_loaded(self) -> bool:
        with self._lock:
            return self._tts is not None

    def list_voices(self) -> list[str]:
        return list(KOKORO_VOICES.keys()) if self._model_files_ok() else []

    def _ensure_loaded_locked(self) -> Any:
        if self._tts is not None:
            return self._tts
        if not self._model_files_ok():
            raise TtsUnavailableError(
                f"Kokoro-82M TTS model not installed under {self._model_dir}."
            )
        free_gb = read_available_ram_gb()
        if free_gb is not None and free_gb < self._min_free_ram_gb:
            raise TtsUnavailableError(
                f"Insufficient free RAM ({free_gb:.2f} GB) to load Kokoro-82M."
            )
        import sherpa_onnx

        data_dir = self._model_dir / "espeak-ng-data"
        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                    model=str(self._model_dir / "model.onnx"),
                    voices=str(self._model_dir / "voices.bin"),
                    tokens=str(self._model_dir / "tokens.txt"),
                    data_dir=str(data_dir) if data_dir.is_dir() else "",
                ),
                num_threads=self._num_threads,
                provider="cpu",
            )
        )
        self._tts = sherpa_onnx.OfflineTts(cfg)
        return self._tts

    def speak(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float = 1.0,
        volume: float = 0.9,
        cancel_event: threading.Event | None = None,
    ) -> str:
        clean = text.strip()[:2000]
        if not clean:
            raise TtsUnavailableError("Cannot speak empty text.")
        chosen = voice if (voice and voice in KOKORO_VOICES) else "af_heart"
        sid = KOKORO_VOICES[chosen][0]
        self._stop_event.clear()

        with self._lock:
            tts = self._ensure_loaded_locked()
            if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                return chosen
            audio = tts.generate(clean, sid=sid, speed=max(0.5, min(2.0, speed)))

        if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
            return chosen

        # Scale samples by volume in memory and play via Windows winsound SND_MEMORY (zero disk file!).
        if sys.platform == "win32":
            import winsound

            scale = max(0.0, min(1.0, volume)) * 32767.0
            pcm_bytes = bytearray()
            for sample in audio.samples:
                v = max(-32768, min(32767, int(sample * scale)))
                pcm_bytes.extend(v.to_bytes(2, "little", signed=True))
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(int(audio.sample_rate))
                wf.writeframes(pcm_bytes)
            winsound.PlaySound(buf.getvalue(), winsound.SND_MEMORY)
        return chosen

    def stop(self) -> None:
        self._stop_event.set()
        if sys.platform == "win32":
            import winsound

            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass

    def unload(self) -> None:
        self.stop()
        with self._lock:
            self._tts = None
