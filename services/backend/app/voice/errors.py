"""Typed exception hierarchy for Aura's offline voice foundation."""

from __future__ import annotations


class VoiceError(RuntimeError):
    """Base error for offline voice subsystem operations."""


class MicrophonePermissionDeniedError(VoiceError):
    """Raised when Windows microphone privacy consent denies access."""


class DeviceDisconnectedError(VoiceError):
    """Raised when the selected audio input/output device is unavailable."""


class VadUnavailableError(VoiceError):
    """Raised when sherpa-onnx or the Silero VAD ONNX model is missing/unusable."""


class AudioBufferOverflowError(VoiceError):
    """Raised when a capture buffer exceeds its strict configured memory cap."""


class SapiUnavailableError(VoiceError):
    """Raised when Windows SAPI or the requested English voice is unavailable."""
