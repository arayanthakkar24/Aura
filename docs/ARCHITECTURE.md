# Aura — System Architecture

- **Status:** Proposed (Pre-Implementation Review)
- **Date:** 2026-12-27
- **Target Platform:** Windows 11 desktop first (`x64`); Android companion deferred to a later phase
- **Environment Baseline:** See [ENVIRONMENT_REPORT.md](ENVIRONMENT_REPORT.md)
- **Related Docs:** [SECURITY_MODEL.md](SECURITY_MODEL.md) · [PRIVACY_POLICY.md](PRIVACY_POLICY.md) · [DATA_FLOW.md](DATA_FLOW.md) · [TECH_STACK.md](TECH_STACK.md)

---

## 1. Architectural Principles

1. **Local-First & Offline-Capable:** Core chat, memory, speech, and tool orchestration execute locally on the user's PC with zero paid API dependency and zero telemetry.
2. **Defense in Depth (Zero Trust Toward LLM Output):** Model output is treated as untrusted input. The LLM can only *propose* structured tool calls; deterministic backend code validates, classifies risk, enforces user approval, and executes allowlisted actions.
3. **Host-Mediated Trust Boundary:** The **Tauri 2 Rust host** manages OS integration, secure credential storage, multi-window capabilities, and backend sidecar lifecycle. The WebView frontend never holds backend master tokens, API keys, or unrestricted shell/filesystem access.
4. **Loopback Isolation by Default:** The Python/FastAPI backend and Ollama bind strictly to `127.0.0.1` (never `0.0.0.0`). LAN exposure is disabled by default and reserved solely for explicitly paired future Android companion workflows.
5. **Hardware-Aware AI Loading:** Because the development PC has **16 GB shared RAM (5.16 GB free at inspection)** and **no discrete GPU**, Aura performs a mandatory hardware compatibility check before enabling local LLM inference or downloading models, storing large weights on `A:\` (181 GB free) rather than `C:\` (49 GB free).
6. **Provider Agnosticism:** LLM inference, STT, TTS, and storage sit behind clean internal interfaces so providers (Ollama, optional future cloud, different speech engines) can be swapped or disabled without rewriting core logic.

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph WindowsPC["Windows 11 PC (Local Host - No LAN Exposure)"]
        subgraph UI["Presentation Layer (React + TypeScript + Vite)"]
            ChatWin["Main Window: Chat, Memory, Approvals & Settings"]
            HudWin["Floating Orb / HUD Window (Always-on-Top, Minimal Scope)"]
        end

        subgraph TauriHost["Desktop Shell & Trust Broker (Tauri 2 / Rust)"]
            IPC["Typed IPC Commands & Capability Enforcer"]
            Lifecycle["Sidecar Manager & Ephemeral Token Generator"]
            CredStore["Windows Credential Manager / DPAPI Bridge"]
            Hotkeys["Global Hotkeys, Tray Icon & Window Manager"]
        end

        subgraph Backend["Core Orchestration Backend (Python + FastAPI on 127.0.0.1)"]
            AuthMW["Auth, Host/Origin Check & Rate Limit Middleware"]
            API["REST / SSE / WebSocket API Router"]
            Orchestrator["Conversation & Context Orchestrator"]
            Policy["Risk Classifier & Approval Gate Engine"]
            ToolReg["Validated Tool Registry (Non-Shell Allowlist)"]
            Egress["Outbound Egress Guard (Default: DENY)"]
            Audit["Append-Only Security & Action Audit Log"]
            VoiceSvc["Local Voice Service (STT / TTS Adapters)"]
            LLMRouter["LLM Provider Router (Hardware Preflight Gate)"]
        end

        subgraph Storage["Local Persistence (A:\\ or AppData Policy)"]
            SQLite[("SQLite Database (WAL, FTS5, Local Memories & Approvals)")]
            LocalAudio["Ephemeral Audio Buffer (In-Memory / Auto-Purged)"]
            Models["Model Weights (A:\\AuraModels - Opt-In)"]
        end

        subgraph LocalAI["Local AI Engines (127.0.0.1 Only)"]
            Ollama["Ollama Server (127.0.0.1:11434 - Opt-In After Preflight)"]
            STT["Local STT (whisper.cpp / faster-whisper)"]
            TTS["Local TTS (Piper / Kokoro / Windows SAPI)"]
        end
    end

    subgraph FutureCloud["Optional Future Cloud AI (DISABLED BY DEFAULT)"]
        CloudAPI["User-Configured Remote LLM API (Explicit Opt-In + Redaction)"]
    end

    subgraph FutureAndroid["Future Android Companion (DEFERRED - NOT ACTIVE)"]
        AndroidApp["Android App (Explicitly Paired, mTLS / Revocable Key)"]
    end

    ChatWin <-->|"Tauri IPC (Least-Privilege Caps)"| IPC
    HudWin <-->|"Tauri IPC (Restricted HUD Caps)"| IPC
    IPC <-->|"Loopback HTTP/SSE + Ephemeral Session Token"| AuthMW
    Lifecycle -->|"Spawns & Injects Token via Stdin/Pipe"| Backend
    CredStore <-->|"OS-Protected Secrets"| TauriHost
    Hotkeys --> HudWin
    Hotkeys --> ChatWin

    AuthMW --> API
    API --> Orchestrator
    API --> Policy
    API --> VoiceSvc
    Orchestrator --> SQLite
    Orchestrator --> LLMRouter
    Orchestrator --> Policy
    Policy -->|"Requires Valid Single-Use Approval Token"| ToolReg
    ToolReg --> Audit
    Policy --> Audit

    LLMRouter -->|"Loopback Only"| Ollama
    Ollama -.-> Models
    LLMRouter -->|"Blocked Unless Opt-In"| Egress
    Egress -.->|"Explicitly Approved Requests Only"| CloudAPI

    VoiceSvc --> LocalAudio
    VoiceSvc --> STT
    VoiceSvc --> TTS

    AndroidApp -.->|"Future Opt-In Encrypted Pairing Bridge"| AuthMW
```

---

## 3. Component Responsibilities

### 3.1 Dual-Window Frontend (`React + TypeScript + Vite`)
Both UI modes are built from one React + TypeScript + Vite workspace using separate lightweight entry points (or routed views) bundled into Tauri 2:

1. **Normal Chat Window (`main`)**
   - Full conversation threads, streaming responses, markdown/code rendering.
   - Approval queue & rich risk-inspection dialogs (showing exact action, parameters, target path/app, reversibility, and risk tier).
   - Memory inspector (view, search, edit, export, and delete stored memories).
   - Settings, hardware compatibility dashboard, Ollama model manager, privacy egress controls, audit log viewer, and future Android pairing console.
2. **Floating Orb / HUD Window (`hud`)**
   - Frameless, transparent, always-on-top mini overlay toggled via global hotkey or system tray.
   - Displays assistant state (idle, listening, thinking, awaiting approval, speaking, error) and quick text/push-to-talk input.
   - Surfaces compact **approve/deny** cards for low-risk actions; **escalates high-risk approvals to the Main Window** so the user cannot accidentally mis-click destructive operations.
   - Receives a **strictly narrower Tauri capability file** than `main` (no direct settings mutation, no secret management, no file browser access).

**Why no secrets or direct backend tokens in the frontend:**
The WebView communicates exclusively through typed Tauri IPC commands (`invoke`). The Rust host attaches the ephemeral backend bearer token when proxying requests to FastAPI on `127.0.0.1`. This eliminates XSS-to-API-token leakage and browser CORS exposure.

### 3.2 Tauri 2 Desktop Shell (`Rust`)
- **Single-instance enforcement** & system tray integration.
- **Window lifecycle & focus management** for `main` and `hud` windows (including click-through toggle when the HUD is idle).
- **Sidecar lifecycle manager:** Spawns the Python/FastAPI backend bound to `127.0.0.1` on an ephemeral or configured local port, generates a CSPRNG per-session bearer token (32+ bytes), delivers it over stdin/anonymous pipe (never CLI args or `.env`), monitors health, and shuts down cleanly on exit.
- **OS security bridge:** Stores/retrieves optional future API keys, DB master key (if SQLCipher is enabled), and device pairing identity keys in **Windows Credential Manager / DPAPI**.
- **Hardware probe bridge:** Reads RAM, free disk on `A:\` vs `C:\`, CPU, and GPU status to gate local AI features.
- **Future global hotkey / push-to-talk capture** with visible active-mic indicator (no stealth listening).

### 3.3 Core Backend (`Python + FastAPI`)
- **Strict loopback binding:** `127.0.0.1:<port>` only.
- **Authentication & request hardening middleware:**
  - Validates the per-session bearer token on all privileged routes.
  - Validates `Host` header against `127.0.0.1` / `localhost` (mitigates DNS rebinding).
  - Enforces strict CORS (deny cross-origin browser requests by default; Tauri Rust proxy handles calls server-side).
  - Applies request size limits, timeouts, and rate limiting.
  - Separates unprivileged `/health` (returns minimal `{ "status": "ok" }` with no version/hardware/data leaks) from all privileged routes.
- **Conversation & Memory Orchestrator:** Manages session context, token budgets (crucial for 1B–3B small-context local models), memory retrieval, and prompt assembly.
- **LLM Provider Router:** Implements a uniform adapter interface (`LocalOllamaProvider`, future `DisabledByDefaultCloudProvider`, and `MockProvider` for testing without downloading models). Runs the **hardware compatibility preflight** before activating Ollama or pulling a model.
- **Risk-Based Policy & Approval Engine:** Classifies every proposed tool call into a risk tier (`Tier 0`–`Tier 3`), generates canonicalized action previews, issues short-lived single-use approval tickets bound to the exact SHA-256 hash of `(tool, canonical_args, risk_tier, nonce)`, and verifies those tickets in backend code immediately before execution.
- **Validated Tool Registry (`app/tools/`):** Static allowlist of strongly typed Pydantic (`extra="forbid"`) tools (`aura.get_status`, `aura.get_local_time`, `aura.get_app_info`, `aura.read_sandbox_file`, `aura.create_sandbox_file`, and policy-blocked Tier 3 placeholder `aura.delete_system_data`). Zero dynamic imports, `eval`/`exec`, or shell execution.
- **Approval Engine (`app/approval/`):** Manages canonical action hashing, session-bound proposals (SHA-256 digest of bearer token; never raw token), short-lived single-use tickets, atomic DB consumption, pre-execution argument/path revalidation, and Main-Window-only gating for Tier 2+.
- **Append-Only Audit Logger (`app/audit/`):** Redacts secret-like keys, bearer tokens, long hex values, and file `content` before persisting into encrypted SQLCipher `audit_events`. Protected against ordinary app `UPDATE`/`DELETE` via SQLite `BEFORE UPDATE`/`BEFORE DELETE` triggers (not cryptographically tamper-proof against an attacker holding the DB key).
- **Outbound Egress Guard:** Centralizes any outbound HTTP client creation; denies external hosts by default (except explicitly configured future cloud provider when toggled on by the user, or user-triggered model pulls in Ollama).
- **Local Voice Service:** Optional adapters for local STT (`whisper.cpp` or `faster-whisper`) and local TTS (`Piper` / `Kokoro` / Windows SAPI offline). Audio stays in memory or short-lived temp files wiped immediately after transcription unless the user explicitly chooses to save a recording.
- **Append-Only Audit Logger:** Records every tool proposal, approval/denial decision, execution outcome, provider invocation, and future cloud egress event (with sensitive content redacted by default).

### 3.4 Local Database (`SQLite`)
- Stored locally on disk in a dedicated Aura data directory (configurable between `%LOCALAPPDATA%\Aura\data` and `A:\AuraData` — recommend `A:\` given `C:\` has 49 GB free).
- **WAL mode**, foreign keys enforced (`PRAGMA foreign_keys = ON`), strict parameterized queries everywhere.
- Core tables (logical schema, not yet implemented):
  - `conversations`, `messages`
  - `memories` (with `source`, `created_at`, `updated_at`, `sensitivity_tag`, `user_editable`, plus FTS5 virtual table for fast local search without heavy vector RAM overhead)
  - `tool_proposals`, `approval_tickets`, `audit_events`
  - `paired_devices` (future Android companion: device ID, public key, scope, paired timestamp, last seen, `revoked_at`)
  - `settings` (non-secret preferences only; **no API keys or tokens** in SQLite)
- **Encryption at rest (`D-1` RESOLVED):** **SQLCipher 4.22.0 community (AES-256)** via `sqlcipher3==0.7.0` with a 256-bit key stored in **Windows Credential Manager** (`Aura/DatabaseKey/v1`) and delivered over the anonymous `stdin` pipe from the Tauri Rust host. No fallback to plaintext `sqlite3`.

### 3.5 Local AI & Voice Layer (Opt-In After Preflight)
- **Ollama** is **not** installed yet and will only be integrated after hardware compatibility passes:
  - Target bind: `OLLAMA_HOST=127.0.0.1:11434` (never `0.0.0.0`).
  - Target storage: `OLLAMA_MODELS=A:\AuraModels\ollama` to protect `C:\`.
  - Recommended baseline given **16 GB RAM / Ryzen 7 7730U / no CUDA**: `1B–3B` quantized (`Q4_K_M`) models; optional `4B–7B` only with low context (`2048–4096`) and a warning about free RAM.
- **Speech engines:** Selected as optional plug-ins with lazy loading so idle Aura stays light on RAM. Unload idle STT/TTS/LLM models after configurable inactivity timeouts.

### 3.6 Future Android Companion Architecture (Deferred)
Not implemented in Phase 1, designed now so core interfaces stay clean:
- **Zero exposure by default:** Desktop listener for mobile pairing stays *off* until the user enables it.
- **Explicit pairing:** Out-of-band QR code handshake (short-lived ephemeral pairing secret + pinned TLS certificate fingerprint or mTLS/Noise-style mutual auth).
- **Scoped, revocable identity:** Each Android device gets its own asymmetric keypair, permission scope (e.g., chat + view approvals, *not* Tier 3 destructive execution without desktop confirmation), and instant one-click revocation from the desktop UI.
- **Transport:** Local LAN over TLS (mTLS) or user-managed private overlay VPN (e.g., WireGuard / Tailscale) — never unauthenticated HTTP and never public port forwarding.

---

## 4. Planned Repository Structure

```text
a:\Projects\Aura\
├── docs/                       # Architecture, security, privacy, stack, audit & review docs
├── apps/
│   ├── desktop/                # React + TypeScript + Vite + Tauri 2 shell
│   │   ├── index.html          # Main window Vite entry point
│   │   ├── hud.html            # Floating orb/HUD Vite entry point
│   │   ├── src/
│   │   │   ├── windows/
│   │   │   │   ├── main/       # Full chat, memory, approvals, settings
│   │   │   │   └── hud/        # Floating orb / HUD overlay
│   │   │   ├── components/     # Shared React UI components
│   │   │   ├── lib/            # Typed Tauri IPC wrappers (no secrets)
│   │   │   └── types/          # Frontend TypeScript types & re-exports
│   │   └── src-tauri/          # Rust host, capabilities, sidecar & credential bridge
│   └── android/                # Deferred future companion app (Phase 6 placeholder)
├── services/
│   └── backend/                # Python + FastAPI core service
│       ├── pyproject.toml      # Pinned backend package config
│       ├── app/
│       │   ├── api/            # Loopback REST/SSE routes & Pydantic schemas
│       │   ├── core/           # Config, auth, egress guard, audit log
│       │   ├── providers/      # Ollama, disabled cloud stub, STT/TTS adapters
│       │   ├── policy/         # Deterministic risk classifier & approval helpers
│       │   ├── approval/       # Proposal store, single-use ticket manager & execution gate
│       │   ├── audit/          # Append-only redacted audit logger (SQLCipher triggers)
│       │   ├── tools/          # Static allowlisted non-shell tool registry & sandbox tools
│       │   └── db/             # SQLCipher schema v2, connection, migrations, repositories
│       └── tests/              # Backend unit tests
├── shared/                     # Shared typed API contracts (contracts.json, api_types.ts)
├── config/                     # Non-secret default configuration templates
├── scripts/                    # Placeholder for future approved developer scripts
├── tests/
│   ├── integration/            # Cross-layer integration tests
│   └── security/               # Security & policy verification tests
├── README.md
├── LICENSE                     # Apache License 2.0
├── NOTICE                      # Clean-room attribution notice
├── SECURITY.md
├── PRIVACY.md
├── .env.example                # Placeholder-only environment template
└── .gitignore                  # Excludes .env, *.db, *.gguf, keys, logs, audio
```

---

## 5. Phased Implementation Roadmap (Awaiting Approval)

1. **Phase 0 — Design & Approval (Current):** Review architecture, security model, privacy policy, data flow, and tech stack docs. No code or installs yet.
2. **Phase 1 — Toolchain Setup & Repo Skeleton:** After approval, initialize Git + `.gitignore`, install required missing build tools (VS C++ Build Tools, Rust/Cargo with `CARGO_HOME`/`RUSTUP_HOME` on `A:\`), patch Python 3.11.x, scaffold Tauri 2 + React + FastAPI with a `MockProvider` (no LLM download yet).
3. **Phase 2 — Core Chat, Auth, SQLite & Dual UI:** Wire Tauri IPC → loopback FastAPI with ephemeral token auth, SQLite persistence, normal chat window, and floating orb/HUD window.
4. **Phase 3 — Hardware Preflight & Opt-In Ollama:** Add hardware checker, optional Ollama integration bound to `127.0.0.1` storing models on `A:\`, small quantized model benchmark, and context-window/RAM guardrails.
5. **Phase 4 — Policy Engine, Risk-Based Approvals & Safe Tools:** Implement single-use backend approval tickets, audit log viewer, and narrowly scoped read-only/low-risk tools first.
6. **Phase 5 — Local STT/TTS & Optional Cloud Adapter:** Add lazy-loaded local voice engines with visible indicators; add disabled-by-default cloud provider interface with outbound preview/redaction.
7. **Phase 6 — Android Companion (Later):** Install Android SDK (`A:\`) and JDK 21 patch; implement paired, revocable mTLS companion app.

---

## 6. Key Architectural Risks & Unresolved Decisions

| ID | Topic | Risk / Trade-off | Status / Options to Decide |
| :--- | :--- | :--- | :--- |
| **R-1** | **RAM & CPU Contention** | 16 GB shared RAM (~5.16 GB free at inspection) + no CUDA means simultaneous LLM + STT + TTS + WebView + IDE could trigger paging/sluggishness. | Mitigate via lazy loading, idle unload timeouts, small 1B–3B models, and mandatory preflight check. |
| **R-2** | **Disk Pressure on `C:\`** | Only 49.19 GB free on `C:\`. VS Build Tools, Rust, Ollama models, and future Android SDK could fill `C:\`. | Place `CARGO_HOME`, `RUSTUP_HOME`, `OLLAMA_MODELS`, Aura DB, and Android SDK on `A:\`. |
| **D-1** | **SQLite Encryption at Rest** | Resolved via **SQLCipher 4.22.0 community (AES-256)** (`sqlcipher3==0.7.0`) with key in Windows Credential Manager (`Aura/DatabaseKey/v1`). | Resolved |
| **D-7** | **Automation Scope** | Initial safe allowlist implemented in Prompt 6 (`get_status`, `get_local_time`, `get_app_info`, `read_sandbox_file`, Tier 2 `create_sandbox_file` inside `<data_dir>/sandbox`; Tier 3 `delete_system_data` blocked). | Resolved (Initial Set) |
| **D-2** | **Backend Packaging** | Distributing Python + FastAPI with Tauri requires deciding how the sidecar runs (dev venv vs bundled PyInstaller/embedded Python). | Start with dev `.venv` in Phase 1–2; evaluate embedded Python / PyInstaller / Nuitka before release packaging. |
| **D-3** | **Local TTS Engine & License** | Original `rhasspy/piper` (MIT) vs newer GPL-3.0-or-later forks (`piper1-gpl`) vs `Kokoro-82M` (Apache-2.0) vs Windows SAPI. | Verify licensing & CPU latency before selecting default TTS. |
| **D-4** | **Memory Retrieval Strategy** | Heavy embedding/vector DBs consume RAM and disk. | Recommend starting with **SQLite FTS5** (zero extra model RAM); make lightweight local embeddings opt-in later. |
| **D-5** | **Global Hotkey & HUD UX** | Always-on-top overlays can steal focus or conflict with fullscreen apps/games. | Decide default hotkey combo, click-through behavior, and auto-hide rules. |
| **D-6** | **Android Transport Strategy** | Direct LAN mTLS works only on the same Wi-Fi; remote access requires VPN/relay. | Decide whether Phase 6 targets LAN-only mTLS first or recommends WireGuard/Tailscale for off-LAN use. |
| **D-7** | **Automation Scope** | What concrete actions should Aura support first (e.g., local file search, app launch, calendar/notes)? | User to approve an explicit initial allowlist before any tool code is written. |
| **R-3** | **Outdated Base Runtimes** | Python `3.11.0` and Oracle JDK `21.0.1` lack later security patches. | Upgrade patch versions (with user approval) before running production dependencies. |
