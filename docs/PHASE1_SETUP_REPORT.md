# Aura — Phase 1 Setup & Verification Report

- **Date:** 2026-12-27 (Local time, IST / UTC+05:30)
- **Workspace:** `A:\Projects\Aura`
- **Status:** Phase 1 **Fully Complete & Verified** (`cargo check`, `tsc`, `vite build`, backend imports, and `pytest` all clean)
- **Next Phase Status:** **Phase 2 / Prompt 5 NOT started.** Waiting for user review and approval.

---

## 1. Environment Before & After Phase 1

| Item | Before Phase 1 | After Phase 1 |
| :--- | :--- | :--- |
| **OS / Architecture** | Windows 11 Home Single Language `26H2` (`10.0.26300.10075`, 64-bit `x64`) | Unchanged |
| **Disk Free — `C:\`** | `41.97 GB` / `240.73 GB` *(rechecked immediately before VS install: `42.22 GB`)* | **`36.95 GB`** / `240.73 GB` *(~5.27 GB net used)* |
| **Disk Free — `A:\`** | `181.34 GB` / `234.37 GB` | **`179.29 GB`** / `234.37 GB` *(~2.05 GB net used for Rust + caches + deps + target)* |
| **Python (`3.11.x`)** | `Python 3.11.0` (`python` shadowed by MS Store alias) | **`Python 3.11.9`** (`pip 26.2.1`, `py -3.11` → `3.11.9`) |
| **Node.js / npm** | `v26.7.0` / `11.19.0` (via `nvm-windows`) | Unchanged (already ready) |
| **Git** | `2.55.0.windows.3` (no repo in Aura) | Initialized `main` branch + baseline commit `6e108f8` |
| **Rust / Cargo / Rustup** | **Missing** | **`rustc 1.101.0`**, **`cargo 1.101.0`**, **`rustup 1.29.3`** (`stable-x86_64-pc-windows-msvc`) |
| **VS 2022 Build Tools** | **Missing** (redistributables only) | **`17.14.47`** (`MSVC 14.44.35207`, `cl.exe 19.44.35230` x64) |
| **Windows 11 SDK** | **Missing** | **`10.0.26100.0`** |
| **Backend `.venv`** | Missing | Created (`services/backend/.venv`, Python `3.11.9`, exact pinned deps) |
| **Desktop `node_modules`** | Missing | Installed (48 packages + `package-lock.json`, 0 vulnerabilities) |

---

## 2. Official Installation Sources & Integrity Verification

| Tool | Version | Official Source | Verification | Exit Code |
| :--- | :--- | :--- | :--- | :---: |
| **Python 3.11.9** | `3.11.9` | `https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe` | SHA-256 matched `5EE42C4EEE1E6B4464BB23722F90B45303F79442DF63083F05322F1785F5FDDE` | `0` |
| **Rustup** | `1.29.3` | `https://static.rust-lang.org/rustup/archive/1.29.3/x86_64-pc-windows-msvc/rustup-init.exe` | SHA-256 matched `38027D51D69A5D05493627A0634DBEA52D6CD793C8F072D2373D3F4163EEC7DB` | `0` |
| **VS 2022 Build Tools** | `17.14.47` | `https://download.microsoft.com/download/8a6bab7a-9b95-4f2e-a959-007365cb3d37/4d08b177-c0d6-4be8-bb36-12e202b63a4b/vs_BuildTools.exe` | SHA-256 matched `DE480153078779146CADDA957CF99C535A54FAF6EC23BD7BD8B419DE8C55B929` + Authenticode `Valid` (`Microsoft Corporation`) | `0` |

**Python `3.11.x` Release Verification Note:**
- Checked `https://www.python.org/ftp/python/` and `endoflife.date/api/python.json` directly:
  - Latest Python 3.11.x release overall: **`3.11.18`** (`2026-10-25`, security-fixes-only phase; EOL `2027-10-31`).
  - **Latest official Windows `.exe` binary installer for 3.11:** **`3.11.9`** (`2024-04-02`). Releases `3.11.10`–`3.11.18` have no official `python.org` Windows `.exe` binaries (source-only).
  - *For future reference only (not installed):* Python `3.12.10` (`2025-04-08`) and `3.13.17` (`2026-10-21`) ship official Windows binaries and are compatible with `requires-python = ">=3.11,<3.14"`.

---

## 3. Storage & Persistent Environment Paths

Existing unrelated files in `A:\Dev` were left completely untouched. Only isolated subfolders were created:

- `CARGO_HOME=A:\Dev\cargo` *(User env var — persistent)*
- `RUSTUP_HOME=A:\Dev\rustup` *(User env var — persistent)*
- `CARGO_TARGET_DIR=A:\Dev\AuraBuild\target` *(User env var — persistent)*
- `A:\Dev\cargo\bin` *(added to User `PATH` — persistent)*
- `pip` cache: `A:\Dev\pip-cache`
- `npm` cache: `A:\Dev\npm-cache`
- VS 2022 Build Tools: `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools` (workload: `Microsoft.VisualStudio.Workload.VCTools --includeRecommended --norestart` only)
- Windows 11 SDK: `C:\Program Files (x86)\Windows Kits\10\Include\10.0.26100.0`

---

## 4. Git Status & Baseline Commit

- **Branch:** `main`
- **Author Identity (pre-existing):** `Arayan <thakkara24@gmail.com>`
- **`.gitignore` Verified Before Staging:** Confirmed exclusions for `.env`, `.env.*` (except `.env.example`), `*.key`, `*.db*`, `logs/`, `*.gguf`, `*.onnx`, `.venv/`, `node_modules/`, `target/`, `apps/desktop/src-tauri/target/`, `apps/desktop/src-tauri/gen/schemas/`, `apps/desktop/dist/`.
- **Baseline Commit:** `6e108f8` — `chore: initial Aura repository scaffold aligned with ARCHITECTURE.md` (`60` files, zero secrets/artifacts).
- **Untracked Lockfiles Generated During Phase 1 (not committed yet):**
  - `apps/desktop/package-lock.json`
  - `apps/desktop/src-tauri/Cargo.lock`
  - *(This report `docs/PHASE1_SETUP_REPORT.md` will also show untracked until reviewed/committed.)*

---

## 5. Python Backend Environment (`services/backend/.venv`)

- **Interpreter:** `Python 3.11.9`
- **Install command:** `pip install --cache-dir A:\Dev\pip-cache --no-input -e .[dev]` (exact pins preserved)
- **Pinned Direct Dependencies Installed:**
  - `fastapi==0.169.0`, `uvicorn==0.58.0`, `pydantic==2.14.4`, `pydantic-settings==2.16.4`
  - Dev: `httpx==0.29.0`, `pytest==9.2.0`, `ruff==0.17.8`
  - Editable package: `aura-backend==0.1.0`
- **Note (transitive dependency):** `fastapi==0.169.0` pulls `opentelemetry-api==1.46.2` transitively (API interface package only; no exporter or telemetry SDK configured).
- **Import Check:** `app.main`, `app.core.config`, `app.core.auth`, `app.api.schemas`, `app.db.schema`, `app.policy.approvals` imported cleanly. `AuraSettings()` verified defaults: `host='127.0.0.1'`, `port=47821`, `provider='mock'`, `ollama_host='http://127.0.0.1:11434'`, `cloud_enabled=False`, `telemetry_enabled=False`, `allow_shell_exec=False`.
- **`pytest` Result:** Ran cleanly against `testpaths = ["tests"]` — `collected 0 items` (**exit code `5`**, expected because no test `.py` files exist yet).

---

## 6. Desktop Frontend Dependencies & Audit (`apps/desktop/`)

- **Pre-install Peer & Script Review:** Direct peer ranges compatible across all 10 packages; zero `preinstall`/`install`/`postinstall` lifecycle scripts on direct packages.
- **Install:** `npm install --cache A:\Dev\npm-cache --no-audit --no-fund` (**NO** `--force`, **NO** `--legacy-peer-deps`) → **`added 48 packages`**, exit code `0`, generated `package-lock.json`.
- **`npm audit`:** **`found 0 vulnerabilities`** (exit code `0`).
- **TypeScript (`npx tsc --noEmit`):** **Pass** (exit code `0`).
- **Vite Production Build (`npm run build`):** **Pass** (exit code `0`, `vite v8.4.6`, built in `272ms`):
  - `dist/index.html` (`0.39 kB`), `dist/hud.html` (`0.40 kB`), `dist/assets/hud-*.js`, `dist/assets/main-*.js`, `dist/assets/jsx-runtime-*.js`.
  - *Minor Warning:* Vite 8 warns that `__dirname` in `vite.config.ts:14:26` should be updated to `import.meta.dirname` for future `configLoader: 'native'` defaults.

---

## 7. Rust / Tauri Verification (`apps/desktop/src-tauri/`)

- **Initial Run (before icon):** Exit code `101` — all `377` crates locked and compiled cleanly against MSVC `14.44.35207` + Windows 11 SDK `10.0.26100.0`, stopping only because `apps/desktop/src-tauri/icons/icon.ico` was missing.
- **Original Icon Created (approved):**
  - Path: `apps/desktop/src-tauri/icons/icon.ico` (`65,675` bytes, SHA-256 `4ACFA8E922E5CF8B96BD17385BB00EED2B2A96EFCD6DD064C69A95110F2F6E07`)
  - Design: Original procedural Aura orb on a dark rounded squircle with subtle cyan/indigo halo, orbital ring, and specular highlight — zero third-party logos or branding.
  - Resolutions: `16×16`, `24×24`, `32×32`, `48×48`, `64×64`, `128×128`, `256×256` (7 entries, 32-bit ARGB PNG-in-ICO, generated via built-in .NET `System.Drawing` — zero extra packages installed).
- **Re-run Command:** `cargo check` (with `CARGO_HOME=A:\Dev\cargo`, `RUSTUP_HOME=A:\Dev\rustup`, `CARGO_TARGET_DIR=A:\Dev\AuraBuild\target`)
- **Result:** **PASS — Exit code `0`** (`Finished dev profile [unoptimized + debuginfo] target(s) in 21.09s`, zero compiler errors or warnings).

---

## 8. Other Warnings / Open Items

1. **Vite 8 `__dirname` deprecation warning** in `apps/desktop/vite.config.ts` (non-blocking; switch to `import.meta.dirname` in Phase 2).
2. **`pip` inside `.venv`** is `24.0` (bundled by Python `3.11.9`); optional upgrade notice to `26.3.1` left untouched to avoid unapproved changes.
3. **Python `3.11.9` vs `3.12`/`3.13`:** Python `3.11.x` Windows binaries stopped at `3.11.9` (April 2024); consider evaluating Python `3.12.10` or `3.13.17` later if newer Windows binary security patches are desired.
4. **Untracked Phase 1 files (awaiting review before commit):** `apps/desktop/package-lock.json`, `apps/desktop/src-tauri/Cargo.lock`, `apps/desktop/src-tauri/icons/icon.ico`, `docs/PHASE1_SETUP_REPORT.md`.
5. **Existing `C:\` space:** `36.95 GB` free — keep all future model weights and caches strictly on `A:\`.

---

## 9. Policy Confirmations

- **No Ollama or AI models** installed or downloaded (using `MockProvider`).
- **No Android SDK or Android Studio** installed.
- **No paid services, API keys, or real secrets** added.
- **No Windows Defender, firewall, or OS security settings** disabled or weakened.
- **No OpenUltron code, logos, or branding** copied.
- **Phase 2 / Prompt 5 has NOT started.** Stopped for your review and approval.
