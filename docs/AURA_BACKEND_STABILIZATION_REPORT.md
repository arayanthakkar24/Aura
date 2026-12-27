# Aura — Backend Stabilization & Live Encryption Verification Report

- **Date:** 2026-12-28 (Local time, IST / UTC+05:30)
- **Workspace:** `A:\Projects\Aura`
- **Status:** **Stabilized & Verified** — **no UI redesign**, **no Git commit created**, **no security controls weakened**, **no Prompt 6/7/8 started**.

---

## 1. Root Causes Diagnosed

### A. `Malformed HTTP response from backend` (Primary Cause)
- In `apps/desktop/src-tauri/src/backend_client.rs`, `loopback_request()` called `stream.shutdown(Shutdown::Write)` immediately after sending each HTTP/1.1 request.
- On **Windows + Uvicorn/h11**, that premature TCP `FIN` aborted the response handler before sending headers/body, returning **`0` bytes**:
  - `WITH SHUT_WR`: **`0` bytes received** → triggered `Malformed HTTP response from backend`.
  - `WITHOUT SHUT_WR`: **`425` bytes received** (`HTTP/1.1 200 OK`, full JSON body).

### B. Orphaned Python Backend Processes on Windows (Secondary Real Bug Discovered)
- Live inspection found **4 running Python processes** (`2` launcher/child pairs on ports `61417` and `55529`, whose parent `aura-desktop` processes had already exited):
  - On Windows, `services\backend\.venv\Scripts\python.exe` is a **launcher trampoline** that spawns `C:\Users\araya\AppData\Local\Programs\Python\Python311\python.exe` as a grandchild.
  - Calling `child.kill()` only terminated the trampoline, leaving the real Python interpreter alive holding `A:\AuraData\aura.db` open.
- **Action taken:** Stopped the orphaned processes (verified zero running `aura-desktop.exe` parents first) and implemented **full process-tree termination** (`taskkill /PID <pid> /T /F` with `CREATE_NO_WINDOW`) in `shutdown_backend()` and `Drop for BackendHandle`.

### C. HTTP Response Truncation & Health-Check Hardening
- `parse_http_response()` now explicitly rejects empty responses (`0` bytes) and truncated responses where `Content-Length > received bytes`.
- Startup health readiness now parses the `/health` JSON body and requires `status == "ok"` (not just HTTP `200`).

---

## 2. Files Modified

- `apps/desktop/src-tauri/src/backend_client.rs` — Removed premature `Shutdown::Write` (previous turn), added empty/truncated response validation, and added unit tests (`parse_http_response_rejects_empty_and_truncated`, `loopback_request_receives_full_response_without_premature_fin`).
- `apps/desktop/src-tauri/src/main.rs` — Added `kill_process_tree()` (`taskkill /PID <pid> /T /F` + `CREATE_NO_WINDOW`), `impl Drop for BackendHandle`, strict `{"status":"ok"}` health-check verification, and clean shutdown/error paths.
- `docs/AURA_BACKEND_STABILIZATION_REPORT.md` — This report.

*(UI files were **not** modified.)*

---

## 3. Live SQLCipher & Windows Credential Manager Verification

| Check | Result | Evidence |
| :--- | :---: | :--- |
| **Credential Manager entry exists** | **PASS** | `cmdkey /list` shows `LegacyGeneric:target=Aura/DatabaseKey/v1`, `Type: Generic`, `User: Aura`, `Local machine persistence` (secret never printed). |
| **Live `A:\AuraData\aura.db` created & encrypted** | **PASS** | `4,096` bytes; starts with `51 80 46 90 3d 5b dd fe 4a 5b 11 0f bc b9 d9 fa` (**NOT** plaintext `SQLite format 3\0`). |
| **Live `A:\AuraData\aura.db-wal` encrypted** | **PASS** | `292,552` bytes; `plaintext SQLite header: False`. |
| **SQLCipher 4 active (no stdlib fallback)** | **PASS** | `sqlcipher3==0.7.0`, `PRAGMA cipher_version` → `4.22.0 community`; `app/db/schema.py` imports `sqlcipher3.dbapi2` exclusively. |
| **Loopback-only binding & auth** | **PASS** | `app.server` binds `127.0.0.1`; unauthenticated `/api/status` returns `401`; authenticated returns `200` (`persistence_mode: "sqlite"`, `encryption_decision: "sqlcipher"`). |
| **No orphaned `app.server` processes** | **PASS** | Confirmed `0` orphaned Python `app.server` processes remaining after cleanup. |

---

## 4. Automated & Live End-to-End Verification Results

| Check | Result | Exit Code |
| :--- | :--- | :---: |
| **Rust `cargo check`** (`src-tauri`) | **Pass** (0 errors, 0 warnings, `1.27s`) | **`0`** |
| **Rust `cargo test`** (`src-tauri`) | **`14 passed`** (`0.00s`, incl. truncated/empty response, no-premature-FIN loopback test, Credential Manager fail-closed tests, `locate_backend_paths`, window-label guards) | **`0`** |
| **Backend `pytest`** (`services/backend`) | **`29 passed`**, 1 Starlette `httpx2` warning (`1.64s`) | **`0`** |
| **Backend `ruff check app tests`** | **`All checks passed!`** | **`0`** |
| **Live restart + persistence + HUD + wrong-key suite** *(disposable temp dir)* | **`LIVE STABILIZATION SUITE OK`**: Run 1 `/health` `200`, unauth `/api/status` `401`, auth `/api/status` `sqlite`+`sqlcipher`, Main chat `"Hello Aura"` reply OK, HUD chat (`surface: "hud"`, `hud-quick`) reply OK, clean `taskkill /T /F`, raw `.db` & `.db-wal` have zero plaintext `"Hello Aura"` and non-SQLite header; **Run 2 restart with same key persisted both Main & HUD threads (`2` messages each)**; **Run 3 wrong key failed closed (`exit code 5`) without leaking keys** | **`0`** |

---

## 5. Security Confirmations

- Authentication remains mandatory on all `/api/*` routes (no keyless mode).
- Backend binds strictly to `127.0.0.1` (never `0.0.0.0`).
- Zero secrets printed, logged, or stored in files/env/CLI/frontend.
- Zero plaintext SQLite fallback exists anywhere in the codebase.
- Zero unrestricted shell execution added (`taskkill` uses fixed argv array with `shell=False` and numeric PID only).
- **No Git commit created; Prompt 6, 7, and 8 have NOT started.**

---

## 6. Remaining Items

1. **Interactive desktop launch check (recommended):** Run:
   ```powershell
   cd A:\Projects\Aura\apps\desktop
   npm run tauri dev
   ```
   Verify the live Main Window shows **`BACKEND ONLINE`**, **`LOCAL · MOCK`**, **`SQLCIPHER AES-256`**, **`127.0.0.1 ONLY`**, send a non-sensitive message, test the bottom-right HUD drawer, close the window, verify zero `python.exe` `app.server` processes remain, and relaunch to confirm the thread persists.
2. **Note on `Ctrl+C` in terminal:** Force-killing the terminal hosting `npm run tauri dev` can skip `RunEvent::Exit`; Aura's `Drop for BackendHandle` handles normal exits and panics, and Windows Job Objects (`KILL_ON_JOB_CLOSE`) can be added in a later hardening pass if desired.
3. **Existing minor warnings:** Starlette `httpx2` test deprecation warning and Vite 8 `__dirname` warning remain non-blocking.
