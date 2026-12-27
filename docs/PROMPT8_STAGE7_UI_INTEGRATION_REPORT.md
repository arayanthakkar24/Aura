# Aura — Prompt 8 Stage 7 Report: Complete Aura Voice UI & HUD

- **Date:** 2026-12-28
- **Status:** Complete & Build-Verified (existing dark navy/obsidian/cyan/indigo theme preserved — zero redesign)
- **Git Commit:** None (`HEAD` remains `6e108f8`)

## 1. Main Window ([App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx))
- Global Push-to-Talk microphone button beside chat input + inline `.ptt-inline-bar` (`LISTENING`, `SPEECH_DETECTED`, `TRANSCRIBING`, **Stop & Transcribe**, **Cancel**).
- Transcribed text populates editable `draft` (never auto-sends without consent).
- Complete **Voice Drawer** central hub:
  - Mic device selector (metadata only), STT language (`Auto`/`EN`/`HI`), OS mic consent, model readiness (`Whisper Base INT8`, `Silero VAD`).
  - **Offline TTS panel:** engine selector (`Auto` / `SAPI EN` / `Kokoro`), voice selector, **Speed** (`0.5–2.0×`), **Volume** (`0–100%`), **Auto-Speak toggle** (`OFF` by default), **Play Test**, **Interrupt / Stop**.
  - **Optional Wake Word panel:** explicit opt-in **Enable / Disable** (disabled when model missing; `OFF` by default).
- **Keyboard accessibility:** `Escape` closes active drawer cleanly.

## 2. Floating HUD ([hud.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/hud/hud.tsx))
- Supports all 8 states via `mapVoiceStateToCore()`: `idle`, `muted`, `listening`, `speech_detected`, `transcribing`, `thinking`, `speaking`, `error`.
- Controls: **MIC / STOP**, **MUTE**, **END** (stops STT + TTS + voice), **MAIN**.
- Zero Tier 2/3 approval buttons, zero settings/language/TTS/wake-word mutation permissions (`ensure_main_window` enforced in [main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs)).

## 3. Verification
- Vitest `npm test`: **`14 passed`**, `0 failed` (covers all 8 HUD state mappings, all voice/TTS/wake-word IPC calls, approval-free HUD).
- `npx tsc --noEmit`: `0` errors; `npm run build`: built in **`244 ms`**.
- `cargo check`: `0` errors/warnings; `cargo test`: **`17 passed`**.
- Visual WebView2 inspection: **`NOT TESTED`** (ready for user manual launch via `npm run tauri dev`).
