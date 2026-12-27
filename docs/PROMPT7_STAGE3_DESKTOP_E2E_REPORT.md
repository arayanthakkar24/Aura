# Aura — Prompt 7 (Stage 3) Report: Real Desktop E2E & Reliability Verification

- **Date:** 2026-12-28
- **Project Root:** `A:\Projects\Aura`
- **Status Legend:** `PASS` (executed & verified) · `FAIL` (executed & failed) · `BLOCKED` (prevented by constraint/dependency) · `NOT TESTED` (requires manual interactive GUI/visual verification)
- **Git Commit Created:** **No** (`HEAD` remains `6e108f8`)
- **Related Docs:** [PROMPT7_STAGE1_OLLAMA_INSTALLATION_REPORT.md](PROMPT7_STAGE1_OLLAMA_INSTALLATION_REPORT.md) · [PROMPT7_STAGE2_OLLAMA_INTEGRATION_REPORT.md](PROMPT7_STAGE2_OLLAMA_INTEGRATION_REPORT.md)

---

## 1. Environment & Network Verification

| Check | Result | Status |
| :--- | :--- | :---: |
| Ollama installation & client version | Installed at `%LOCALAPPDATA%\Programs\Ollama\ollama.exe` (`0.40.26`) | `PASS` |
| User env `OLLAMA_MODELS` | `A:\AuraModels\ollama` | `PASS` |
| User env `OLLAMA_HOST` | `127.0.0.1:11434` | `PASS` |
| User env `OLLAMA_KEEP_ALIVE` | `5m` | `PASS` |
| User env `OLLAMA_NO_CLOUD` | `1` | `PASS` |
| Current IDE shell inherited env vars | Empty (`PROC_OLLAMA_*` unset because shell started prior to Stage 1) — restart terminal/IDE/Explorer before launching Aura Desktop | `BLOCKED` *(needs user restart)* |
| Only `qwen3:1.7b` installed on disk | 1 manifest: `A:\AuraModels\ollama\manifests\registry.ollama.ai\library\qwen3\1.7b` (`1,296.33 MB`); `C:\Users\araya\.ollama\models\blobs` = `0 B` | `PASS` |
| Loopback-only listeners | Existing `app.server` processes listen strictly on `127.0.0.1` (`51581, 53426, 60968, 62842, 64727`). Temp E2E Ollama bound strictly to `127.0.0.1:11434` | `PASS` |
| External network connections | `ExternalConnCount=0` across all matching `ollama*` / `aura*` / `app.server` processes | `PASS` |
| Leftover Stage 3 E2E processes | `LeftoverE2EProcs=0`, `OllamaPort11434Listen=False` | `PASS` |

*(Operational note: 5 pre-existing `python.exe -m app.server` venv/child pairs — 10 processes started `01:09–01:26 AM` before Stage 3 — were observed and intentionally **not** terminated per the safety rule against stopping unrelated processes.)*

---

## 2. Real Desktop GUI Application Verification

| Check | Result | Status |
| :--- | :--- | :---: |
| Existing debug binary status | `A:\Dev\AuraBuild\target\debug\aura-desktop.exe` exists (`12.38 MB`, built `01:25:11`, **prior** to Stage 2 edits). Fresh `vite build` (`dist/`) and `cargo check` are up to date; `tauri dev` / binary rebuild was not launched interactively in this headless verification session | `NOT TESTED` |
| Main Window opens & renders live WebView2 | Not interactively launched/inspected visually by mouse/screen capture in this session | `NOT TESTED` |
| Floating HUD opens & positions properly | SSR markup + Rust `ensure_main_window()` guards tested (`PASS`), live WebView2 visual check not executed | `NOT TESTED` |
| Live UI `Stop` button click inside WebView2 | Backend `/api/chat/cancel` and Tauri IPC `aura_cancel_chat` verified (`PASS`); physical UI click not executed | `NOT TESTED` |
| Live UI badge updates (`Ollama Connected` → `Model Loaded` → `Generating`) | Unit-tested in Vitest (`formatProviderBadge`, `PASS`) and backend `/api/status` verified live (`PASS`); visual WebView2 rendering not executed | `NOT TESTED` |

*(Recommendation for user manual check: open a **fresh** PowerShell terminal so `OLLAMA_MODELS`/`OLLAMA_HOST`/`OLLAMA_NO_CLOUD` are inherited, start Ollama, run `npm run tauri dev` inside `apps/desktop`, and visually confirm Main Window + HUD + Stop button + status pill.)*

---

## 3. Real Ollama Chat, Streaming & Cancellation E2E (Disposable DB, Live Loopback TCP)

Executed against real `app.server` (`127.0.0.1:47931–47934`) + real Ollama `0.40.26` (`127.0.0.1:11434`, `qwen3:1.7b`, CPU-first `num_gpu=0`, `num_ctx=4096`, `think=false`, `keep_alive=5m`) using a disposable encrypted SQLCipher DB (`A:\AuraData\aura.db` untouched):

| Test | Observed Output | Status |
| :--- | :--- | :---: |
| Initial provider status (`/api/status`) | `provider=ollama`, `provider_state=ollama_connected`, `model_name=qwen3:1.7b` | `PASS` |
| English streaming turn 1 | `chunks=6`, `wall=2.57s`, `reply='Yes, I am Aura.'` | `PASS` |
| Post-load provider status | `provider_state=model_loaded`, `model_loaded=True` | `PASS` |
| Consecutive English turn 2 (multi-turn context) | `reply='I confirmed your name is Aura.'` | `PASS` |
| Hindi / Hinglish streaming turn | `reply='Namaste! Ek line mein batao: Aapka sab kuch bhi kara, jaise ki sab kuch bhi kara, jaise ki sab kuch bhi kara.'` *(mechanics passed; **quality poor/repetitive** at `1.7B`)* | `PASS` *(with quality caveat)* |
| Mid-generation cancel (`/api/chat/cancel`) | `tokens_before_stop=1`, `cancelled` emitted, no `done`, `GET /api/conversations/e2e-conv-cancel/messages` → `404` (zero orphan/partial DB records), `post_state=model_loaded` (not stuck in `generating`) | `PASS` |
| Encrypted persistence across backend restart | Restarted `app.server` on port `47932` with same disposable DB & key → `msgs_conv1=4` intact, non-plaintext header | `PASS` |

---

## 4. Provider Failure, Fallback & Recovery Tests

Using **only** our own spawned temp `ollama serve` process (never touching any external process):

| Scenario | Observed Result | Status |
| :--- | :--- | :---: |
| `auto` mode with Ollama offline | `provider=mock`, `provider_state=offline`, `fallback_active=True` (honest fallback, never claims Ollama active) | `PASS` |
| Explicit `ollama` mode with Ollama offline | `provider=ollama`, `provider_state=offline`, `fallback_active=False` | `PASS` |
| Restore Ollama & re-check `/api/status` | Same backend recovered automatically: `provider=ollama`, `provider_state=ollama_connected` | `PASS` |
| UI `Offline · Mock Fallback` pill rendering | Verified via Vitest `formatProviderBadge()` (`PASS`); live WebView2 screenshot not executed | `PASS` *(unit)* / `NOT TESTED` *(GUI)* |

---

## 5. Security & Approval Regression Tests (Live TCP Backend)

| Check | Observed Result | Status |
| :--- | :--- | :---: |
| Tier 0 safe tool (`aura.get_status`) | `200`, `status=executed` | `PASS` |
| Tier 1 allowlisted read (`aura.read_sandbox_file`) | `200`, returned sandbox file contents | `PASS` |
| Tier 2 write (`aura.create_sandbox_file`) | `pending_approval`, file not created until Main Window approval | `PASS` |
| HUD approval attempt (`surface="hud"`) | `403` rejected | `PASS` |
| Action hash mismatch | `400` rejected | `PASS` |
| Valid Main Window approval | `200`, `executed`, file created strictly in sandbox | `PASS` |
| Replayed approval ticket | `400` rejected | `PASS` |
| Tier 3 blocked (`aura.delete_system_data`) | `200`, `status=blocked` | `PASS` |
| Unknown / shell tool (`cmd.exe`) | `200`, `status=blocked` | `PASS` |
| Model tool calls never auto-execute | Verified in `test_ollama_provider.py` + Stage 2 live probe | `PASS` |
| Audit events & secret redaction | `21` audit events recorded; zero tokens, DB keys, or canary file content leaked | `PASS` |

---

## 6. Database & Privacy Verification

| Check | Observed Result | Status |
| :--- | :--- | :---: |
| Windows Credential Manager target `Aura/DatabaseKey/v1` | `AuraDatabaseKeyTargetPresent=True` (secret value never read/printed) | `PASS` |
| Live `A:\AuraData\aura.db` (`4,096 B`) header | `AuraDbStartsWithPlaintextSQLite=False` | `PASS` |
| Live `A:\AuraData\aura.db-wal` (`984,712 B`) header | `AuraWalStartsWithPlaintextSQLite=False` | `PASS` |
| Stray plaintext `.db`/`.sqlite`/`.key`/`.pem`/`.env` in repo | `StrayDbOrKeyFilesInRepo=0` | `PASS` |
| Telemetry / cloud requests | `ExternalConnCount=0`, `cloud_enabled=false`, `telemetry_enabled=false`, `OLLAMA_NO_CLOUD=1` | `PASS` |

---

## 7. Automated Check Suites

| Suite | Directory | Result | Warnings | Exit Code | Status |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `pytest -q` | `services/backend` | **`53 passed`**, `0 failed` (`8.74 s`) | `1` Starlette `httpx2` deprecation warning | `0` | `PASS` |
| `ruff check app tests` | `services/backend` | **All checks passed** | `0` | `0` | `PASS` |
| `npm test` (Vitest) | `apps/desktop` | **`10 passed`**, `0 failed` (`446 ms`) | Vite `__dirname` future warning | `0` | `PASS` |
| `npx tsc --noEmit` | `apps/desktop` | **0 errors** | `0` | `0` | `PASS` |
| `npm run build` | `apps/desktop` | **Built in `247 ms`** (`vite v8.4.6`) | Vite `__dirname` future warning | `0` | `PASS` |
| `cargo check` | `apps/desktop/src-tauri` | **0 errors, 0 warnings** (`0.95 s`) | `0` | `0` | `PASS` |
| `cargo test` | `apps/desktop/src-tauri` | **`16 passed`**, `0 failed` | `0` | `0` | `PASS` |

---

## 8. Bugs Found & Fixes Applied

- **Confirmed code bugs found in Stage 3:** **None** (all backend, Rust, frontend, security, streaming, cancel, fallback, and encrypted persistence checks passed).
- **Files changed during Stage 3:** Only this report (`docs/PROMPT7_STAGE3_DESKTOP_E2E_REPORT.md`) was created. Zero source code, config, dependency, or database files modified.

---

## 9. Known Limitations & Follow-Up Items

1. **Manual Desktop GUI check still recommended:** Live WebView2 rendering, visual HUD positioning, and clicking the **Stop** button inside the rebuilt Tauri window were **not** driven interactively (`NOT TESTED`) and `target\debug\aura-desktop.exe` predates Stage 2 edits (`01:25:11`). Run from a fresh terminal so the new user env vars are inherited.
2. **Hinglish fluency at `1.7B`:** `qwen3:1.7b` (`think=false`) loops/echoes Hinglish phrasing poorly compared to crisp English responses.
3. **Stale `app.server` processes:** 5 older `python.exe -m app.server` pairs (`01:09–01:26 AM`, loopback only) remain running untouched.
4. **No Git commit created:** `HEAD` remains `6e108f8`. No additional models, voice packages, or Android work started.
