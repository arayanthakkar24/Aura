# Aura — Repository Restructure Verification Report

- **Date:** 2026-12-27
- **Option Executed:** **Option A** — Align repository strictly with [ARCHITECTURE.md](ARCHITECTURE.md) Section 4
- **Mode:** File reorganization & static verification only. **No packages installed, no builds run, no Git repo initialized, no system settings changed, and Phase 1 has NOT started.**
- **Reference Review:** [ARCHITECTURE_COMPLIANCE_REVIEW.md](ARCHITECTURE_COMPLIANCE_REVIEW.md)

---

## 1. Final Repository Tree

```text
.env.example
.gitignore
LICENSE
NOTICE
PRIVACY.md
README.md
SECURITY.md
apps/
  android/
    README.md
  desktop/
    hud.html
    index.html
    package.json
    tsconfig.json
    vite.config.ts
    src/
      components/README.md
      lib/README.md
      types/README.md
      windows/
        hud/hud.tsx
        main/App.tsx
        main/main.tsx
    src-tauri/
      build.rs
      Cargo.toml
      tauri.conf.json
      capabilities/
        hud.json
        main.json
      src/main.rs
config/
  aura.default.toml
docs/
  ARCHITECTURE.md
  ARCHITECTURE_COMPLIANCE_REVIEW.md
  DATA_FLOW.md
  ENVIRONMENT_REPORT.md
  IMPLEMENTATION_PLAN.md
  MODULE_MAPPING.md
  PRIVACY_POLICY.md
  RESTRUCTURE_VERIFICATION.md
  REVERSE_ENGINEERING.md
  SECURITY_AUDIT.md
  SECURITY_MODEL.md
  TECH_STACK.md
  THIRD_PARTY_LICENSES.md
scripts/
  README.md
services/
  backend/
    pyproject.toml
    app/
      __init__.py
      main.py
      api/
        __init__.py
        schemas.py
      core/
        __init__.py
        auth.py
        config.py
      db/
        __init__.py
        schema.py
      policy/
        __init__.py
        approvals.py
      providers/
        __init__.py
      tools/
        __init__.py
    tests/
      README.md
shared/
  api_types.ts
  contracts.json
  README.md
tests/
  integration/README.md
  security/README.md
```

---

## 2. Files Moved, Renamed, Created & Removed

### Moved / Renamed
| Old Path | New Path |
| :--- | :--- |
| `backend/pyproject.toml` | `services/backend/pyproject.toml` |
| `backend/aura/__init__.py` | `services/backend/app/__init__.py` |
| `backend/aura/main.py` | `services/backend/app/main.py` |
| `backend/aura/schemas.py` | `services/backend/app/api/schemas.py` |
| `backend/aura/auth.py` | `services/backend/app/core/auth.py` |
| `backend/aura/config.py` | `services/backend/app/core/config.py` |
| `backend/aura/db.py` | `services/backend/app/db/schema.py` |
| `backend/aura/policy.py` | `services/backend/app/policy/approvals.py` |
| `backend/aura/providers/__init__.py` | `services/backend/app/providers/__init__.py` |
| `backend/aura/tools/__init__.py` | `services/backend/app/tools/__init__.py` |
| `tests/unit/README.md` | `services/backend/tests/README.md` |
| `apps/mobile/README.md` | `apps/android/README.md` |
| `apps/desktop/src/App.tsx` | `apps/desktop/src/windows/main/App.tsx` |
| `apps/desktop/src/main.tsx` | `apps/desktop/src/windows/main/main.tsx` |
| `apps/desktop/src/hud.tsx` | `apps/desktop/src/windows/hud/hud.tsx` |

### Created (Package Markers & Placeholders)
- `services/backend/app/api/__init__.py`
- `services/backend/app/core/__init__.py`
- `services/backend/app/policy/__init__.py`
- `services/backend/app/db/__init__.py`
- `apps/desktop/src/components/README.md`
- `apps/desktop/src/lib/README.md`
- `apps/desktop/src/types/README.md`
- `docs/RESTRUCTURE_VERIFICATION.md` (this report)

### Removed (Confirmed Empty / Placeholder-Only)
- Empty directories: `backend/aura/providers`, `backend/aura/tools`, `backend/aura`, `backend`, `apps/mobile`, `tests/unit`
- Confirmed placeholder-only `native/` directory containing only `native/android/README.md` (237 bytes — release manifest note merged into `apps/android/README.md`) and `native/windows/README.md` (355 bytes — already covered in `ARCHITECTURE.md` §3.2 and `IMPLEMENTATION_PLAN.md` Phase 3).

### Kept Intact
- Root folders: `shared/`, `config/`, `scripts/`, `docs/`, `tests/integration/`, `tests/security/`
- Root governance files: `README.md`, `LICENSE`, `NOTICE`, `SECURITY.md`, `PRIVACY.md`, `.gitignore`, `.env.example`
- Desktop Rust host: `apps/desktop/src-tauri/` (all files unchanged)

---

## 3. Files Modified & Review Findings Addressed

| File | Change Summary | Finding |
| :--- | :--- | :---: |
| `shared/contracts.json` | Added missing `ApprovalPreview` and `HardwareStatus` definitions (`$defs` now lists all 8 types). | **G-01** |
| `services/backend/app/core/config.py` | Added `@field_validator("ollama_host")` restricting scheme to `http`/`https`, hostname to `127.0.0.1`/`localhost`/`::1` (rejects `0.0.0.0` and external hosts), and rejecting embedded credentials. | **G-02** |
| `services/backend/pyproject.toml` | Updated `packages = ["app"]` and `testpaths = ["tests"]`. | **G-07** |
| `services/backend/app/main.py` | Updated import to `from app.api.schemas import HealthResponse`. | **G-07** |
| `services/backend/app/policy/approvals.py` | Updated import to `from app.api.schemas import RiskTier, WindowSurface`. | **G-07** |
| `apps/desktop/index.html` | Updated script entry to `/src/windows/main/main.tsx`. | Layout |
| `apps/desktop/hud.html` | Updated script entry to `/src/windows/hud/hud.tsx`. | Layout |
| `apps/android/README.md` | Updated heading to *Android Companion* and merged `allowBackup="false"` / `usesCleartextTraffic="false"` release requirement. | **G-08** |
| `shared/api_types.ts`, `shared/README.md` | Updated path references to `services/backend/app/api/schemas.py` and `services/backend/app`. | **G-08** |
| `README.md` | Updated repository layout block to match final tree. | **G-08** |
| `docs/ARCHITECTURE.md` | Updated Section 4 to reflect the final directory structure including retained root folders (`shared/`, `config/`, `scripts/`, `tests/{integration,security}/`, governance files). | **G-08** |
| `docs/IMPLEMENTATION_PLAN.md` | Updated paths (`services/backend/`, `apps/desktop/src/windows/...`) and documented remaining Phase 2 work for `G-03`, `G-04`, `G-05`, and Phase 1 peer-dep verification (`G-06`). | **G-03/04/05/08** |
| `docs/MODULE_MAPPING.md` | Updated `ultron_brain.py` target mapping to `services/backend/app/{api,providers,policy}/`. | **G-08** |

---

## 4. Static Verification Results

| Check | Result | Details |
| :--- | :---: | :--- |
| **1. Final tree matches `ARCHITECTURE.md` §4** | **Pass** | All folders and files match `ARCHITECTURE.md` §4 exactly. |
| **2. Python imports & package config** | **Pass** | `main.py` and `policy/approvals.py` import from `app.api.schemas`; `pyproject.toml` sets `packages = ["app"]` and `testpaths = ["tests"]`. No old `aura.*` imports remain. |
| **3. HTML entry points & Vite config** | **Pass** | `index.html` → `/src/windows/main/main.tsx`, `hud.html` → `/src/windows/hud/hud.tsx`; all three TSX entry files exist; Vite binds `127.0.0.1:5173`. |
| **4. TypeScript `@shared` alias & JSON syntax** | **Pass** | `tsconfig.json` and `vite.config.ts` both resolve `@shared` → `../../shared`; all 6 JSON files (`contracts.json`, `package.json`, `tsconfig.json`, `tauri.conf.json`, `capabilities/main.json`, `capabilities/hud.json`) parsed cleanly. |
| **5. Stale path references** | **Pass** | Zero matches for `backend/aura`, `apps/mobile`, `native/windows`, `native/android`, `tests/unit`, `from aura.`, or `import aura.` (excluding historical `ARCHITECTURE_COMPLIANCE_REVIEW.md` and this report). |
| **6. `.gitignore` protections** | **Pass** | Excludes `.env`, `.env.*` (except `.env.example`), `*.key`, `logs/`, `*.db`, `*.db-wal`, `*.db-shm`, `*.wav`, `*.gguf`, `*.onnx`, etc. |
| **7. Clean-room / no OpenUltron code or branding** | **Pass** | Zero copied OpenUltron/OpenJarvis code or branding; only explicit clean-room notice (`NOTICE`), audit doc link (`README.md`), and defensive *"no `shell=True` / `shell:allow-*`"* notes. |
| **8. No installs / no build artifacts / no Git** | **Pass** | Confirmed absent: `node_modules`, `apps/desktop/node_modules`, `services/backend/.venv`, `.venv`, `.git`, `apps/desktop/src-tauri/target`, `apps/desktop/dist`. |

---

## 5. Remaining Known Issues (Deferred to Phase 1 / Phase 2)

- **`G-03` (Phase 2 — SQLite Schema):** `services/backend/app/db/schema.py` is still a baseline stub. Remaining work: add `tool_proposals`, `approval_tickets`, `settings`, `memories_fts` (FTS5 virtual table), `memories.{sensitivity_tag,user_editable}`, `paired_devices.last_seen`, and connection setup enforcing `PRAGMA journal_mode = WAL` and `PRAGMA foreign_keys = ON` (plus Decision `D-1`: SQLCipher vs OS encryption).
- **`G-04` (Phase 2 — Backend Security Middleware):** `app/main.py` does not yet wire `app/core/auth.py`, `Host`/`Origin` validation, request size caps, or rate limiting. Acceptable while only minimal `/health` exists; mandatory before adding any privileged route.
- **`G-05` (Phase 2 — Differentiated HUD Capabilities):** `apps/desktop/src-tauri/capabilities/hud.json` currently shares `["core:default"]` with `main.json`. Must stay strictly narrower than `main.json` once IPC commands are added.
- **`G-06` (Phase 1 — Peer Dependency Verification):** `apps/desktop/package.json` exact pins (`react@19.3.1`, `vite@8.4.6`, `typescript@7.1.2`, `@vitejs/plugin-react@6.4.0`, `vitest@5.1.2`) have not been resolved by `npm install` yet.
- **Unresolved Architecture Decisions:** `D-1` (SQLCipher vs OS disk encryption), `D-3` (default local TTS engine/license), `D-5` (global hotkey/HUD UX), `D-7` (initial Tier 0/1 tool allowlist).

---

## 6. Phase 1 Status

**Phase 1 has NOT started.** No toolchains, SDKs, models, or dependencies were installed, and no builds or runtime tests were executed. Waiting for your explicit approval before proceeding.
