"""Metadata-only Windows audio endpoint discovery (never opens or records the microphone)."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable

from app.voice.contracts import AudioInputDevice, AudioOutputDevice


def _probe_windows_endpoints() -> tuple[list[AudioInputDevice], list[AudioOutputDevice]]:
    if sys.platform != "win32":
        return [], []
    cmd = (
        "Get-PnpDevice -Class AudioEndpoint -Status OK -ErrorAction SilentlyContinue | "
        "Select-Object FriendlyName, InstanceId | ConvertTo-Json -Compress"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", cmd],
            text=True,
            timeout=5,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (subprocess.SubprocessError, OSError):
        return [], []

    if not out:
        return [], []
    try:
        raw = json.loads(out)
    except json.JSONDecodeError:
        return [], []

    items = raw if isinstance(raw, list) else [raw]
    inputs: list[AudioInputDevice] = []
    outputs: list[AudioOutputDevice] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("FriendlyName", "")).strip()
        inst = str(item.get("InstanceId", "")).strip()
        if not name or not inst:
            continue
        # Windows MMDEVAPI convention: {0.0.1.00000000} = capture (input), {0.0.0.00000000} = render (output).
        if "{0.0.1." in inst:
            inputs.append(
                AudioInputDevice(id=inst[:256], name=name[:200], sample_rate=16000, channels=1)
            )
        elif "{0.0.0." in inst:
            outputs.append(AudioOutputDevice(id=inst[:256], name=name[:200]))
    return inputs, outputs


DeviceProbeFn = Callable[[], tuple[list[AudioInputDevice], list[AudioOutputDevice]]]


class DeviceManager:
    """Discovers available audio input/output devices using metadata only."""

    def __init__(self, probe_fn: DeviceProbeFn | None = None) -> None:
        self._probe_fn = probe_fn or _probe_windows_endpoints

    def list_devices(self) -> tuple[list[AudioInputDevice], list[AudioOutputDevice]]:
        return self._probe_fn()

    def has_input_device(self, device_id: str) -> bool:
        inputs, _ = self.list_devices()
        return any(d.id == device_id and d.available for d in inputs)

    def has_output_device(self, device_id: str) -> bool:
        _, outputs = self.list_devices()
        return any(d.id == device_id and d.available for d in outputs)
