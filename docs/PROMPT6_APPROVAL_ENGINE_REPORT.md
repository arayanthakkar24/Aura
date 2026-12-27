# Aura — Prompt 6 Report: Risk-Based Approval Engine & Safe Tools

- **Date:** 2026-12-28
- **Scope:** Prompt 6 only (no UI redesign, no Ollama/model downloads, no cloud APIs, no Prompt 7/8, no Git commit)
- **Database:** SQLCipher 4.22.0 community AES-256 (`SCHEMA_VERSION = 2` with `v1 -> v2` migration)

---

## 1. Summary of Implemented Architecture

Implemented backend-enforced, policy-driven tool governance with strict separation of concerns:

| Layer | Module | Responsibility |
| :--- | :--- | :--- |
| **Policy** | [engine.py](file:///a:/Projects/Aura/services/backend/app/policy/engine.py), [approvals.py](file:///a:/Projects/Aura/services/backend/app/policy/approvals.py) | Deterministic Tier `0–3` classification, `canonical_action_hash()`, `surface_allowed_for_tier()` |
| **Tools** | [registry.py](file:///a:/Projects/Aura/services/backend/app/tools/registry.py), [builtins.py](file:///a:/Projects/Aura/services/backend/app/tools/builtins.py) | Static allowlist of Pydantic-validated (`extra="forbid"`) non-shell tools + strict sandbox path resolution |
| **Approval** | [manager.py](file:///a:/Projects/Aura/services/backend/app/approval/manager.py) | Proposal persistence (`SQLiteProposalStore` / `InMemoryProposalStore`), session binding (`sha256(token)`), short-TTL single-use tickets, atomic consumption, pre-execution revalidation |
| **Audit** | [logger.py](file:///a:/Projects/Aura/services/backend/app/audit/logger.py) | Append-only redacted audit logger (`SQLiteAuditLogger` / `InMemoryAuditLogger`) backed by SQLCipher triggers |
| **API** | [main.py](file:///a:/Projects/Aura/services/backend/app/main.py), [schemas.py](file:///a:/Projects/Aura/services/backend/app/api/schemas.py) | 5 new authenticated routes (`/api/tools`, `/api/tools/propose`, `/api/approvals/pending`, `/api/approvals/decide`, `/api/audit`) |
| **Contracts** | [contracts.json](file:///a:/Projects/Aura/shared/contracts.json), [api_types.ts](file:///a:/Projects/Aura/shared/api_types.ts) | Shared typed definitions synced across Python & TypeScript |
| **Tauri Host** | [main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs) | 5 `ensure_main_window()`-guarded IPC commands (`aura_decide_approval` hardcodes `"surface": "main"`) |
| **Desktop UI** | [ApprovalPreviewCard.tsx](file:///a:/Projects/Aura/apps/desktop/src/components/ApprovalPreviewCard.tsx), [App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx), [main.css](file:///a:/Projects/Aura/apps/desktop/src/windows/main/main.css) | Tools drawer, Approval Preview card (with live expiration countdown, Approve/Reject), pending badge, Audit Log list — preserving existing UI layout & palette |

---

## 2. Risk Tiers & Registered Safe Tools

| Tool ID | Tier | Policy | Details |
| :--- | :---: | :--- | :--- |
| `aura.get_status` | 0 | Safe / Read-only | Non-secret runtime & security flags |
| `aura.get_local_time` | 0 | Safe / Read-only | Current local and UTC ISO timestamps |
| `aura.get_app_info` | 0 | Safe / Read-only | Version, architecture, sandbox path, `shell_execution: permanently_disabled` |
| `aura.read_sandbox_file` | 1 | Allowlisted read | Relative path strictly inside `<data_dir>/sandbox`, no symlinks/traversal, `<= 32 KB` |
| `aura.create_sandbox_file` | 2 | Main-Window approval ticket | Exclusive create (`O_CREAT \| O_EXCL \| O_BINARY`, `O_NOFOLLOW` where available), `.txt/.md/.json` only, `<= 16 KB`, no overwrite |
| `aura.delete_system_data` | 3 | Blocked unconditionally | Unavailable destructive placeholder; LLM and UI cannot override policy |

**Explicitly excluded:** `shell=True`, `cmd.exe`, arbitrary PowerShell, `eval`, `exec`, dynamic imports, arbitrary deletion, unrestricted filesystem access, and unrestricted web browsing.

---

## 3. Approval Lifecycle & Security Controls

1. Proposal arrives at `POST /api/tools/propose` (Bearer auth + Host/Origin middleware enforced).
2. Unknown tools are blocked and audited (`tool_blocked`).
3. Arguments validated with `extra="forbid"`; sandbox paths checked against traversal (`..`), drive letters, absolute paths, leading `/`, sensitive filenames (`.env`, `aura.db`, `.pem`, `.key`, `.pfx`), and symlink components.
4. Canonical JSON + CSPRNG nonce hashed via SHA-256 (`action_hash`).
5. Tier 2 proposals are saved bound to `session_id = sha256(session_token)` (raw token is never persisted) with redacted preview parameters (`content` → `[REDACTED]`) and `90s` default TTL (bounded `15–300s`).
6. `POST /api/approvals/decide` checks:
   - Proposal existence (`404`)
   - Session digest match (`403`)
   - Surface check (`surface == "main"` for Tier 2+, `403` for `hud`)
   - Exact `action_hash` match (`400` on mismatch / parameter substitution)
   - Expiration (`expired` status + audit log)
   - Pre-execution argument & sandbox path revalidation (TOCTOU mitigation)
   - **Atomic single-use ticket issue + consumption** inside one SQLCipher transaction (`UPDATE ... WHERE status='pending' AND action_hash=? AND session_id=? AND expires_at>?`, preventing concurrent races and replays)
7. `hud.tsx` contains zero Tier 2/3 approval controls and Tauri rejects any HUD call to `aura_decide_approval`.

---

## 4. Schema v2 & Audit Logging

- [schema.py](file:///a:/Projects/Aura/services/backend/app/db/schema.py) bumped `SCHEMA_VERSION` from `1` to `2`.
- `MIGRATION_V2_SQL` adds `session_id`, `summary`, `target`, `reversibility`, `consequences` to `tool_proposals`, `session_id` to `approval_tickets`, and two triggers:
  - `trg_audit_no_update` (`BEFORE UPDATE ON audit_events` → `RAISE(ABORT, 'audit_events is append-only')`)
  - `trg_audit_no_delete` (`BEFORE DELETE ON audit_events` → `RAISE(ABORT, 'audit_events is append-only')`)
- Redaction scrubs keys containing `token`, `secret`, `password`, `passwd`, `key`, `auth`, `cookie`, `credential`, `bearer`, `private`, or `content`, plus `Bearer ...` and 32+ hex strings.

**Honest limitations (documented clearly):**
- SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers prevent ordinary application code from mutating history, but are **not** cryptographically tamper-proof (no HMAC/hash chain or external anchor). An attacker holding the SQLCipher DB key with direct DB access could drop triggers and alter rows.
- `aura.create_sandbox_file` redacts `content` in both audit metadata and the `ApprovalPreview.parameters` payload (so sensitive text isn't duplicated into the preview/audit table). A future UX enhancement could show an ephemeral in-memory diff preview if the user explicitly wants to inspect file text before approving.
- Tauri `aura_propose_tool` and `aura_decide_approval` rely on both backend enforcement and `ensure_main_window()`; note that Tauri's `core:default` capability remains minimal.

---

## 5. Verification Results (Actual Runs)

| Check | Command / Suite | Result | Exit Code |
| :--- | :--- | :--- | :---: |
| Backend unit/security tests | `pytest -q` (incl. 9 new tests in [test_approval_engine.py](file:///a:/Projects/Aura/services/backend/tests/test_approval_engine.py)) | **38 passed**, 1 Starlette `httpx2` deprecation warning | `0` |
| Backend lint | `ruff check app tests` | **All checks passed** | `0` |
| Frontend tests | `npm test` (Vitest) | **9 passed** (incl. 3 new Prompt 6 tests) | `0` |
| TypeScript strict check | `npx tsc --noEmit` | **Passed** (0 errors) | `0` |
| Vite production build | `npm run build` | **Built in 215 ms** (`vite v8.4.6`; existing `__dirname` warning) | `0` |
| Rust compile check | `cargo check` | **Finished** (0 errors, 0 warnings) | `0` |
| Rust unit tests | `cargo test` | **15 passed**, 0 failed | `0` |
| Live encrypted loopback smoke test | Disposable `tmp` `AURA_DATA_DIR` running `python -m app.server` | **`LIVE_SMOKE_OK events=8 sandbox_file_bytes=13`** (propose T2 → HUD `403` → Main approve → file created → replay `400` → redacted audit → non-plaintext DB header) | `0`* |

*\*Smoke script cleanup hit Windows venv trampoline `PermissionError` before temp dir was removed; the orphaned port-`47911` child was stopped and temp directory verified removed (`TEMP_EXISTS=False`).*

### Operational Heads-Up
While checking processes after the smoke test, 3 older `python.exe -m app.server` venv/child pairs (6 processes total, started between `01:09:32` and `01:12:37` before Prompt 6's smoke test) were observed running. They were **not** terminated automatically in case one belongs to an open Aura desktop session. Restarting Aura or closing unused instances cleanly will release any stale handles.

---

## 6. Files Changed / Created

- **Created:**
  - `services/backend/app/audit/__init__.py`, `services/backend/app/audit/logger.py`
  - `services/backend/app/approval/__init__.py`, `services/backend/app/approval/manager.py`
  - `services/backend/app/policy/engine.py`
  - `services/backend/app/tools/registry.py`, `services/backend/app/tools/builtins.py`
  - `services/backend/tests/test_approval_engine.py`
  - `apps/desktop/src/components/ApprovalPreviewCard.tsx`
  - `docs/PROMPT6_APPROVAL_ENGINE_REPORT.md`
- **Modified:**
  - `services/backend/app/db/schema.py`, `services/backend/app/db/repository.py`
  - `services/backend/app/api/schemas.py`, `services/backend/app/main.py`
  - `shared/contracts.json`, `shared/api_types.ts`
  - `apps/desktop/src-tauri/src/main.rs`
  - `apps/desktop/src/types/index.ts`, `apps/desktop/src/lib/ipc.ts`
  - `apps/desktop/src/windows/main/App.tsx`, `apps/desktop/src/windows/main/main.css`
  - `apps/desktop/src/lib/aura.test.tsx`
  - `docs/ARCHITECTURE.md`, `docs/SECURITY_MODEL.md`, `docs/DATA_FLOW.md`, `docs/IMPLEMENTATION_PLAN.md`

---

## 7. Remaining Work & Boundaries

- No Git commit was created (awaiting user approval).
- Prompt 7 (Hardware Preflight / Opt-In Ollama) and Prompt 8 (Voice / Cloud / Companion) were **not** started.
- First launch of the desktop app after Prompt 6 will apply the idempotent `v1 -> v2` migration to `A:\AuraData\aura.db`.
- Future enhancement options (only if approved later): HMAC/hash-chained audit entries for stronger tamper evidence, per-tool execution timeouts on threads/processes, and ephemeral diff display for sandbox file creation.
