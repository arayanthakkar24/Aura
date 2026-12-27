# Aura D-1 — SQLCipher AES-256 & Windows Credential Manager Report

- **Date:** 2026-12-28 (Local time, IST / UTC+05:30)
- **Decision Implemented:** **`D-1` Option 1** — SQLCipher 4 AES-256 encryption with the 256-bit database key stored in **Windows Credential Manager**.
- **Workspace:** `A:\Projects\Aura`
- **Status:** **Complete & Verified** — **no Git commit created**, **no Prompt 6/7/8 started**, **no plaintext conversation database created** (`A:\AuraData` does not exist yet).

---

## 1. Installed Package & Verified Integrity

| Property | Value |
| :--- | :--- |
| **Package** | `sqlcipher3==0.7.0` (exact pin added to `services/backend/pyproject.toml`) |
| **Wheel Filename** | `sqlcipher3-0.7.0-cp311-cp311-win_amd64.whl` (`2,573,681` bytes) |
| **Platform Tag** | `cp311-cp311-win_amd64` (matches Python `3.11.9` Windows x64) |
| **SHA-256 (Verified Match)** | `a42a8d312cb7f51ae4e0be346188b9720eeebb9b924e026220e7c9d56218fa0f` |
| **Install Mode** | `--no-deps --no-index --cache-dir A:\Dev\pip-cache` into `services/backend/.venv` (zero unrelated packages upgraded) |
| **Bundled SQLCipher Version** | `PRAGMA cipher_version;` → **`4.22.0 community`** |
| **Bundled SQLite Version** | `SELECT sqlite_version();` → **`3.55.0`** |
| **FTS5 Support** | Confirmed (`ok`) |

**Licensing Recorded (`NOTICE` & `docs/THIRD_PARTY_LICENSES.md`):**
- `sqlcipher3` wrapper (`coleifer/sqlcipher3`, Copyright 2004–2007 Gerhard Häring): **zlib/libpng** *(confirmed inside `sqlcipher3-0.7.0.dist-info/licenses/LICENSE`)*
- SQLCipher 4 Community Edition (Zetetic LLC): **BSD-3-Clause**
- OpenSSL (statically linked crypto library): **Apache-2.0**

---

## 2. Windows Credential Manager & Key-Handling Flow

- **Module:** `apps/desktop/src-tauri/src/credentials.rs` (pure Win32 `advapi32.dll` FFI: `CredReadW`, `CredWriteW`, `CredFree`; zero new Cargo crates).
- **Credential Target:** `Aura/DatabaseKey/v1` (`CRED_TYPE_GENERIC`, `CRED_PERSIST_LOCAL_MACHINE` — DPAPI-encrypted under the current Windows user account, non-roaming).
- **Key Generation:** 32 raw bytes (`256-bit`) generated via existing Windows `BCryptGenRandom` helper (`backend_client.rs`).
- **Fail-Closed Policy (`resolve_db_key_action`):**
  - Credential exists → reuse existing 32-byte key (never overwritten).
  - Credential missing + `A:\AuraData\aura.db` does **not** exist → generate and store a new 32-byte key (with concurrent-existence re-check before `CredWriteW`).
  - Credential missing + `A:\AuraData\aura.db` **already exists** → **fail closed** with an explicit recovery error; never generate a replacement key or open unencrypted.
  - Stored blob length != 32 bytes → **fail closed**.
- **Memory Hygiene:** Sensitive byte slices and `String` buffers are overwritten using `std::ptr::write_volatile` + `compiler_fence(Ordering::SeqCst)` immediately after use; `db_key_hex` is never stored in `AppState`, `BackendHandle`, `app.state`, logs, CLI args, env vars, `.env`, SQLite `settings`, or frontend IPC.

### Anonymous `stdin` Startup Handshake
```text
Tauri Rust Host (main.rs)
  1. load_or_create_db_key_hex("A:\\AuraData\\aura.db")
  2. generate_session_token() [32 CSPRNG bytes -> 64 hex]
  3. Spawn services/backend/.venv/Scripts/python.exe -m app.server --host 127.0.0.1 --port <port>
  4. Write "<session_token>\n<db_key_hex>\n" to anonymous stdin pipe, flush, zeroize, close pipe
        |
        v
Python Backend (app/server.py)
  5. Read line 1 (session_token >= 32 chars) & line 2 (db_key_hex matching ^[0-9a-f]{64}$)
  6. Fail closed (exit 3 / exit 4) if either is missing or invalid
  7. Open A:\AuraData\aura.db via sqlcipher3.dbapi2 ONLY (no stdlib sqlite3 fallback):
       - PRAGMA key = "x'<64-hex>'";  (FIRST statement before WAL/FK/queries)
       - PRAGMA cipher_version;       (confirm SQLCipher 4 active)
       - SELECT count(*) FROM sqlite_master; (force decrypt check; fail closed exit 5)
       - PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;
       - Apply idempotent v1 schema migrations (all 8 tables + FTS5 + triggers)
  8. Clear local db_key_hex reference; serve /api/status reporting persistence_mode="sqlite",
     encryption_decision="sqlcipher"
```

---

## 3. Files Created & Modified

### Created
- `apps/desktop/src-tauri/src/credentials.rs`
- `docs/D1_SQLCIPHER_IMPLEMENTATION_REPORT.md`

### Modified
- `services/backend/pyproject.toml` (added `"sqlcipher3==0.7.0"`)
- `services/backend/app/db/schema.py` (SQLCipher-only, `validate_db_key_hex`, `get_cipher_version`, `connect_encrypted_sqlite`, fail-closed decrypt check)
- `services/backend/app/db/repository.py` (`SQLiteConversationRepository` now requires `db_key_hex`, reports `encryption_decision = "sqlcipher"`; `InMemoryConversationRepository` kept for unit tests)
- `services/backend/app/main.py` (reports `repo.persistence_mode` and `repo.encryption_decision` dynamically)
- `services/backend/app/server.py` (reads 2nd `stdin` line `db_key_hex`, fails closed on invalid/missing key or DB decrypt error, opens `A:\AuraData\aura.db`)
- `services/backend/tests/test_sqlite_foundation.py` (full SQLCipher encryption, header, plaintext, WAL, FTS5, wrong-key, invalid-key, and `server.py` stdin rejection suite)
- `apps/desktop/src-tauri/src/backend_client.rs` (extracted `generate_random_bytes`, added `zeroize_bytes`/`zeroize_string`)
- `apps/desktop/src-tauri/src/main.rs` (wired `load_or_create_db_key_hex`, dual-line `stdin` pipe delivery, immediate zeroization)
- `apps/desktop/src/windows/main/App.tsx` (dynamic status text: `SQLCipher AES-256 encrypted` when active)
- `apps/desktop/src/lib/aura.test.tsx` (updated status label assertion)
- `NOTICE`, `docs/THIRD_PARTY_LICENSES.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY_MODEL.md`, `docs/IMPLEMENTATION_PLAN.md`

---

## 4. Verification Results (`45/45` Automated Tests Passing)

| Check | Command | Result | Exit Code |
| :--- | :--- | :--- | :---: |
| **Backend tests (incl. SQLCipher)** | `services/backend/.venv/Scripts/pytest.exe -q` | **`29 passed`**, 1 Starlette `httpx2` warning | **`0`** |
| **Backend lint** | `services/backend/.venv/Scripts/ruff.exe check app tests` | **`All checks passed!`** | **`0`** |
| **Frontend tests** | `apps/desktop`: `npm test` | **`5 passed`** | **`0`** |
| **TypeScript check** | `apps/desktop`: `npx tsc --noEmit` | **Pass** (0 errors) | **`0`** |
| **Vite build** | `apps/desktop`: `npm run build` | **Pass** (`149ms`) | **`0`** |
| **Rust check** | `apps/desktop/src-tauri`: `cargo check` | **Pass** (0 errors, 0 warnings) | **`0`** |
| **Rust unit tests (incl. CredMan policy)** | `apps/desktop/src-tauri`: `cargo test` | **`11 passed`** | **`0`** |

**Specific SQLCipher Assertions Verified (on disposable temp dirs only):**
- `PRAGMA cipher_version` starts with `4.` (`4.22.0 community`).
- `PRAGMA journal_mode` = `wal`, `PRAGMA foreign_keys` = `1`.
- Idempotent v1 migrations create all 8 tables + `schema_migrations` + `messages_fts` + `memories_fts`.
- Raw `.db` header does **not** start with `b"SQLite format 3\x00"`.
- Neither `.db` nor active `-wal` file contains the plaintext canary string (`AURA_CONFIDENTIAL_CANARY_982341_DO_NOT_LEAK`).
- Reopen round trip with matching key succeeds; wrong key raises `RuntimeError` without leaking either key.
- FTS5 search finds encrypted content; SQL injection string returns `[]` cleanly.
- Invalid keys (empty, `None`, short, uppercase, non-hex, wrong length, injection) raise `ValueError`.
- `app/server.py` exits with code `4` on invalid `db_key_hex` without echoing token or key.
- Rust `credentials::tests`: existing key reused, missing key + no DB generates, missing key + existing DB fails closed, invalid blob length rejected.

---

## 5. Confirmations & Remaining Limitations

- **Zero plaintext database created:** Confirmed `A:\AuraData` does **not** exist (`False`). All encryption tests used disposable pytest `tmp_path` directories.
- **No live key written yet:** Because the interactive desktop GUI was not launched during this session, `Aura/DatabaseKey/v1` has **not** been written to Windows Credential Manager yet—it will be provisioned automatically on your first launch via `npm run tauri dev`.
- **Remaining risks / limitations:**
  1. Deleting or losing the Windows user profile / `Aura/DatabaseKey/v1` entry makes `A:\AuraData\aura.db` permanently unrecoverable (no backdoor/recovery key by design).
  2. Credential Manager protects against offline theft, backups, and other OS accounts, not malware already executing as the same logged-in Windows user.
  3. Python strings are immutable in CPython memory; `db_key_hex` is cleared from local variables right after DB initialization and never stored on `app.state`.
  4. When upgrading Python to `3.12`/`3.13` in the future, verify a matching `sqlcipher3` wheel exists before switching.

---

**Stopped.** No Git commit created. Prompt 6, 7, and 8 have **NOT** started. Waiting for your review and approval.
