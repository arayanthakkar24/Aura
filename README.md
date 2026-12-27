# Aura

A local-first, privacy-first personal AI assistant for Windows 11 desktop (with a planned paired Android companion in a later phase).

> **Status:** Phase 2 core desktop app implemented & verified (`MockProvider`, ephemeral bearer auth over stdin pipe, dual Main + HUD windows, SQLite foundation tested on disposable DBs; live storage stays session-only pending encryption decision `D-1`).

## Run Locally (Phase 2 — No AI Model Required)
```powershell
cd A:\Projects\Aura\apps\desktop
npm run tauri dev
```
The Tauri Rust host automatically spawns `services/backend/.venv/Scripts/python.exe -m app.server` on `127.0.0.1` and injects a fresh 256-bit bearer token over an anonymous stdin pipe.

## Principles
- **Local-first & zero paid API dependency:** Core chat, memory, and policies run locally on `127.0.0.1`.
- **Zero telemetry:** No analytics, tracking, or silent uploads.
- **Explicit approval by risk level:** Model output never executes shell commands directly.
- **Strict isolation:** No secrets in frontend code, SQLite settings, or Git. Windows Credential Manager / DPAPI will store sensitive credentials.
- **Hardware-aware AI:** Optional Ollama integration is gated by a compatibility check for this PC's 16 GB shared RAM / no-CUDA hardware, storing model weights on `A:\`.

## Repository Layout
```text
apps/desktop/           React + TypeScript + Vite + Tauri 2 Windows desktop shell
apps/android/           Placeholder for future paired Android companion app
services/backend/       Python + FastAPI loopback backend & SQLite persistence
  app/api/              Loopback REST/SSE routes & Pydantic schemas
  app/core/             Config, auth, egress guard, audit log
  app/providers/        LLM/STT/TTS adapters (Mock default; Ollama gated)
  app/policy/           Risk classifier & approval ticket engine
  app/tools/            Allowlisted non-shell tool handlers
  app/db/               SQLite schema, migrations & repositories
  tests/                Backend unit tests
shared/                 Shared typed API contracts (JSON Schema + TypeScript)
config/                 Non-secret default configuration templates
docs/                   Architecture, security, privacy, audit & planning docs
tests/                  Cross-layer integration/ and security/ test suites
scripts/                Placeholder for future approved developer scripts
```

## Documentation
- [Environment Report](docs/ENVIRONMENT_REPORT.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Security Model](docs/SECURITY_MODEL.md)
- [Privacy Policy](docs/PRIVACY_POLICY.md)
- [Data Flow](docs/DATA_FLOW.md)
- [Tech Stack](docs/TECH_STACK.md)
- [Implementation Plan](docs/IMPLEMENTATION_PLAN.md)
- [Reference Static Audit (OpenUltron)](docs/SECURITY_AUDIT.md) · [Module Mapping](docs/MODULE_MAPPING.md) · [Third-Party Licenses](docs/THIRD_PARTY_LICENSES.md)

## Security & Privacy
See [SECURITY.md](SECURITY.md) and [PRIVACY.md](PRIVACY.md).

## License
Licensed under the Apache License, Version 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
