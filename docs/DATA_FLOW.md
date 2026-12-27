# Aura — Data Flow Documentation

- **Status:** Proposed (Pre-Implementation Review)
- **Date:** 2026-12-27
- **Related Docs:** [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY_MODEL.md](SECURITY_MODEL.md) · [PRIVACY_POLICY.md](PRIVACY_POLICY.md)

---

## 1. End-to-End Flow Overview

All core data flows remain **inside the Windows 11 PC** (`127.0.0.1` loopback and local disk). External flows are dotted/blocked by default and require explicit user opt-in.

```mermaid
flowchart TD
    User(["User (Text / Voice / Click)"]) --> UI["React UI (Main Chat or Floating HUD)"]
    UI -->|"Typed Tauri IPC"| Rust["Tauri 2 Rust Host (Attaches Session Token)"]
    Rust -->|"127.0.0.1 HTTP/SSE"| Auth["FastAPI Auth + Host/Origin Middleware"]
    Auth --> Orch["Conversation & Context Orchestrator"]

    Orch <-->|"Read/Write (Parameterized SQL)"| DB[("SQLite DB (Messages, Memories, Audit)")]
    Orch -->|"Hardware-Checked Prompt"| Router["LLM Provider Router"]

    Router -->|"Default (Local)"| Ollama["Ollama (127.0.0.1:11434)"]
    Router -.->|"Disabled by Default (Opt-In Only)"| Egress["Egress Guard + Redaction Preview"]
    Egress -.->|"Explicitly Approved"| Cloud["Future Cloud AI"]

    Ollama -->|"Raw Model Output (UNTRUSTED)"| Orch
    Orch -->|"Text Response Stream"| Auth
    Orch -->|"If Tool Proposed: Structured JSON"| Policy["Risk Classifier & Approval Engine"]
    Policy -->|"Preview + Risk Tier"| UI
    UI -->|"Explicit User Approve / Deny"| Rust
    Policy -->|"Verified Single-Use Ticket"| Tool["Allowlisted Non-Shell Tool Handler"]
    Tool -->|"Result (Redacted & Truncated)"| Orch
    Policy --> Audit[("Append-Only Audit Log")]
    Tool --> Audit
```

---

## 2. Detailed Sequence Flows

### 2.1 Normal Local Chat Flow (No Automation)

```mermaid
sequenceDiagram
    actor User
    participant UI as WebView (Main / HUD)
    participant Host as Tauri 2 Rust Host
    participant API as FastAPI (127.0.0.1)
    participant DB as SQLite
    participant LLM as Ollama (127.0.0.1:11434)

    User->>UI: Enter message
    UI->>Host: IPC send_message(conversation_id, text)
    Host->>API: POST /api/chat (Bearer session_token)
    API->>API: Verify token, Host, payload size
    API->>DB: Save user message (parameterized)
    API->>DB: Retrieve recent messages + FTS5 memories
    API->>API: Check hardware/provider availability & token budget
    API->>LLM: POST /api/chat (loopback, streamed)
    LLM-->>API: Stream tokens (untrusted output)
    API-->>Host: SSE token chunks
    Host-->>UI: IPC stream events
    UI-->>User: Render streaming response
    API->>DB: Save assistant message + token/latency stats
```

**Data lifetime:** Prompt and response remain local on the PC. No network interface other than loopback (`127.0.0.1`) is touched.

---

### 2.2 Risk-Based Automation / Tool Approval Flow

```mermaid
sequenceDiagram
    actor User
    participant UI as Main Window (or HUD for Tier 0/1)
    participant Host as Tauri 2 Rust Host
    participant API as FastAPI Policy Engine
    participant Tool as Allowlisted Tool Handler
    participant DB as SQLite Audit Log

    Note over API: Tool proposal arrives (API POST /api/tools/propose)
    API->>API: Validate tool name against static allowlist (unknown -> blocked + audited)
    API->>API: Validate arguments via Pydantic (extra="forbid") & sandbox path rules
    API->>API: Compute canonical SHA-256 action_hash (tool, canonical args, tier, nonce)
    API->>API: Deterministic PolicyEngine assigns Risk Tier (0-3)
    alt Tier 3 / Blocked / Invalid Surface
        API->>DB: Append tool_blocked audit event
        API-->>Host: status="blocked"
    else Tier 0 / Tier 1 Allowlisted Read-Only
        API->>Tool: Execute typed handler & record start/complete audit events
        API-->>Host: status="executed" + result
    else Tier 2 Sensitive (Main Window only)
        API->>DB: Save proposal (session_id=sha256(token), status=pending)
        API-->>Host: Return ApprovalPreview (redacted params, target, reversibility, expiry)
        User->>UI: Click Approve or Reject in Main Window (HUD commands rejected)
        UI->>Host: IPC aura_decide_approval (Rust hardcodes surface="main")
        Host->>API: POST /api/approvals/decide (Bearer session_token)
        API->>API: Verify session_id, surface, action_hash, expiry & revalidate path/args
        API->>DB: Atomically mark approved -> insert consumed ticket -> mark executed
        API->>Tool: Execute typed handler (O_CREAT|O_EXCL, no overwrite, no shell)
        Tool-->>API: Structured result
        API->>DB: Append redacted audit events (granted, started, completed/failed)
        API-->>Host: Return ApprovalDecisionResponse
    end
```

**Key guarantee:** If arguments change, the ticket expires, the ticket was already used, or Tier 2/3 confirmation is sent from the HUD/remote device, the backend **rejects execution** and logs the blocked attempt.

---

### 2.3 Local Voice Flow (STT & TTS — Optional)

```mermaid
sequenceDiagram
    actor User
    participant UI as Main / HUD (Visible Mic Indicator)
    participant Host as Tauri 2 Rust Host
    participant Voice as Local Voice Service (Backend)
    participant STT as whisper.cpp / faster-whisper
    participant TTS as Piper / Kokoro / SAPI

    User->>UI: Press Push-to-Talk / Hotkey
    UI->>UI: Show active recording indicator
    Host->>Voice: Stream PCM audio over loopback
    Voice->>STT: Transcribe locally (in-memory / ephemeral temp)
    STT-->>Voice: Transcript text
    Voice->>Voice: Zero / delete temporary audio buffer immediately
    Voice-->>UI: Display transcript (user can review before sending)
    Note over Voice,TTS: On assistant reply (if TTS enabled)
    Voice->>TTS: Synthesize reply text locally
    TTS-->>Host: PCM / WAV audio stream
    Host-->>User: Play audio locally
```

**Privacy guarantee:** Raw audio is **discarded immediately** after transcription unless the user explicitly chooses to save a recording. No audio leaves the PC.

---

### 2.4 Optional Future Cloud AI Flow (DISABLED BY DEFAULT)

1. User navigates to Settings → Providers → Cloud AI (off by default) and explicitly enables a provider.
2. User enters API key → **Tauri Rust host** writes it straight to **Windows Credential Manager** (never sent to React state after saving, never stored in SQLite).
3. On each outbound chat (or when switching a conversation to Cloud mode), the **Egress Guard**:
   - Strips internal secrets, audit logs, unapproved files, and hidden system paths.
   - Runs pattern checks for accidental secrets (API keys, private keys, password-like strings).
   - Displays a **Cloud Mode badge** (and optional full payload preview) before transmission.
4. Only the Rust/Backend HTTPS client contacts the configured endpoint over TLS 1.2+ with strict certificate verification.
5. An audit entry records `{timestamp, destination_host, approx_bytes, user_confirmed}` without logging API keys.

---

### 2.5 Future Android Companion Pairing & Sync Flow (DEFERRED)

1. Desktop pairing listener is **OFF** by default.
2. User enables pairing mode (2-minute window) in Desktop Main Window.
3. Desktop generates a temporary pairing token and displays a QR code containing the local address/port, token, and pinned TLS certificate fingerprint.
4. Android app scans QR, creates a device keypair inside **Android Keystore**, and sends an authenticated pairing request.
5. User verifies matching short confirmation code (SAS) on Desktop and picks the device's permission scope.
6. Desktop stores the device's public key and scope in `paired_devices` (SQLite) and establishes an mTLS-authenticated session for allowed operations only.
7. Revoking the device deletes/marks `revoked_at`, immediately closing active sockets and rejecting future requests.

---

## 3. Data Storage Locations (Storage-Aware Plan)

Based on [ENVIRONMENT_REPORT.md](ENVIRONMENT_REPORT.md), `C:\` has only **49.19 GB free** while `A:\` has **181.34 GB free**:

| Artifact | Recommended Location | Rationale |
| :--- | :--- | :--- |
| **Source code & docs** | `A:\Projects\Aura` | Already placed here |
| **Rust/Cargo caches (`CARGO_HOME`, `RUSTUP_HOME`)** | `A:\Dev\cargo` / `A:\Dev\rustup` | Avoids filling `C:\` during builds |
| **Ollama model weights (`OLLAMA_MODELS`)** | `A:\AuraModels\ollama` | Multi-GB weights must not sit on `C:\` |
| **Local STT / TTS model weights** | `A:\AuraModels\speech` | Keeps large static weights on `A:\` |
| **Aura SQLite DB & logs** | Configurable (`A:\AuraData` recommended, or `%LOCALAPPDATA%\Aura`) | Keeps `C:\` healthy and simplifies backup |
| **Secrets & API keys** | Windows Credential Manager (OS-managed vault) | OS-encrypted DPAPI storage; tiny footprint |
| **Future Android SDK / Gradle cache** | `A:\Dev\android-sdk` / `A:\Dev\gradle` | SDK + emulator easily exceed 15–25 GB |
| **Temporary audio buffers** | In-memory (preferred) or auto-purged app temp dir | Discarded immediately after STT |

---

## 4. Network & Port Map

| Service | Bind Address | Default Port | Exposed to LAN? | Auth Required? |
| :--- | :--- | :--- | :---: | :---: |
| **Aura FastAPI Backend** | `127.0.0.1` | Ephemeral (or configurable local port, e.g., `127.0.0.1:47821`) | **No** | **Yes** (ephemeral bearer token; `/health` minimal) |
| **Ollama Local Server** | `127.0.0.1` | `11434` (`OLLAMA_HOST=127.0.0.1:11434`) | **No** | Local loopback only (proxied via Aura backend) |
| **Future Android Bridge** | Disabled by default | Opt-in only (TLS/mTLS) | **Opt-in only** | **Yes** (mTLS per-device cert + scopes) |
| **Vite Dev Server (dev only)** | `127.0.0.1` | `5173` (dev only; not shipped in prod) | **No** | Dev only |
