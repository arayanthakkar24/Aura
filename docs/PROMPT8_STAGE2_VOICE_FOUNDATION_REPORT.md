# Aura — Prompt 8 (Stage 2) Report: Voice Foundation + `sherpa-onnx` + Silero VAD

- **Date:** 2026-12-28
- **Project Root:** `A:\Projects\Aura`
- **Status Legend:** `PASS` (executed & verified) · `FAIL` (executed & failed) · `BLOCKED` (constraint/missing component) · `NOT TESTED` (requires live human mic/GUI check)
- **Git Commit Created:** **No** (`HEAD` remains `6e108f8`)
- **Out of Scope (Not Done):** No STT transcription, no Whisper download, no Kokoro TTS, no wake-word/`openWakeWord`, no Android work, no SQLCipher/Credential Manager/Prompt 6 changes.

---

## 1. Pre-Installation Environment Inspection

- Windows 11 Home Single Language `64-bit`, AMD Ryzen 7 7730U (`8C/16T`, `AVX2=True`), `Python 3.11.9` (`services/backend/.venv`), `rustc 1.101.0`.
- Free RAM before install: `4.38 GB` (`15.34 GB` usable); free disk: `A:` `174.50 GB`, `C:` `32.92 GB`.
- Existing audio packages in `.venv` before install: **none**.
- Audio device metadata only (no mic opened): `Microphone Array (AMD Audio Device)`, `Speaker (Realtek(R) Audio)`, `Headphones/Headset (TUNE EASE)`.
- English-only Windows SAPI voices: `Microsoft David Desktop` (`en-US`), `Microsoft Hazel Desktop` (`en-GB`), `Microsoft Zira Desktop` (`en-US`). Zero Hindi SAPI voices.

---

## 2. Installed Packages, Model, SHA-256 & Licenses

Downloaded to `A:\Dev\voice-stage2\` (wheels) and `A:\AuraModels\speech\vad\` (model), **SHA-256 verified byte-for-byte before installation** (no CUDA, no DirectML, no extra transitive deps):

| Artifact | Version | Size (Bytes) | Verified SHA-256 | License | Source / Path |
| :--- | :---: | :---: | :--- | :--- | :--- |
| `sherpa-onnx-core` | `2.0.4` | `18,346,926` | `C4AE7A06BEDC35B52F1278C2DBDDD5D33758AE0573A11357BCF87577C8502574` | **Apache-2.0** | Official PyPI wheel (`py3-none-win_amd64`, `REQUIRES_DIST=None`) → `.venv` |
| `sherpa-onnx` | `2.0.4` | `2,832,331` | `1C2299520CE51C73F6E3A3911837645DD43FD66CB2E13DBB2D4E4F90248861F4` | **Apache-2.0** | Official PyPI wheel (`cp311-cp311-win_amd64`, pinned in `pyproject.toml`) → `.venv` |
| `silero_vad.onnx` | `asr-models` | `643,854` | `9E2449E1087496D8D4CABA907F23E0BD3F78D91FA552479BB9C23AC09CBB1FD6` | **MIT** | `https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx` → `A:\AuraModels\speech\vad\silero_vad.onnx` |

*(No Authenticode signature exists on PyPI wheels / ONNX weights; integrity verified via official PyPI/GitHub release SHA-256 digests.)*

---

## 3. Silero VAD Smoke & Synthetic Speech Test (Zero Mic Access)

- **Smoke test (`sherpa_onnx.VoiceActivityDetector`, CPU, `num_threads=1`, `16 kHz`):**
  - Load time: **`107.8 ms`**
  - RAM before / after: `3667.3 MB` → `3663.9 MB` free (**`+3.4 MB` delta**)
  - Pure silence (`1.0 s`, 32 × 512 samples): `is_speech_detected() = False` (`PASS`)
  - Synthetic sine-wave tone (`220/440 Hz`): `is_speech_detected() = False` (real neural speech classifier ignores non-speech tones)
- **Automated SAPI-synthesized WAV test (`test_silero_vad_real_onnx_synthetic_silence_and_sapi_wav`):**
  - Synthesized English phrase into disposable `tmp_path/synth_test.wav` via Windows SAPI (`16 kHz` mono PCM), fed in 512-sample chunks → **`speech_detected = True`** (`PASS`), then `reset()` → `False`, `release()` → `is_loaded() = False` (`PASS`).

---

## 4. Modular Voice Architecture (`services/backend/app/voice/`)

| Module | Purpose |
| :--- | :--- |
| [contracts.py](file:///a:/Projects/Aura/services/backend/app/voice/contracts.py) | Pydantic v2 (`extra="forbid"`) contracts: `VoiceState`, `AudioInputDevice`, `AudioOutputDevice`, `VoiceSession`, `VoiceStatusResponse`, `VadProcessResponse`, `SapiSpeakRequest` (`language: Literal["en"]`) |
| [config.py](file:///a:/Projects/Aura/services/backend/app/voice/config.py) | Privacy-first defaults (`voice_enabled=False`, `microphone_muted=True`, `wake_word_enabled=False`, `audio_recording_enabled=False`, `vad_model_path=A:\AuraModels\speech\vad\silero_vad.onnx`) |
| [errors.py](file:///a:/Projects/Aura/services/backend/app/voice/errors.py) | Typed error classes (`MicrophonePermissionDeniedError`, `DeviceDisconnectedError`, `VadUnavailableError`, `AudioBufferOverflowError`, `SapiUnavailableError`) |
| [privacy.py](file:///a:/Projects/Aura/services/backend/app/voice/privacy.py) | Read-only Windows mic consent check (`HKCU\...\ConsentStore\microphone`) + `zeroize_pcm_buffer()` |
| [device_manager.py](file:///a:/Projects/Aura/services/backend/app/voice/device_manager.py) | Metadata-only Windows `AudioEndpoint` discovery (never opens mic) |
| [audio_capture.py](file:///a:/Projects/Aura/services/backend/app/voice/audio_capture.py) | `AudioCapture` ABC + `BoundedInMemoryCapture` (mono PCM, strict rate validation, hard cap, clears & zeroizes on overflow/stop) |
| [audio_output.py](file:///a:/Projects/Aura/services/backend/app/voice/audio_output.py) | `AudioPlayback` ABC + `WindowsSapiPlayback` (English-only `David`/`Hazel`/`Zira`, text piped via stdin, instant `stop()`) |
| [vad_engine.py](file:///a:/Projects/Aura/services/backend/app/voice/vad_engine.py) | `VoiceActivityDetector` ABC + lazy CPU-only `SileroVadEngine` wrapping `sherpa_onnx` |
| [manager.py](file:///a:/Projects/Aura/services/backend/app/voice/manager.py) | `VoiceManager` (default muted, explicit PTT start/stop, mute, cancel, disconnect check, cleanup on shutdown) |

- **API endpoints added** in [main.py](file:///a:/Projects/Aura/services/backend/app/main.py) (all Bearer-auth + Host/Origin protected): `GET /api/voice/status`, `GET /api/voice/devices`, `POST /api/voice/devices/input`, `POST /api/voice/devices/output`, `POST /api/voice/ptt/start`, `POST /api/voice/ptt/stop`, `POST /api/voice/mute`, `POST /api/voice/stop`, `POST /api/voice/vad/process`, `POST /api/voice/sapi/speak`, `POST /api/voice/sapi/stop`.
- **Clean shutdown:** `server.py` calls `app.state.voice_manager.shutdown()` on exit.
- **No coupling to Ollama:** Voice logic is completely separate from `OllamaProvider`; zero raw PCM ever sent to Ollama.

---

## 5. Tauri, Main Window & HUD Integration

- **Tauri IPC ([main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs)):**
  - `Main`-only mutations: `aura_voice_devices`, `aura_voice_select_input`, `aura_voice_ptt_start`, `aura_voice_ptt_stop`, `aura_voice_sapi_speak`.
  - Shared `Main`/`HUD` safe controls: `aura_voice_status`, `aura_voice_mute`, `aura_voice_stop`, `aura_voice_sapi_stop`.
  - HUD still has **zero** Tier 2/3 approval permissions.
- **Main Window ([App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx)):** Existing **Voice** drawer updated (no redesign) with Voice State, Microphone (`MUTED`/`ACTIVE (PTT)`), OS Mic Consent, Silero VAD readiness, STT/Wake Word/Recording (`OFF`), Fallback TTS (`SAPI EN (3)`), Microphone device dropdown, **Push-to-Talk / Stop PTT**, **Mute**, **Stop & Release**, **Test SAPI (EN)**, and **Stop Speech**.
- **HUD ([hud.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/hud/hud.tsx)):** Added `mapVoiceStateToCore()` (`muted`/`listening`/`speech_detected`/`processing`/`error`), compact voice state readout, and **MUTE** button.

---

## 6. Security & Privacy Verification

| Requirement | Result | Status |
| :--- | :--- | :---: |
| Default `voice_enabled=false`, `microphone_muted=true`, `wake_word_enabled=false`, `audio_recording_enabled=false` | Verified in unit + API tests | `PASS` |
| Unauthenticated `/api/voice/*` rejected (`401`) | Verified in `test_voice_foundation.py` | `PASS` |
| Hindi/non-EN rejected by `SapiSpeakRequest` (`422`) | Verified (`language: Literal["en"]`) | `PASS` |
| Zero `.wav`/`.pcm` recordings persisted | Verified in `tmp_path` test | `PASS` |
| Bounded buffer overflow clears & zeroizes (`413`) | Verified | `PASS` |
| Zero external network calls / zero cloud / zero telemetry | Pure local CPU ONNX + local SAPI | `PASS` |
| Real microphone hardware live audio capture | Not activated in Stage 2 (architecture uses bounded in-memory capture; real live mic capture stream wiring deferred to Stage 3 STT integration) | `NOT TESTED` |
| Interactive GUI click check of new Voice drawer controls | Not driven interactively in this session | `NOT TESTED` |

---

## 7. Automated Test Suites

| Suite | Directory | Result | Warnings | Exit Code | Status |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `pytest -q` | `services/backend` | **`61 passed`**, `0 failed` (`10.31 s`) — incl. 8 new tests in [test_voice_foundation.py](file:///a:/Projects/Aura/services/backend/tests/test_voice_foundation.py) | `1` Starlette `httpx2` warning | `0` | `PASS` |
| `ruff check app tests` | `services/backend` | **All checks passed** | `0` | `0` | `PASS` |
| `npm test` (Vitest) | `apps/desktop` | **`12 passed`**, `0 failed` (`631 ms`) | Vite `__dirname` warning | `0` | `PASS` |
| `npx tsc --noEmit` | `apps/desktop` | **0 errors** | `0` | `0` | `PASS` |
| `npm run build` | `apps/desktop` | **Built in `312 ms`** (`vite v8.4.6`) | Vite `__dirname` warning | `0` | `PASS` |
| `cargo check` | `apps/desktop/src-tauri` | **0 errors, 0 warnings** (`2.59 s`) | `0` | `0` | `PASS` |
| `cargo test` | `apps/desktop/src-tauri` | **`16 passed`**, `0 failed` | `0` | `0` | `PASS` |

---

## 8. Known Limitations & Files Changed

- **Limitations:**
  - Live microphone hardware PCM streaming (via WASAPI/WebView `getUserMedia` or approved audio capture library) is intentionally deferred to Stage 3 alongside STT — Stage 2 delivers the safe bounded capture foundation, Silero VAD engine, device metadata discovery, consent check, Push-to-Talk state machine, and SAPI EN fallback.
  - Windows SAPI has **English voices only** (`David`, `Hazel`, `Zira`); Hindi TTS requires Stage 3/4 (`Kokoro-82M`).
  - `A:\Dev\voice-stage2\` holds the two downloaded wheels (~20.2 MB); safe to keep as offline cache or delete later.
- **Created:**
  - `services/backend/app/voice/{__init__.py,config.py,contracts.py,errors.py,privacy.py,device_manager.py,audio_capture.py,audio_output.py,vad_engine.py,manager.py}`
  - `services/backend/tests/test_voice_foundation.py`
  - `docs/PROMPT8_STAGE2_VOICE_FOUNDATION_REPORT.md`
- **Modified:**
  - `services/backend/pyproject.toml`, `services/backend/app/main.py`, `services/backend/app/server.py`
  - `shared/api_types.ts`, `apps/desktop/src/types/index.ts`, `apps/desktop/src/lib/ipc.ts`
  - `apps/desktop/src-tauri/src/main.rs`
  - `apps/desktop/src/windows/main/App.tsx`, `apps/desktop/src/windows/hud/hud.tsx`
  - `apps/desktop/src/lib/aura.test.tsx`
- **Git status:** `HEAD` remains `6e108f8`; **no Git commit created**.
