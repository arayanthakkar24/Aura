# Aura — Prompt 8 Stage 8: Final Security Audit

- **Date:** 2026-12-28
- **Status:** Complete (all automated security & regression checks `PASS`; live physical mic/GUI tests noted `NOT TESTED`)
- **Git Commit:** None (`HEAD` remains `6e108f8`)

## Security Controls Audit Matrix

| Control | Implementation | Status |
| :--- | :--- | :---: |
| Default muted mic / zero auto-recording | `voice_enabled=False`, `microphone_muted=True`, `audio_recording_enabled=False` | `PASS` |
| Explicit mic consent & read-only check | `check_windows_mic_consent_readonly()` + WebView2 `getUserMedia` user gesture | `PASS` |
| Zero raw audio persisted to disk | Bounded in-memory buffers; `winsound.SND_MEMORY`; `rglob("*.wav/*.pcm") == []` | `PASS` |
| Buffer zeroization on drain/cancel/overflow | `zeroize_pcm_buffer()` + `pending.fill(0)` + `_speech_seen=False` on overflow | `PASS` |
| Zero cloud audio / zero telemetry | Pure local `sherpa-onnx` + `Ollama` (`127.0.0.1`) + SAPI; `cloud_enabled=false`, `telemetry_enabled=false` | `PASS` |
| Body size limits preserved | `64 KB` global cap; `256 KB` scoped strictly to `/api/voice/stt/chunk` & `/api/voice/vad/process` | `PASS` |
| Auth on every new route | All `/api/voice/{tts,conversation,wake-word,stt}/*` return `401` without valid Bearer token | `PASS` |
| Loopback-only & Host/Origin checks | `127.0.0.1` binding; non-loopback Ollama rejected; DNS rebinding blocked | `PASS` |
| SQLCipher AES-256 & Credential Manager | Unchanged (`Aura/DatabaseKey/v1`); non-secret TTS prefs stored encrypted | `PASS` |
| Prompt 6 risk-based approvals | Speech transcripts never auto-execute tools; Tier 2 Main-only; Tier 3 blocked (`cmd.exe` blocked) | `PASS` |
| Wake word strictly default OFF + RAM gate | `enabled=False`; refuses enable without model or sufficient free RAM | `PASS` |
| HUD least privilege | `ensure_main_window` blocks HUD from TTS/wake-word/device/language/Tier 2–3 mutations | `PASS` |
| Clean shutdown | `wake_word.disable()`, `tts_manager.shutdown()`, `stt_pipeline.shutdown()`, `repository.close()` | `PASS` |
| No shell execution / no `eval`/`exec` | SAPI params/text piped via stdin (never interpolated into PowerShell command) | `PASS` |

## Licensing Audit Notes
- **Installed & verified:** `sherpa-onnx==2.0.4` (**Apache-2.0**), `silero_vad.onnx` (**MIT**), `sherpa-onnx-whisper-base` (**MIT**), `qwen3:1.7b` (**Apache-2.0**), `sqlcipher3==0.7.0` (**BSD-style**).
- **Optional NOT downloaded (pending user decision):** `kokoro-multi-lang-v1_0.tar.bz2` (weights Apache-2.0, bundled **`espeak-ng-data` GPL-3.0**) and `sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2` (verify checksum/license before optional download).
