# Aura — Prompt 8 (Stage 3) Report: Offline Speech-to-Text (`whisper-base` INT8)

- **Date:** 2026-12-28
- **Project Root:** `A:\Projects\Aura`
- **Approved Option:** **Option 1** (`sherpa-onnx-whisper-base` INT8 via existing `sherpa-onnx==2.0.4` + WebView2 `getUserMedia` mic capture — **zero new Python, Rust, or npm dependencies**)
- **Git Commit Created:** **No** (`HEAD` remains `6e108f8`)
- **Out of Scope (Not Done):** No Kokoro TTS, no Wake Word / `openWakeWord`, no Android work, no cloud voice services, no extra models downloaded.

---

## 1. Selected Model, Verification & Storage

| Field | Value |
| :--- | :--- |
| **Archive** | `sherpa-onnx-whisper-base.tar.bz2` (`207,557,382 B` / `197.9 MB`) |
| **Source** | Official `https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-whisper-base.tar.bz2` |
| **Official SHA-256 (Verified)** | `911B2083EFD7C0DCA2AC3B358B75222660DC09FB716D64FBFC417BA6C99FF3DE` *(matched `k2-fsa/sherpa-onnx` release `checksum.txt` byte-for-byte)* |
| **License** | **MIT** (OpenAI Whisper weights) on top of **Apache-2.0** `sherpa-onnx==2.0.4` |
| **Download Temp Path** | `A:\Dev\voice-stage3\sherpa-onnx-whisper-base.tar.bz2` |
| **Installed Model Dir** | `A:\AuraModels\speech\stt\sherpa-onnx-whisper-base\` |
| **Active INT8 Files Used** | `base-encoder.int8.onnx` (`29,120,534 B`), `base-decoder.int8.onnx` (`130,672,026 B`), `base-tokens.txt` (`816,730 B`) — **`~153 MiB` total** |
| **Disk Remaining** | `A:` **`173.81 GB` free** · `C:` **`33.39 GB` free** |

**Why Option 1:** Only multilingual MIT model fitting comfortably alongside `qwen3:1.7b` (`~1.75 GB`) on a `15.34 GB` RAM laptop (`2.49–4.25 GB` free during sessions) with zero new dependencies.

---

## 2. Architecture & Privacy Changes

### Backend (`services/backend/app/voice/` — reuses existing `VoiceManager` & `SileroVadEngine`)
- [stt_config.py](file:///a:/Projects/Aura/services/backend/app/voice/stt_config.py): `SttConfig` (`language: "auto" | "en" | "hi"`, `task="transcribe"` — never auto-translates, `num_threads=2`, `max_audio_seconds=15`, `min_free_ram_gb=1.0`, `idle_unload_seconds=120`).
- [stt_models.py](file:///a:/Projects/Aura/services/backend/app/voice/stt_models.py): `discover_whisper_files()` (prefers INT8 ONNX) + read-only Windows `read_available_ram_gb()` OOM guard.
- [stt_engine.py](file:///a:/Projects/Aura/services/backend/app/voice/stt_engine.py): Lazy CPU-only `SherpaWhisperSttEngine` wrapping `sherpa_onnx.OfflineRecognizer.from_whisper` with RAM check, cancellation check, and `unload()`.
- [stt_session.py](file:///a:/Projects/Aura/services/backend/app/voice/stt_session.py): Bounded ephemeral mono PCM buffer (`max_seconds=15`, resets `speech_seen` and zeroizes on overflow/cancel/drain).
- [stt_pipeline.py](file:///a:/Projects/Aura/services/backend/app/voice/stt_pipeline.py): `SttPipeline` coordinating `Push-to-Talk → Silero VAD → Whisper Base INT8 → Transcription Preview` (skips model load on pure digital silence; never sends raw PCM to Ollama; never auto-executes tools).
- [main.py](file:///a:/Projects/Aura/services/backend/app/main.py) & [server.py](file:///a:/Projects/Aura/services/backend/app/server.py): Added 7 authenticated `/api/voice/stt/*` endpoints (`status`, `language`, `start`, `chunk`, `finish`, `clear`, `cancel`) and `stt_pipeline.shutdown()` on exit.
- [middleware.py](file:///a:/Projects/Aura/services/backend/app/core/middleware.py): Preserved global `64 KB` limit on `/api/chat` and all non-audio routes; allowed `256 KB` **strictly** on `/api/voice/stt/chunk` and `/api/voice/vad/process`.

### Desktop & Tauri Host
- [micCapture.ts](file:///a:/Projects/Aura/apps/desktop/src/lib/micCapture.ts): Ephemeral WebView2 `getUserMedia` + `ScriptProcessorNode` (CSP-safe, zero `blob:` URLs, zero extra packages) downsampling to `16 kHz` mono PCM chunks of `4,096` samples. Stops tracks & zeroes buffers immediately on Stop/Mute/disconnect.
- [main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs): Added 7 IPC commands (`aura_stt_status` / `aura_stt_cancel` shared Main/HUD; `set_language` / `start` / `chunk` / `finish` / `clear` Main-Window only).
- [App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx) & [hud.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/hud/hud.tsx): Updated existing **Voice** drawer with language selector (`Auto`/`EN`/`HI`), **Start Push-to-Talk** / **Stop Recording**, **Mute**, live status preview, editable **Final Transcription**, **Send to Aura Chat** (routes through existing `submitMessage()` → `POST /api/chat/stream`), and **Clear**. Updated `mapVoiceStateToCore()` for `transcribing`. Existing UI layout & color identity preserved.

---

## 3. Language Recognition & Performance Benchmark (Synthetic Audio Only — Zero User Recording)

CPU-only (`num_threads=2`, Ryzen 7 7730U), **`RAM_BEFORE=4.25 GB` → `RAM_AFTER=3.84 GB` free (`+0.41 GB` delta!)**:

| Test Sample | Duration | Inference Time | Lang | Exact Transcript | Honest Observation |
| :--- | :---: | :---: | :---: | :--- | :--- |
| Official `test_wavs/0.wav` (EN) | `6.625 s` | `2,669.0 ms` *(cold load)* | `en` | *"After early nightfall, the yellow lamps would light up here and there, the squalid quarter of the brothels."* | **Exact match** |
| Technical EN (SAPI WAV) | `6.385 s` | `1,190.8 ms` *(warm, ~5.4× RT)* | `en` | *"or a uses Python Fast API to a RIRUST and SQLite encryption on localhost."* | Strong on `Python`/`Fast API`/`SQLite`/`localhost`; misheard proper nouns (`Aura`, `Tauri Rust`) |
| Hinglish (`auto`, EN SAPI approximation) | `4.155 s` | `2,059.9 ms` | `en` | *"Namaste aura, Mara Privacy Status Check Carro"* | Phonetic Romanization captured; Hindi spellings imprecise (`mera`→`Mara`, `karo`→`Carro`) |
| Hinglish (`hi`, EN SAPI approximation) | `4.155 s` | `1,930.0 ms` | `hi` | *"Namaste aura, Mara Privacy Status Check Carro"* | Same phonetic accuracy *(note: EN SAPI voice is not a native Hindi speaker — real human Hindi/Hinglish test pending)* |

---

## 4. Automated Test Results & Regression Fixes

| Suite | Directory | Result | Warnings | Exit Code |
| :--- | :--- | :--- | :--- | :---: |
| `pytest -q` | `services/backend` | **`66 passed`**, `0 failed` (`13.27 s`) — incl. 5 new tests in [test_stt_pipeline.py](file:///a:/Projects/Aura/services/backend/tests/test_stt_pipeline.py) | `1` Starlette `httpx2` warning | `0` |
| `ruff check app tests` | `services/backend` | **All checks passed** | `0` | `0` |
| `npm test` (Vitest) | `apps/desktop` | **`12 passed`**, `0 failed` | Vite `__dirname` warning | `0` |
| `npx tsc --noEmit` | `apps/desktop` | **0 errors** | `0` | `0` |
| `npm run build` | `apps/desktop` | **Built in `393 ms`** (`vite v8.4.6`) | Vite `__dirname` warning | `0` |
| `cargo check` | `apps/desktop/src-tauri` | **0 errors, 0 warnings** (`2.39 s`) | `0` | `0` |
| `cargo test` | `apps/desktop/src-tauri` | **`16 passed`**, `0 failed` | `0` | `0` |

**Fixes applied during verification:**
1. Restored global `MAX_BODY_BYTES = 65_536` (keeping `256 KB` strictly on PCM chunk paths) after `test_oversized_payload_rejected` caught the widened cap (`422` vs `413`).
2. Cleared `_speech_seen = False` on `SttSession` overflow so no stale state survives buffer reset.
3. Removed `Query(default="auto")` in default parameter (`B008`) and wrapped import block in `stt_pipeline.py` (`I001`).

---

## 5. Security Verification & Known Limitations

- **Verified (`PASS`):** Mic muted by default; zero startup capture; zero `.wav`/`.pcm` persisted; unauthenticated `/api/voice/stt/*` returns `401`; low-RAM guard fails closed cleanly; bounded buffer overflow clears & zeros PCM; transcripts never auto-execute tools or bypass Prompt 6; zero external network requests; `SQLCipher` and Credential Manager untouched.
- **Not tested interactively (`NOT TESTED`):** Real human microphone Push-to-Talk speaking test (EN, native Hindi, native Hinglish) inside the live rebuilt Tauri WebView2 window.
- **Known limitations:**
  - `whisper-base` INT8 is **chunked/post-utterance** (not word-by-word live transducer partials).
  - Real Hinglish accuracy and proper-noun spelling (`Aura`, `Tauri`) are limited at `base` size; do not advertise flawless Hinglish recognition.
  - Existing `qwen3:1.7b` Hinglish generation caveat remains unchanged.
  - `base-encoder.onnx` / `base-decoder.onnx` (FP32) remain extracted alongside INT8 in `A:\AuraModels\speech\stt\sherpa-onnx-whisper-base\`; harmless disk usage (`~278 MB`) and unused by `discover_whisper_files()`.

---

## 6. Files Created / Modified
- **Created:** `services/backend/app/voice/{stt_config.py,stt_models.py,stt_engine.py,stt_session.py,stt_pipeline.py}`, `services/backend/tests/test_stt_pipeline.py`, `apps/desktop/src/lib/micCapture.ts`, `docs/PROMPT8_STAGE3_STT_IMPLEMENTATION_REPORT.md`
- **Modified:** `services/backend/app/voice/__init__.py`, `services/backend/app/core/middleware.py`, `services/backend/app/main.py`, `services/backend/app/server.py`, `shared/api_types.ts`, `apps/desktop/src/types/index.ts`, `apps/desktop/src/lib/ipc.ts`, `apps/desktop/src-tauri/src/main.rs`, `apps/desktop/src/windows/main/App.tsx`, `apps/desktop/src/windows/hud/hud.tsx`, `apps/desktop/src/lib/aura.test.tsx`
- **Git status:** `HEAD` remains `6e108f8`; **no Git commit created**.
