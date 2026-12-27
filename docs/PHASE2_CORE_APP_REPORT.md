# Aura — Phase 2 Core Application Report

- **Date:** 2026-12-28 (Local time, IST / UTC+05:30)
- **Workspace:** `A:\Projects\Aura`
- **Status:** **Phase 2 Complete & Verified** — waiting for user review and **`D-1` database encryption decision**.
- **Out-of-Scope Confirmation:** No Ollama, no AI models, no STT/TTS, no Android app, no cloud APIs, no paid services, no shell execution, no Prompt 6/7/8 started, and **no new Git commit created**.

---

## 1. Implemented Features

1. **Main Chat Window (`apps/desktop/src/windows/main/`)**
   - Midnight navy / charcoal desktop UI with subtle cyan (`#38bdf8`) and indigo (`#6366f1`) accents, clean system typography, responsive grid, lightweight pulse animation, and zero external icon/font/UI dependencies.
   - **Sidebar:** Original SVG Aura orb logo, **New Chat**, **Search Conversations**, **Recent Conversations** (with message counts), **Privacy & Security** status card, and **Settings** toggle.
   - **Header:** Backend readiness pill, **Local Mode · mock** badge, **Toggle HUD** button, and **Settings** button.
   - **Chat Area:** Welcome screen (*"Hello, I'm Aura."* + starter prompt chips), distinct user/assistant bubbles, Enter to send / Shift+Enter for newline, loading/thinking indicator, clear error banner, auto-scroll.
   - **Read-Only Settings View:** Displays runtime security defaults (`provider`, `127.0.0.1 loopback only`, `auth required`, `cloud disabled`, `telemetry disabled`, `shell execution disabled`, `persistence_mode`, planned `A:\AuraData` path) and the **D-1 encryption pending notice**.
2. **Floating Aura Orb / HUD Window (`apps/desktop/src/windows/hud/`)**
   - Frameless, transparent, always-on-top compact window (`270×260`, `skipTaskbar: true`, `visible: true` on launch).
   - Circular glowing Aura orb with `idle`, `thinking`, `responding`, and `error` visual states.
   - Clicking the orb opens/focuses the Main Chat Window; compact quick-input form sends to `aura_hud_chat` and displays a truncated response preview card.
3. **Python FastAPI Backend (`services/backend/`)**
   - Application factory `create_app()` requiring a strong session token (`>= 32` chars; fails closed if missing/weak).
   - Endpoints: `GET /health` (minimal `{"status":"ok"}`), `GET /api/status`, `GET /api/settings`, `GET /api/conversations`, `POST /api/conversations`, `GET /api/conversations/search?q=`, `GET /api/conversations/{id}/messages`, `POST /api/chat`.
   - Security middleware (`app/core/middleware.py`): `Host` validation (DNS-rebinding defense), `Origin` validation (CSRF defense), constant-time Bearer auth (`hmac.compare_digest`), 64 KB body limit (`413`), sliding-window rate limiter (`429`), security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`), disabled `/docs`/`/redoc`/`/openapi.json`, zero unrestricted CORS, safe generic 500 error handler.
   - Sidecar entry (`app/server.py`): enforces `--host` in `{"127.0.0.1", "::1"}`, reads the ephemeral session bearer token strictly from **`stdin`**, disables `access_log` and `server_header`.
4. **Tauri 2 Rust Host & Secure Auth Bridge (`apps/desktop/src-tauri/src/`)**
   - Generates a **32-byte (256-bit) OS CSPRNG bearer token** via Windows **`BCryptGenRandom`** (`bcrypt.lib`, zero extra crates).
   - Picks an available `127.0.0.1:0` loopback port and spawns `services/backend/.venv/Scripts/python.exe -m app.server --host 127.0.0.1 --port <port>` with `CREATE_NO_WINDOW`.
   - Delivers `{token}\n` exclusively through an **anonymous `stdin` pipe**, flushes, and immediately closes the pipe. Never passes token via CLI args, env vars, `.env`, logs, or frontend JS.
   - Bounded startup health check (max 12 s) and clean child termination on `RunEvent::Exit`.
   - Pure-Rust loopback HTTP/1.1 client (`backend_client.rs`) with 10 s I/O timeouts, 2 MB response cap, strict path-segment validation, and query encoding.
   - **Window-surface enforcement in Rust:** `main`-only commands (`aura_chat`, `aura_list_conversations`, `aura_create_conversation`, `aura_get_messages`, `aura_search_conversations`, `aura_get_settings`, `aura_toggle_hud`) reject calls from `hud`; `aura_hud_chat` forces `surface: "hud"` and is restricted to `hud`. Neither backend port nor token is returned to the UI.
5. **Mock AI Provider (`services/backend/app/providers/mock.py`)**
   - Offline deterministic `MockProvider` behind `BaseLLMProvider` ABC (e.g., `"Hello Aura"` → `"Hello! I'm Aura, your local personal assistant. How can I help you?"`). Zero external calls, API keys, or models.
6. **SQLite Foundation & Decision `D-1` (`services/backend/app/db/`)**
   - Implemented `schema.py` with `WAL` mode, `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, versioned `schema_migrations` (`v1`), FTS5 virtual tables (`messages_fts`, `memories_fts`) + sync triggers, and all 8 tables (`conversations`, `messages`, `memories`, `tool_proposals`, `approval_tickets`, `audit_events`, `paired_devices`, `settings`).
   - Implemented `repository.py` with `ConversationRepository` ABC, **`InMemoryConversationRepository`** (active runtime default), and **`SQLiteConversationRepository`** (verified on disposable temp-dir test databases only).

---

## 2. Decision `D-1` — Database Encryption Trade-Off (Awaiting Approval)

Because `D-1` is **still unresolved**, live conversations are **NOT** persisted to `A:\AuraData\aura.db` yet (`persistence_mode: "ephemeral-memory"`, `encryption_decision: "pending-D1"`).

| Option | Pros | Cons / Trade-offs |
| :--- | :--- | :--- |
| **Option 1: SQLCipher (AES-256) + key in Windows Credential Manager (DPAPI)** | Transparent page-level encryption even if `A:\` lacks BitLocker; strong protection against offline disk theft. | Requires a Windows `sqlcipher` Python wheel / native build (extra dependency & upgrade burden); slight performance overhead. |
| **Option 2: Standard SQLite + Windows OS/profile protection (NTFS ACLs / BitLocker if enabled)** | Zero extra native dependency (uses Python 3.11 stdlib `sqlite3`); easiest upgrades and tooling inspection. | Plaintext `.db` file on disk if BitLocker is unavailable/off (note: Windows 11 Home Single Language may not expose full BitLocker for secondary partition `A:\`). |

*Note: Please approve Option 1 or Option 2 before Aura switches from `InMemoryConversationRepository` to `A:\AuraData\aura.db`.*

---

## 3. Files Created & Modified

### Created
- `services/backend/app/core/middleware.py`
- `services/backend/app/providers/mock.py`
- `services/backend/app/db/repository.py`
- `services/backend/app/server.py`
- `services/backend/tests/test_api_security.py`
- `services/backend/tests/test_sqlite_foundation.py`
- `apps/desktop/src-tauri/src/backend_client.rs`
- `apps/desktop/src/types/index.ts`
- `apps/desktop/src/lib/ipc.ts`
- `apps/desktop/src/lib/chatState.ts`
- `apps/desktop/src/components/AuraLogo.tsx`
- `apps/desktop/src/windows/main/main.css`
- `apps/desktop/src/windows/hud/hud.css`
- `apps/desktop/src/vite-env.d.ts`
- `apps/desktop/src/lib/aura.test.tsx`
- `docs/PHASE2_CORE_APP_REPORT.md`

### Modified
- `shared/contracts.json`, `shared/api_types.ts` (added `MessageRole`, `SystemStatusResponse`, `ConversationSummary`, `CreateConversationRequest`, `MessageRecord`, `ConversationListResponse`, `ConversationHistoryResponse`, `SettingsSummaryResponse`)
- `services/backend/app/api/schemas.py`
- `services/backend/app/core/auth.py`
- `services/backend/app/db/schema.py`
- `services/backend/app/main.py`
- `apps/desktop/src-tauri/src/main.rs`
- `apps/desktop/src-tauri/tauri.conf.json` (`hud` set `visible: true`, `270×260`, `skipTaskbar: true`)
- `apps/desktop/src/windows/main/App.tsx`
- `apps/desktop/src/windows/hud/hud.tsx` (added SSR `document` guard for Vitest)
- `README.md`, `docs/IMPLEMENTATION_PLAN.md`

*Dependencies unchanged:* `package.json`, `package-lock.json`, `Cargo.toml`, `Cargo.lock`, and `pyproject.toml` were **not** modified; zero new packages were installed. Existing Phase 1 untracked files (`package-lock.json`, `Cargo.lock`, `icons/icon.ico`, `PHASE1_SETUP_REPORT.md`) were preserved intact.

---

## 4. Capability Separation & Security Summary

- `apps/desktop/src-tauri/capabilities/main.json` & `hud.json` remain strictly `["core:default"]` — zero `shell:*`, `fs:*`, `dialog:*`, or `http:*` plugin grants.
- Every custom `#[tauri::command]` enforces `window.label()` checks directly in Rust (`hud` cannot read conversations, search history, inspect settings, toggle itself, or spoof `surface: "main"`).
- CSP in `tauri.conf.json` remains `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'`.
- Backend refuses to start without a `>= 32`-char session token and rejects missing/invalid bearer tokens (`401`), foreign `Host`/`Origin` (`403`), payloads `> 64 KB` (`413`), and excess requests (`429`).

---

## 5. Automated Test & Build Results (Actual Exit Codes)

| Check | Command | Result | Exit Code |
| :--- | :--- | :--- | :---: |
| **Backend unit/security/SQLite tests** | `services/backend/.venv/Scripts/pytest.exe -v` | **`19 passed`**, 1 Starlette `httpx2` deprecation warning (`1.09s`) | **`0`** |
| **Backend lint** | `services/backend/.venv/Scripts/ruff.exe check app tests` | **`All checks passed!`** | **`0`** |
| **Frontend tests** | `apps/desktop`: `npm test` (`vitest run`) | **`5 passed`** (`17ms`, SSR render + IPC client + helpers) | **`0`** |
| **TypeScript check** | `apps/desktop`: `npx tsc --noEmit` | **Pass** (0 errors) | **`0`** |
| **Vite production build** | `apps/desktop`: `npm run build` | **Pass** (`vite v8.4.6`, built `index.html` + `hud.html` in `999ms`) | **`0`** |
| **Rust / Tauri check** | `apps/desktop/src-tauri`: `cargo check` | **Pass** (0 errors, 0 warnings, `2.88s`) | **`0`** |
| **Rust unit tests** | `apps/desktop/src-tauri`: `cargo test` | **`7 passed`** (`0.00s`, incl. live `BCryptGenRandom` CSPRNG test) | **`0`** |

*(Total automated tests executed and passing: **31/31**.)*

---

## 6. How to Launch & Visual Notes

```powershell
cd A:\Projects\Aura\apps\desktop
npm run tauri dev
```

- **Main Chat Window (`1100×740`):** Dark midnight-navy two-pane layout with left sidebar (`272px`), crisp Aura orb logo, top Local Mode/status header, centered *"Hello, I'm Aura."* welcome panel with starter chips, message bubbles, and bottom composer.
- **Floating HUD (`270×260`):** Transparent frameless bottom-aligned orb (`66×66px` glowing cyan-indigo circle) with pill quick-input bar above it and compact response preview card.
- *Limitation:* Interactive GUI launch and screenshot capture were **not** performed inside the non-interactive tool session. Visual inspection on your Windows 11 desktop via `npm run tauri dev` is recommended.

---

## 7. Remaining Notes / Open Items

1. **Decision `D-1` (required before persisting real chats to `A:\AuraData\aura.db`).**
2. **Starlette test deprecation warning:** FastAPI `0.169` / Starlette `1.11` logs a warning suggesting `httpx2` for `TestClient` (tests pass cleanly; no unapproved dependency changes made).
3. **Vite 8 `__dirname` warning** in `vite.config.ts` (switch to `import.meta.dirname` when desired).
4. **Frontend DOM interaction tests:** Current Vitest suite runs SSR render (`react-dom/server`) + IPC/state tests without adding `jsdom`/`@testing-library/react`; interactive browser/DOM tests can be added later if desired.
5. **Phase 2 Git commit:** Not created yet — awaiting your review and approval.

---

**Status:** Stopped after Phase 2 verification. Prompt 6, Prompt 7, and Prompt 8 have **NOT** started.
