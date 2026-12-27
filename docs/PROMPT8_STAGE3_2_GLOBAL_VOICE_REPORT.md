# Aura — Prompt 8 (Stage 3.2) Report: Global Voice Input Integration

- **Date:** 2026-12-28
- **Project Root:** `A:\Projects\Aura`
- **Status:** Complete & Verified — **stopped after Stage 3.2** (awaiting user review before Stage 4 Offline TTS audit)
- **Git Commit Created:** **No** (`HEAD` remains `6e108f8`)
- **New Downloads / Dependencies:** **None (`0` packages, `0` models)**

---

## 1. Summary of Changes

Global Push-to-Talk voice input is now accessible across **all three entry points** (Main Chat, Voice Drawer, Floating HUD) while reusing **one** shared capture module (`micCapture.ts`), **one** `SttPipeline`, and **one** `VoiceManager` — with zero duplicate engines or microphone sessions:

1. **Main Chat ([App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx), [main.css](file:///a:/Projects/Aura/apps/desktop/src/windows/main/main.css)):**
   - Replaced the old visual-only mic toggle beside the chat input with the **real Push-to-Talk microphone button** (`disabled` while offline or transcribing; blocked from starting a duplicate capture if already active).
   - Added compact inline **`.ptt-inline-bar`** right above the command capsule showing `STT` state (`LISTENING`, `SPEECH_DETECTED`, `TRANSCRIBING`), live status preview, **Stop & Transcribe**, and **Cancel**.
   - Transcribed text populates the **editable chat input (`draft`)** so the user reviews/edits before pressing **Enter / Transmit** (never auto-sends without consent; routes through existing `submitMessage()` → `/api/chat/stream`).
2. **Floating HUD ([hud.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/hud/hud.tsx)):**
   - Added real **MIC / STOP** Push-to-Talk button reusing `startMicCapture` + `auraClient`, alongside **MUTE**, **END** (stop & release), and **MAIN**.
   - Displays honest states: `muted`, `listening`, `speech_detected`, `transcribing`, `completed`, `error`.
   - Transcribed text populates the HUD quick input box (never auto-sends).
   - HUD remains strictly **approval-free** (zero Tier 2/3 approval buttons or settings/language mutation access).
3. **Voice Drawer ([App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx)):**
   - Retained as the central configuration hub: input device selector, language selector (`Auto`/`EN`/`HI`), OS mic consent, Whisper Base readiness, Silero VAD readiness, SAPI EN fallback status (`Stage 4 pending`), and wake-word status (`OFF — Stage 6 opt-in`).
4. **Tauri IPC ([main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs)):**
   - Scoped `aura_stt_start`, `aura_stt_chunk`, and `aura_stt_finish` to `ensure_hud_or_main()` so HUD can trigger explicit Push-to-Talk.
   - Kept `aura_stt_set_language`, `aura_voice_select_input`, `aura_voice_sapi_speak`, and **all** Tier 2/3 approval commands strictly `ensure_main_window()`.

---

## 2. Automated Verification Results (All Exit `0`)

| Suite | Directory | Result | Warnings | Exit Code |
| :--- | :--- | :--- | :--- | :---: |
| `pytest -q` | `services/backend` | **`66 passed`**, `0 failed` (`16.66 s`) | `1` Starlette `httpx2` warning | `0` |
| `ruff check app tests` | `services/backend` | **All checks passed** | `0` | `0` |
| `npm test` (Vitest) | `apps/desktop` | **`13 passed`**, `0 failed` (`655 ms`) | Vite `__dirname` warning | `0` |
| `npx tsc --noEmit` | `apps/desktop` | **0 errors** | `0` | `0` |
| `npm run build` | `apps/desktop` | **Built in `338 ms`** *(shared `micCapture` chunk between Main & HUD)* | Vite `__dirname` warning | `0` |
| `cargo check` | `apps/desktop/src-tauri` | **0 errors, 0 warnings** | `0` | `0` |
| `cargo test` | `apps/desktop/src-tauri` | **`17 passed`**, `0 failed` (incl. `hud_cannot_access_voice_settings_or_language_mutation`) | `0` | `0` |

---

## 3. Manual / Live Mic Notes & Known Limitations

- **Interactive physical microphone speaking across all 3 live WebView2 surfaces (Main Chat, Voice Drawer, HUD):** **`NOT TESTED`** (requires human speech & visual check inside a rebuilt `npm run tauri dev` session).
- **Cross-window guard note:** Each window guards against duplicate in-window `getUserMedia` handles (`micHandleRef` / `micRef`), and backend `SttPipeline.start_ptt()` stops/resets prior state before opening a new session.
- **No regressions:** SQLCipher, Credential Manager, Ollama `qwen3:1.7b`, Prompt 6 approvals, and Stage 3 STT remain intact.

---

## 4. Files Changed
- **Modified:** `apps/desktop/src-tauri/src/main.rs`, `apps/desktop/src/windows/main/App.tsx`, `apps/desktop/src/windows/main/main.css`, `apps/desktop/src/windows/hud/hud.tsx`, `apps/desktop/src/lib/aura.test.tsx`
- **Created:** `docs/PROMPT8_STAGE3_2_GLOBAL_VOICE_REPORT.md`
- **Git status:** `HEAD` remains `6e108f8`; **no Git commit created**.

---

## 5. Next Stage (Awaiting Explicit User Approval)
- **Stage 4 — Offline Text-to-Speech Audit & Proposal:** Evaluate `Kokoro-82M` ONNX (EN + Hindi voices, **⚠ `espeak-ng` GPL-3.0 G2P caveat**), `sherpa-onnx` TTS models, and Windows SAPI fallback — **do not install until approved**.
