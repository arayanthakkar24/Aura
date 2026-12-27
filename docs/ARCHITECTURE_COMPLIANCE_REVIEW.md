# Aura — Architecture Compliance Review

- **Date:** 2026-12-27
- **Mode:** Non-destructive static review. **No files were deleted, moved, renamed, overwritten, or regenerated. No packages were installed, no Git repo was initialized, and no commands/builds were executed.**
- **Single Source of Truth:** [ARCHITECTURE.md](ARCHITECTURE.md) (especially **Section 4: Planned Repository Structure**, plus §§1–3 security/design requirements) and [SECURITY_MODEL.md](SECURITY_MODEL.md).

---

## 1. Executive Summary

- **Compliance Verdict:** **Partially Compliant (Structural Drift — Security Defaults Strong).**
- The current scaffold honors Aura's **core security & privacy invariants** (loopback-only binding, disabled cloud/telemetry/shell defaults, strict CSP, no `shell:allow-*` Tauri grants, zero OpenUltron code copied, placeholder-only `.env.example`).
- However, the **directory layout diverges materially** from `docs/ARCHITECTURE.md` Section 4 in four primary areas:
  1. `backend/` vs `services/backend/`
  2. `backend/aura/` (flat modules) vs `services/backend/app/` (layered packages: `api/`, `core/`, `providers/`, `policy/`, `tools/`, `db/`)
  3. `apps/mobile/` vs `apps/android/`
  4. `tests/` at repo root vs `services/backend/tests/` (plus missing `apps/desktop/src/{windows,components,lib,types}/` and unrecorded root folders `shared/`, `config/`, `native/`, `scripts/`)

**Do not proceed with Phase 1 installation** until you choose whether to align the repository to `ARCHITECTURE.md` §4 (recommended Option A) or formally amend `ARCHITECTURE.md` §4 to match the newer layout (Option B).

---

## 2. Side-by-Side Structure Comparison

### 2.1 Expected Structure (`docs/ARCHITECTURE.md` §4)
```text
a:\Projects\Aura\
├── docs/
├── apps/
│   ├── desktop/
│   │   ├── src/
│   │   │   ├── windows/
│   │   │   │   ├── main/
│   │   │   │   └── hud/
│   │   │   ├── components/
│   │   │   ├── lib/
│   │   │   └── types/
│   │   └── src-tauri/
│   └── android/
├── services/
│   └── backend/
│       ├── app/
│       │   ├── api/
│       │   ├── core/
│       │   ├── providers/
│       │   ├── policy/
│       │   ├── tools/
│       │   └── db/
│       └── tests/
└── .gitignore
```

### 2.2 Current Structure (On Disk)
```text
a:\Projects\Aura\
├── .env.example
├── .gitignore
├── LICENSE
├── NOTICE
├── PRIVACY.md
├── README.md
├── SECURITY.md
├── apps/
│   ├── desktop/
│   │   ├── hud.html
│   │   ├── index.html
│   │   ├── package.json
│   │   ├── tsconfig.json
│   │   ├── vite.config.ts
│   │   ├── src/
│   │   │   ├── App.tsx
│   │   │   ├── hud.tsx
│   │   │   └── main.tsx
│   │   └── src-tauri/
│   │       ├── build.rs
│   │       ├── Cargo.toml
│   │       ├── tauri.conf.json
│   │       ├── capabilities/
│   │       │   ├── hud.json
│   │       │   └── main.json
│   │       └── src/
│   │           └── main.rs
│   └── mobile/
│       └── README.md
├── backend/
│   ├── pyproject.toml
│   └── aura/
│       ├── __init__.py
│       ├── auth.py
│       ├── config.py
│       ├── db.py
│       ├── main.py
│       ├── policy.py
│       ├── schemas.py
│       ├── providers/__init__.py
│       └── tools/__init__.py
├── config/
│   └── aura.default.toml
├── docs/                  # 11 docs (+ this review = 12)
├── native/
│   ├── android/README.md
│   └── windows/README.md
├── scripts/README.md
├── shared/
│   ├── api_types.ts
│   ├── contracts.json
│   └── README.md
└── tests/
    ├── integration/README.md
    ├── security/README.md
    └── unit/README.md
```

---

## 3. Complete Mismatch Inventory

### 3.1 Folder-Path & Naming Mismatches

| # | Current Path | Expected (`ARCHITECTURE.md` §4) | Type | Severity |
| :---: | :--- | :--- | :--- | :---: |
| **M-01** | `backend/` | `services/backend/` | Path mismatch | High |
| **M-02** | `backend/aura/` | `services/backend/app/` | Path + package-name mismatch | High |
| **M-03** | `apps/mobile/` | `apps/android/` | Naming mismatch | Medium |
| **M-04** | `backend/aura/auth.py`, `config.py` | `services/backend/app/core/auth.py`, `core/config.py` | Misplaced files (flat vs layered) | Medium |
| **M-05** | `backend/aura/db.py` | `services/backend/app/db/` (e.g., `db/schema.py` or `db/__init__.py`) | File vs package mismatch | Medium |
| **M-06** | `backend/aura/policy.py` | `services/backend/app/policy/` (e.g., `policy/approvals.py`) | File vs package mismatch | Medium |
| **M-07** | `backend/aura/schemas.py` | `services/backend/app/api/schemas.py` (or `app/schemas.py` documented) | Misplaced / unmapped | Low |
| **M-08** | `apps/desktop/src/App.tsx`, `main.tsx` | `apps/desktop/src/windows/main/` | Misplaced files | Medium |
| **M-09** | `apps/desktop/src/hud.tsx` | `apps/desktop/src/windows/hud/` | Misplaced file | Medium |
| **M-10** | `tests/{unit,integration,security}/` (top-level) | `services/backend/tests/` | Placement mismatch | Medium |

### 3.2 Missing Folders (Specified in `ARCHITECTURE.md` §4)

| # | Missing Folder | Purpose per `ARCHITECTURE.md` |
| :---: | :--- | :--- |
| **F-01** | `services/backend/app/api/` | Loopback REST / SSE routes |
| **F-02** | `services/backend/app/core/` | Config, auth, egress guard, audit log |
| **F-03** | `services/backend/app/policy/` | Risk classifier & approval token engine |
| **F-04** | `services/backend/app/db/` | SQLite connection, migrations, repositories |
| **F-05** | `services/backend/tests/` | Backend test suite |
| **F-06** | `apps/desktop/src/windows/main/` | Main chat window source |
| **F-07** | `apps/desktop/src/windows/hud/` | Floating orb / HUD window source |
| **F-08** | `apps/desktop/src/components/` | Shared React UI components |
| **F-09** | `apps/desktop/src/lib/` | Typed Tauri IPC wrappers (no secrets) |
| **F-10** | `apps/desktop/src/types/` | Frontend TypeScript type declarations/re-exports |

### 3.3 Extra Root Items (Present on Disk, Not Listed in `ARCHITECTURE.md` §4)

| Item | Assessment | Recommendation |
| :--- | :--- | :--- |
| `shared/` (`contracts.json`, `api_types.ts`, `README.md`) | Valuable single source of truth for typed cross-language contracts (explicitly requested in scaffold step). | **Keep** and add to `ARCHITECTURE.md` §4 (note: consider naming it `packages/contracts` or keeping `shared/`). |
| `config/aura.default.toml` | Clean non-secret default configuration template. | **Keep** and add to `ARCHITECTURE.md` §4. |
| `native/windows/`, `native/android/` | Duplicates intent of `apps/desktop/src-tauri/` and `apps/android/` (placeholder READMEs only). | **Decide:** Either keep as low-level OS helper folders (and document in §4) or remove later to avoid ambiguity with `src-tauri/` and `apps/android/`. |
| `scripts/README.md` | Standard developer tooling folder (placeholder only). | **Keep** and add to `ARCHITECTURE.md` §4. |
| `README.md`, `LICENSE`, `NOTICE`, `SECURITY.md`, `PRIVACY.md`, `.env.example` | Essential repository governance/hygiene files. | **Keep** and document briefly in `ARCHITECTURE.md` §4. |
| `apps/desktop/hud.html`, `index.html`, `package.json`, `tsconfig.json`, `vite.config.ts` | Required Vite multi-entry build files (implicit in §4). | **Keep** (standard for Vite). |
| `tests/{unit,integration,security}/` | Useful for cross-layer security/integration tests, but conflicts with §4 showing only `services/backend/tests/`. | **Decide:** Move backend unit tests into `services/backend/tests/` and either keep top-level `tests/security/` + `tests/integration/` (document in §4) or consolidate all under `services/backend/tests/`. |

---

## 4. Existing File Compatibility & Security Review

### 4.1 Compatible / Compliant Highlights
| File | Result | Notes |
| :--- | :---: | :--- |
| `apps/desktop/src-tauri/tauri.conf.json` | Pass | Dual windows (`main` + hidden transparent always-on-top `hud`), strict CSP (`default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'`), `bundle.active: false`. |
| `apps/desktop/src-tauri/capabilities/{main,hud}.json` | Pass (Stub) | Separate files, `core:default` only, **zero** `shell:allow-*` grants. |
| `apps/desktop/vite.config.ts` | Pass | Bound strictly to `127.0.0.1:5173`, multi-entry (`main`, `hud`). |
| `apps/desktop/tsconfig.json` | Pass | `strict: true`, `noUnusedLocals`, `noUnusedParameters`, `@shared/*` alias. |
| `backend/aura/main.py` | Pass (Stub) | Disables `/docs`, `/redoc`, `/openapi.json`; minimal `/health` returning `{"status":"ok"}`. |
| `backend/aura/config.py` | Partial | Locks `host` to `127.0.0.1`/`::1`, `cloud_enabled: Literal[False]`, `telemetry_enabled: Literal[False]`, `allow_shell_exec: Literal[False]`. **See Gap `G-02`.** |
| `backend/aura/auth.py` | Pass (Stub) | Constant-time `hmac.compare_digest`, fails closed when either token is empty. |
| `backend/aura/policy.py` | Pass (Stub) | Canonical SHA-256 `action_hash` (`sort_keys=True`), Tier 2/3 restricted to `main`. |
| `backend/aura/schemas.py` | Pass | `ConfigDict(extra="forbid")` on all Pydantic models. |
| `.gitignore` & `.env.example` | Pass | Strong secret/DB/model/audio exclusions; placeholders only, no real secrets. |
| `LICENSE` / `NOTICE` / `SECURITY.md` / `PRIVACY.md` | Pass | Official Apache-2.0 text; clean-room `NOTICE` (zero OpenUltron code or branding). |

### 4.2 Compatibility & Security Gaps Found (Pre-Phase 1)

| ID | File | Issue | Severity | Recommended Fix |
| :---: | :--- | :--- | :---: | :--- |
| **G-01** | `shared/contracts.json` | Missing `$defs` for `ApprovalPreview` and `HardwareStatus`, which **are** already defined in `shared/api_types.ts` and `backend/aura/schemas.py`. | Medium | Add both definitions to `shared/contracts.json` so all three contract files stay in lockstep. |
| **G-02** | `backend/aura/config.py` | `ollama_host: str` lacks loopback URL validation — setting `AURA_OLLAMA_HOST=http://0.0.0.0:11434` or an external URL would pass validation. | Medium | Add a Pydantic `@field_validator("ollama_host")` restricting scheme to `http`/`https` and host to `127.0.0.1`, `localhost`, or `::1`. |
| **G-03** | `backend/aura/db.py` | Schema omits items specified in `ARCHITECTURE.md` §3.4: `tool_proposals`, `approval_tickets`, `settings`, `memories_fts` (FTS5 virtual table), `memories.{sensitivity_tag,user_editable}`, and `paired_devices.last_seen`. Connection helper enabling `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON` not yet added. | Medium | Expand schema and add connection helper during Phase 2 migration setup. |
| **G-04** | `backend/aura/main.py` | Auth middleware (`auth.py`), `Host`/`Origin` check, request size caps, and rate limiting are not wired yet. | Low (Stub) | Acceptable while only minimal `/health` exists; **must** be wired before adding any privileged route in Phase 2. |
| **G-05** | `apps/desktop/src-tauri/capabilities/hud.json` | Currently identical to `main.json` (`["core:default"]`). | Low (Stub) | Safe for Phase 1 stub; ensure `hud.json` stays strictly narrower than `main.json` as IPC commands are added. |
| **G-06** | `apps/desktop/package.json` | Pinned major versions (`react@19.3.1`, `vite@8.4.6`, `typescript@7.1.2`, `@vitejs/plugin-react@6.4.0`, `vitest@5.1.2`) have **not** been resolved/peer-checked by `npm install` yet. | Low | Verify peer dependencies and `npm run build` during approved Phase 1 install. |
| **G-07** | `backend/pyproject.toml` | `packages = ["aura"]` and `testpaths = ["../tests"]` assume current `backend/aura/` and top-level `tests/` layout. | Medium (If Moved) | Update to `packages = ["app"]` and `testpaths = ["tests"]` if moving to `services/backend/app/`. |
| **G-08** | `README.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/MODULE_MAPPING.md`, `shared/README.md`, `shared/api_types.ts`, `backend/aura/schemas.py` | Cross-references hardcode `backend/aura/`, `apps/mobile/`, and `services/backend/app/` inconsistently (`MODULE_MAPPING.md` follows §4 `services/backend/app/`, while `README.md` and `IMPLEMENTATION_PLAN.md` reflect `backend/` and `apps/mobile/`). | Medium | Update all cross-references atomically in the same change as any move. |

---

## 5. Potential Risks of Moving Files

1. **Broken Python imports:** `backend/aura/main.py` and `backend/aura/policy.py` import `from aura.schemas import ...`. Moving to `services/backend/app/` requires updating those to `from app.api.schemas import ...` (or `from app.schemas import ...`) and updating `pyproject.toml` `packages = ["app"]`.
2. **Broken `pytest` discovery:** `backend/pyproject.toml` sets `testpaths = ["../tests"]`. Moving `tests/` breaks test discovery unless updated (`testpaths = ["tests"]`, or repo-root config for cross-layer tests).
3. **Broken Vite / TypeScript entry points:** Moving `apps/desktop/src/{App.tsx,main.tsx,hud.tsx}` into `src/windows/{main,hud}/` breaks `<script src="/src/main.tsx">` in `index.html`, `<script src="/src/hud.tsx">` in `hud.html`, and relative imports inside `main.tsx` (`./App`). Note: `vite.config.ts` and `tsconfig.json` `@shared/*` paths (`../../shared`) remain valid as long as `apps/desktop/` itself does not move.
4. **Cross-document link & path drift:** `README.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/MODULE_MAPPING.md`, `shared/README.md`, and code comments will point to stale paths if not updated together.
5. **Low risk right now (ideal timing):** Because **no Git history, no `.venv`, no `node_modules`, no compiled Rust `target/`, and no runtime data exist yet**, moving files now is far safer and cleaner than after Phase 1 installation.
6. **IDE / Antigravity open-editor tabs:** Minor risk of stale tabs pointing to old paths after moving.

---

## 6. Recommended Correction Options

- **Option A — Align Repository Strictly to `ARCHITECTURE.md` §4 (Recommended)**
  - Rename `backend/` → `services/backend/`, `backend/aura/` → `services/backend/app/`, split flat modules into `api/`, `core/`, `policy/`, `db/`, `providers/`, `tools/`, and add `services/backend/tests/`.
  - Rename `apps/mobile/` → `apps/android/`.
  - Organize `apps/desktop/src/` into `windows/main/`, `windows/hud/`, `components/`, `lib/`, `types/`.
  - Amend `ARCHITECTURE.md` §4 *only* to explicitly list the approved extra root items (`shared/`, `config/`, `scripts/`, `README.md`, `LICENSE`, `NOTICE`, `SECURITY.md`, `PRIVACY.md`, `.env.example`, and top-level `tests/security/` + `tests/integration/` if retained).
  - *Decision needed on `native/`:* keep (documented in §4) or remove duplicate placeholders.
- **Option B — Update `ARCHITECTURE.md` §4 to Match Current Layout**
  - Keep `backend/aura/` and `apps/mobile/` on disk and rewrite `ARCHITECTURE.md` §4 + `MODULE_MAPPING.md`.
  - Faster, but loses the clearer `services/backend/app/{api,core,db,policy,providers,tools}` layering already designed and documented across `ARCHITECTURE.md` and `MODULE_MAPPING.md`.

---

## 7. Safe, Step-by-Step Correction Plan (Option A — Awaiting Approval)

*Do NOT execute any step below until explicitly approved.*

1. **Confirm layout decisions:**
   - Confirm **Option A** (move to `services/backend/app/` and `apps/android/`).
   - Confirm whether to **keep** `shared/`, `config/`, `scripts/`, and top-level `tests/{integration,security}/` alongside `services/backend/tests/`.
   - Confirm whether to **keep or remove** `native/windows/` and `native/android/` placeholders.
2. **Reorganize backend (`services/backend/`):**
   - Move `backend/pyproject.toml` → `services/backend/pyproject.toml`; update `packages = ["app"]` and `testpaths`.
   - Move `backend/aura/` → `services/backend/app/` with subdirectories:
     - `app/api/schemas.py` (+ `__init__.py`)
     - `app/core/auth.py`, `app/core/config.py` (+ `__init__.py`)
     - `app/db/schema.py` (from `db.py`, + `__init__.py`)
     - `app/policy/approvals.py` (from `policy.py`, + `__init__.py`)
     - `app/providers/__init__.py`
     - `app/tools/__init__.py`
     - `app/main.py` and `app/__init__.py`
   - Update internal imports (`from app.api.schemas import ...`, etc.).
   - Create `services/backend/tests/` (moving `tests/unit/README.md` or placing backend unit tests there; keep cross-layer `tests/{integration,security}/` if chosen).
3. **Rename mobile placeholder:**
   - Move `apps/mobile/README.md` → `apps/android/README.md` and remove empty `apps/mobile/`.
4. **Reorganize desktop frontend (`apps/desktop/src/`):**
   - Move `src/main.tsx`, `src/App.tsx` → `src/windows/main/`.
   - Move `src/hud.tsx` → `src/windows/hud/`.
   - Create placeholder `README.md` or `.gitkeep` in `src/components/`, `src/lib/`, `src/types/`.
   - Update `<script>` paths in `apps/desktop/index.html` and `apps/desktop/hud.html`.
5. **Fix contract & validation gaps (`G-01`, `G-02`):**
   - Add `ApprovalPreview` and `HardwareStatus` to `shared/contracts.json`.
   - Add loopback URL validator on `ollama_host` in `app/core/config.py`.
6. **Synchronize documentation references (`G-08`):**
   - Update `README.md`, `docs/ARCHITECTURE.md` §4 (adding approved extra root folders), `docs/IMPLEMENTATION_PLAN.md`, `shared/README.md`, and `shared/api_types.ts` header comment.
7. **Verify structure (read-only) before Phase 1:**
   - Inspect final file tree and grep for stale `backend/aura` or `apps/mobile` references before approving Phase 1 toolchain setup.

---

**Status:** Stopped as instructed. Waiting for your approval before modifying any files or starting Phase 1.
