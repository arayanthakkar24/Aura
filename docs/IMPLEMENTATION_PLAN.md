# Aura — Implementation Plan

- **Date:** 2026-12-27
- **Status:** Phase 2 + Decision `D-1` (SQLCipher 4 AES-256 + Windows Credential Manager) + **Prompt 6 / Phase 4 (Risk-Based Approval Engine & Safe Tools)** complete & verified (awaiting user review; Prompt 7 / 8 not started)
- **Related Docs:** [ARCHITECTURE.md](ARCHITECTURE.md) · [ENVIRONMENT_REPORT.md](ENVIRONMENT_REPORT.md) · [SECURITY_MODEL.md](SECURITY_MODEL.md) · [TECH_STACK.md](TECH_STACK.md)

---

## Phase 1 — Toolchain Approval & Repo Bootstrap (Next After Approval)
1. Patch **Python `3.11.0` → latest `3.11.x`** and install **Visual Studio C++ Build Tools** + **Rust/Cargo** (setting `CARGO_HOME=A:\Dev\cargo` and `RUSTUP_HOME=A:\Dev\rustup` to protect `C:\`).
2. Initialize Git in `a:\Projects\Aura` and make the clean baseline commit.
3. Create Python `.venv` inside `services/backend/` and install pinned backend dependencies.
4. Run `npm install` inside `apps/desktop` (after reviewing lockfile/audit and verifying peer deps for `react@19.3.1`, `vite@8.4.6`, `typescript@7.1.2`).
5. Verify baseline builds (`tsc`, `vite build`, `cargo check`, `pytest`) with `MockProvider`.

## Phase 2 — Core Chat, Mandatory Auth, SQLite & Dual Windows
1. Implement ephemeral CSPRNG bearer token injection from Tauri Rust host to FastAPI sidecar via stdin/pipe.
2. Wire `services/backend/app/core/auth.py` middleware, `Host`/`Origin` validation, request size caps, and rate limiting into `app/main.py` before adding any privileged route (`G-04`).
3. Enforce strict CSP and keep `apps/desktop/src-tauri/capabilities/hud.json` strictly narrower than `main.json` as IPC commands are added (`G-05`).
4. Complete SQLite WAL + `PRAGMA foreign_keys = ON` + FTS5 schema migrations in `services/backend/app/db/` (adding `tool_proposals`, `approval_tickets`, `settings`, `memories_fts`, `memories.{sensitivity_tag,user_editable}`, and `paired_devices.last_seen` — resolving `G-03` and Decision `D-1`: SQLCipher vs OS encryption).
5. Build normal chat window (`apps/desktop/src/windows/main/`) and floating orb/HUD overlay (`apps/desktop/src/windows/hud/`) using shared typed contracts from `shared/`.

## Phase 3 — Hardware Preflight & Opt-In Ollama
1. Implement native Windows RAM/disk/GPU check (using both **total** and **available** RAM + `A:\` free space — no `wmic`).
2. Integrate opt-in Ollama (`127.0.0.1:11434`, `OLLAMA_MODELS=A:\AuraModels\ollama`) with `1B–3B` quantized recommendations.
3. Add model license display, SHA-256 verification where applicable, and idle unload timeouts.

## Phase 4 — Risk-Based Approval Engine & Safe Tools (Prompt 6 — Complete)
1. Implemented four risk tiers (`0` Safe, `1` Low/Allowlisted Read, `2` Sensitive/Main-Window-only single-use ticket, `3` High/Policy-blocked).
2. Implemented canonical SHA-256 `action_hash`, session-digest binding, expiry, replay/race protection (atomic SQLite transaction), and pre-execution argument/path revalidation in `services/backend/app/approval/`, `policy/`, `audit/`, and `tools/`.
3. Migrated encrypted SQLCipher schema to `v2` with append-only `audit_events` triggers (`BEFORE UPDATE` / `BEFORE DELETE`).
4. Added Main-Window-only Tauri IPC commands (`aura_list_tools`, `aura_propose_tool`, `aura_pending_approvals`, `aura_decide_approval`, `aura_list_audit_events`) and Approval Preview UI inside existing Tools/Automation drawers.
5. Note: `MockProvider` remains active; no AI model, Ollama, cloud API, or shell execution was introduced.

## Phase 5 — Local Speech & Optional Future Cloud Adapter
1. Add lazy-loaded local STT (`whisper.cpp` / `faster-whisper`) and local TTS (resolve `D-3` license choice) with visible mic indicators and instant buffer disposal.
2. Add disabled-by-default cloud provider interface with Windows Credential Manager storage and Egress Guard preview.

## Phase 6 — Paired Android Companion (Deferred)
1. Install patched JDK 21 LTS and Android SDK on `A:\`.
2. Build QR + mTLS paired Android app with per-device revocable scopes and no PC API key export.
