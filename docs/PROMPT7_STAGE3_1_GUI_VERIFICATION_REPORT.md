# Aura — Prompt 7 (Stage 3.1) Report: Fresh Desktop Launch & GUI Verification

- **Date:** 2026-12-28
- **Project Root:** `A:\Projects\Aura`
- **Status Legend:** `PASS` (executed & verified) · `FAIL` (executed & failed) · `BLOCKED` (environment constraint) · `NOT TESTED` (requires explicit human visual/interactive confirmation)
- **Git Commit Created:** **No** (`HEAD` remains `6e108f8`)

---

## 1. Environment & Process Safety (Steps 1–2)

| Check | Result | Status |
| :--- | :--- | :---: |
| User-scoped `OLLAMA_MODELS` | `A:\AuraModels\ollama` | `PASS` |
| User-scoped `OLLAMA_HOST` | `127.0.0.1:11434` | `PASS` |
| User-scoped `OLLAMA_KEEP_ALIVE` | `5m` | `PASS` |
| User-scoped `OLLAMA_NO_CLOUD` | `1` | `PASS` |
| Pre-existing IDE shell inheritance | Unset in current pre-existing shell (`PROC_OLLAMA_*` empty); restart terminal/Explorer for manual launches | `BLOCKED` *(needs fresh terminal)* |
| Process tree safety | Identified 5 pre-existing orphaned `python.exe -m app.server` pairs (`01:09–01:26 AM`, parents exited, loopback ports `51581, 53426, 62842, 60968, 64727`). **None were terminated.** | `PASS` |
| Port conflict check (`11434`, `5173`) | Both ports `FREE` prior to launch | `PASS` |
| Ollama GPU discovery log note | Ollama `0.40.26` logged: `dropping integrated GPU; to enable, set OLLAMA_IGPU_ENABLE=1` (Vulkan saw AMD Radeon Graphics), running CPU-only (`15.3 GiB` total, `3.6–4.3 GiB` free, `default_num_ctx=4096`) | `PASS` |

---

## 2. Fresh Desktop Build & Launch (Step 3)

| Component | Observed Result | Status |
| :--- | :--- | :---: |
| Session Ollama daemon | Started with explicit user-scoped env vars; listening strictly on `127.0.0.1:11434` | `PASS` |
| Vite dev server | `vite v8.4.6` ready in `183 ms` on `http://127.0.0.1:5173/` (`__dirname` future warning only) | `PASS` |
| Fresh Rust / Tauri build | Compiled `aura-desktop v0.1.0` (`7.36 s`, `0` errors/warnings) with Stage 2 streaming/cancel code | `PASS` |
| Running desktop & sidecar | `aura-desktop.exe` (`PID 5744`) spawned child backend `python.exe` (`PID 15924 → 22268`); existing `A:\AuraData\aura.db` untouched/preserved | `PASS` |

*(Note: First `tauri dev` attempt failed because `A:\Dev\cargo\bin` was not on the pre-existing shell `PATH`; prepending `A:\Dev\cargo\bin` resolved it immediately without modifying system environment variables.)*

---

## 3. Manual GUI Verification Checklist (Step 4)

Because the user replied `"okay"` without item-by-item visual confirmation, all human-observed visual checks remain honestly marked **`NOT TESTED`** until the user reports pass/fail notes from the open desktop window:

| # | Check | Status | Notes |
| :---: | :--- | :---: | :--- |
| 1 | Main Window opens cleanly | `NOT TESTED` | Process running (`PID 5744`); awaiting visual confirmation |
| 2 | Floating HUD opens & positions properly | `NOT TESTED` | Awaiting visual confirmation |
| 3 | `Ollama Connected · qwen3:1.7b` badge appears | `NOT TESTED` | Backend verified `ollama_connected`; awaiting visual confirmation |
| 4 | `Model Loaded · qwen3:1.7b` badge appears after first reply | `NOT TESTED` | Backend verified `model_loaded`; awaiting visual confirmation |
| 5 | Simple English message | `NOT TESTED` | Awaiting user chat test |
| 6 | Hindi / Hinglish message | `NOT TESTED` | Awaiting user chat test (`1.7B` quality caveat applies) |
| 7 | Streaming tokens appear progressively | `NOT TESTED` | Awaiting visual observation |
| 8 | `Stop` button cancels active response | `NOT TESTED` | Awaiting live UI click |
| 9 | Cancelled response not saved partially | `NOT TESTED` | Backend verified zero partials in Stage 3; awaiting UI check |
| 10 | Main Window remains responsive | `NOT TESTED` | Awaiting user interaction check |
| 11 | Existing conversation history visible | `NOT TESTED` | Awaiting History drawer check |

---

## 4. Provider Fallback & Recovery Verification (Step 5 — User Approved)

Executed by stopping **only** our own test-session Ollama daemon (`task-776`, `PID 6120`) — zero unrelated processes touched:

| Scenario | Observed Result | Status |
| :--- | :--- | :---: |
| Port `11434` closed after stop | `Port11434BusyAfterStop=False` | `PASS` |
| `auto` mode with Ollama offline (disposable DB) | `provider=mock`, `provider_state=offline`, `fallback_active=True` (`Offline · Mock Fallback`) | `PASS` |
| Explicit `ollama` mode with Ollama offline (disposable DB) | `provider=ollama`, `provider_state=offline`, `fallback_active=False` | `PASS` |
| Restart session Ollama daemon (`task-795`) | Listening on `127.0.0.1:11434`; `/api/tags` returns `qwen3:1.7b` | `PASS` |

---

## 5. Files Changed & Scope Confirmation

- **Created:** `docs/PROMPT7_STAGE3_1_GUI_VERIFICATION_REPORT.md` only.
- **Modified:** Zero source code, config, dependency, or database files changed.
- **Bugs found:** None.
- **Git commit:** None (`HEAD` remains `6e108f8`).
- **Safety:** Zero installations, downloads, extra models, voice packages, cloud APIs, telemetry, or Android work.
