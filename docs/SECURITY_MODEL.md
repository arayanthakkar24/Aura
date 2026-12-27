# Aura — Security Model & Threat Analysis

- **Status:** Proposed (Pre-Implementation Review)
- **Date:** 2026-12-27
- **Related Docs:** [ARCHITECTURE.md](ARCHITECTURE.md) · [PRIVACY_POLICY.md](PRIVACY_POLICY.md) · [DATA_FLOW.md](DATA_FLOW.md)

---

## 1. Security Posture & Design Goals

Aura is a **local-first, privacy-first personal AI assistant** designed to operate with **least privilege**, **fail-closed defaults**, and **explicit human authorization** for every consequential action.

Core security invariants:
1. **No direct LLM-to-shell execution** — Model output is always untrusted data.
2. **Backend-enforced authorization** — The frontend UI collects intent; only the Python backend validates and authorizes execution.
3. **Zero LAN exposure by default** — Both FastAPI and Ollama bind exclusively to `127.0.0.1`.
4. **No secrets in frontend bundles, SQLite settings, CLI args, or Git.**
5. **Default-deny egress** — No silent uploads of screenshots, files, memories, or voice recordings.
6. **Fail closed** — Missing auth token, invalid schema, expired approval ticket, or unknown tool always denies execution.

---

## 2. Trust Boundaries

```mermaid
flowchart LR
    T0["Untrusted External Input: Web/Files/Docs/LLM Output"] -->|"Sanitize & Parse"| T1["Frontend WebView (Main & HUD Windows - No Secrets)"]
    T1 -->|"Typed Tauri IPC (Least-Privilege Caps)"| T2["Trusted Host Broker: Tauri 2 Rust Process"]
    T2 -->|"Loopback HTTP/SSE + Ephemeral Session Token"| T3["Trusted Core: Python FastAPI Backend (127.0.0.1)"]
    T3 -->|"Parameterized SQL"| T4["Local Storage: SQLite + Audit Log"]
    T3 -->|"Validated Non-Shell Tool Call + Approval Ticket"| T5["OS Actions / Local Files (Allowlisted Only)"]
    T2 -->|"OS Vault API"| T6["Windows Credential Manager / DPAPI"]
    T3 -.->|"Blocked by Default (Opt-In Egress Guard)"| T7["External Cloud APIs (Future, Disabled)"]
    T8["Paired Android Device (Future, mTLS + Revocable)"] -.->|"Authenticated & Scoped"| T3
```

| Boundary | Assumption | Protection Mechanism |
| :--- | :--- | :--- |
| **LLM Output → Backend** | Fully untrusted (susceptible to prompt injection & hallucination) | Strict JSON schema validation (Pydantic), tool allowlist, zero `eval`/`exec`/`shell=True`, risk engine |
| **External Files / Text → LLM** | Potentially adversarial (indirect prompt injection) | Delimited untrusted-data framing; tools still require backend policy + user approval regardless of prompt contents |
| **WebView (Main / HUD) → Tauri Rust** | Compromisable (e.g., dependency XSS) | Tauri 2 per-window **capabilities** (HUD narrower than Main), strict CSP, no raw secret exposure, no Node integration |
| **Local Browser / Other Local Processes → FastAPI** | Untrusted local caller | Per-session CSPRNG bearer token (32+ bytes), strict `Host` header check, CORS disabled for arbitrary origins, loopback bind only |
| **Network / LAN → PC** | Hostile | Bind to `127.0.0.1` only; no UPnP/port forwarding; Windows Firewall rules respected; future Android server off by default |
| **Future Cloud API** | External third party | Disabled by default; explicit opt-in; egress preview & redaction; API keys only in Windows Credential Manager |
| **Future Android Companion** | Lost/stolen/compromised device risk | Explicit QR pairing, per-device asymmetric keypair (mTLS), scoped permissions, instant desktop revocation |

---

## 3. Authentication & Loopback API Security

### 3.1 Ephemeral Session Authentication
- When Tauri launches the FastAPI sidecar, Rust generates a cryptographically secure random bearer token (`>= 256 bits`, OS CSPRNG) and passes it to Python over **stdin or anonymous inherited pipe** (never command-line arguments, which are visible to local process inspection, and never written to disk/logs).
- Every **privileged route** (chat, memory, settings, approvals, tools, voice, audit, device pairing) requires `Authorization: Bearer <session_token>` verified using constant-time comparison (`hmac.compare_digest`).
- Unauthenticated `/health` exposes only `{"status": "ok"}` (no versions, paths, user info, or model list).
- The WebView does **not** hold the master bearer token; it calls typed Tauri IPC commands, and the Rust host forwards authenticated requests to `127.0.0.1`.

### 3.2 Additional Loopback Hardening
- **Bind address:** Explicitly `127.0.0.1` (and `::1` only if explicitly configured; never `0.0.0.0` or `::`).
- **Ollama binding:** Launch/configure with `OLLAMA_HOST=127.0.0.1:11434`. Verify at preflight that Ollama is not bound to `0.0.0.0`.
- **DNS rebinding defense:** Reject requests whose `Host` header does not match `127.0.0.1:<port>` or `localhost:<port>`.
- **CSRF / Cross-Origin defense:** Reject unexpected `Origin` headers; do not enable wildcard CORS (`*`).
- **Timeouts & size caps:** Limit request body sizes (prevent RAM exhaustion on a 16 GB PC), enforce per-request timeouts, and rate-limit auth failures.
- **No stack traces in responses:** Return structured error codes without filesystem paths or environment dumps.

---

## 4. Secret & Credential Management

- **Forbidden locations:**
  - React/TypeScript/Vite source or `VITE_*` environment variables (compiled publicly into bundle).
  - SQLite `settings` or message tables.
  - Plaintext `.env` files committed to Git, logs, crash dumps, or audit records.
- **Required storage:**
  - **Windows Credential Manager / DPAPI** (accessed through Rust host using OS vault APIs) for:
    - Future optional cloud provider API keys.
    - SQLCipher 4 AES-256 database encryption key (`Aura/DatabaseKey/v1`, DPAPI-protected via Windows Credential Manager `CredReadW`/`CredWriteW` FFI in Rust; piped over anonymous `stdin` to `app/server.py`, zero fallback to plaintext `sqlite3`).
    - Future desktop TLS/pairing root private key.
- **Redaction:** Logging middleware and audit logger scrub bearer tokens, API keys, and Authorization headers automatically before writing.
- **Git hygiene:** `.gitignore` + pre-commit secret scanning recommended once repo is initialized.

---

## 5. Risk-Based Automation & Approval System

**Absolute rule:** Model output can *never* directly invoke a shell (`cmd.exe`, `powershell.exe`, `bash`, `subprocess(..., shell=True)`), `eval()`, or `exec()`.

### 5.1 Execution Pipeline
1. **Proposal:** LLM emits a structured JSON tool proposal (`tool_name`, `arguments`, `rationale`).
2. **Schema Validation:** Backend validates `tool_name` against a **static allowlist registry** and parses `arguments` via strict Pydantic models (rejecting unknown fields, invalid types, traversal paths like `..`, null bytes, and unapproved targets).
3. **Canonicalization:** Backend resolves real paths (defeating symlink/junction escapes) and produces a canonical JSON representation + SHA-256 `action_hash`.
4. **Risk Classification:** Backend (never the LLM!) assigns the risk tier from deterministic rules.
5. **Approval Gate:**
   - Generates a user-facing preview showing the exact resolved target, parameters, potential impact, and reversibility.
   - Waits for explicit user decision matching the required UX surface (see matrix below).
   - Issues a **single-use, short-lived (e.g., 60–120s) approval ticket** cryptographically bound to `action_hash`, `risk_tier`, `nonce`, and `expires_at`.
6. **Backend Verification & Execution:** Tool runner re-verifies the ticket (signature/store match, unused, unexpired, exact `action_hash` match) and executes a typed, non-shell handler.
7. **Audit Logging:** Records proposal, tier, approval source (Main vs HUD), timestamp, and outcome (success/failure/denied/expired) in an append-only SQLite table.

### 5.2 Risk Tiers (Implemented in Prompt 6)

| Tier | Risk Level | Implemented Tools / Examples | Approval Requirement | Allowed UI Surface |
| :---: | :--- | :--- | :--- | :--- |
| **0** | **Safe / Read-Only** | `aura.get_status`, `aura.get_local_time`, `aura.get_app_info` | No approval required (allowlisted read-only) | Main or HUD |
| **1** | **Low Risk / Allowlisted Read** | `aura.read_sandbox_file` (relative sandbox path, <= 32 KB, no symlinks) | Explicit tool-specific path/size policy | Main or HUD |
| **2** | **Sensitive / State-Changing** | `aura.create_sandbox_file` (exclusive create `O_CREAT|O_EXCL|O_BINARY`, `.txt/.md/.json`, <= 16 KB inside `<data_dir>/sandbox`) | Explicit approval preview + single-use SHA-256 ticket (15–300 s TTL, default 90 s) bound to session & `action_hash` | **Main Window only** |
| **3** | **High Risk / Destructive** | `aura.delete_system_data` (placeholder) | **Blocked unconditionally by policy** (cannot be overridden by LLM or UI) | Blocked |

### 5.3 Audit Logging Limits (Honest Boundary)
- `audit_events` rows are stored inside the encrypted SQLCipher 4 database and protected by `BEFORE UPDATE` and `BEFORE DELETE` triggers raising `ABORT` against ordinary application mutations.
- Sensitive fields (`token`, `secret`, `password`, `key`, `auth`, `cookie`, `credential`, `bearer`, `private`, `content`) and 32+ hex / Bearer token substrings are automatically scrubbed to `[REDACTED]`.
- **Limitation:** SQLite triggers are **not** cryptographically tamper-proof (no Merkle/HMAC hash chain or external anchor). An attacker possessing the SQLCipher database encryption key and direct DB access could drop triggers and rewrite rows.

---

## 6. Prompt Injection Defense

- **Context separation:** System instructions, user messages, tool results, and untrusted external content (documents, transcripts, copied text) are clearly delimited with structural roles/tags.
- **No privilege escalation from content:** Reading a malicious PDF/note/webpage cannot bypass risk tiers, approve tickets, modify allowlists, or unlock outbound egress.
- **Outbound exfiltration protection:** A prompt-injected model cannot silently embed memories/files into URLs or API calls because the **Egress Guard** blocks outbound requests unless explicitly permitted by user settings and confirmation.
- **Exact-parameter binding:** Even if a prompt tries to swap arguments after preview, the backend verifies the SHA-256 `action_hash` of the *exact* executed parameters against the approved ticket.

---

## 7. Future Android Companion Security Model (Deferred)

- **Off by default:** No listening socket opens on any non-loopback interface until the user explicitly enables Mobile Pairing.
- **Explicit pairing ceremony:**
  1. User starts pairing mode in Aura Desktop Main Window (time-limited, e.g., 2 minutes).
  2. Desktop shows a one-time QR code containing: temporary pairing token, desktop local address/port, and pinned TLS certificate fingerprint (SPKI hash).
  3. Android generates an ECDSA/Ed25519 keypair in **Android Keystore** and presents its public key + pairing token.
  4. User confirms matching short verification code (SAS) on Desktop.
- **Authorization & revocation:**
  - Each device has a dedicated entry in `paired_devices` with explicit permission scopes (e.g., `chat:read/write`, `approval:view`, optional `approval:tier1`).
  - Tier 3 destructive actions **cannot** be approved solely from Android.
  - One-click **Revoke** immediately invalidates the device certificate/key and terminates active connections.

---

## 8. Supply-Chain & Build Hygiene

- **Pin dependencies** via lockfiles (`package-lock.json` / `Cargo.lock` / hashed `requirements.lock` or `uv.lock` once chosen).
- **Avoid unverified scripts & models:** Only pull official packages and trusted model repositories; verify checksums/hashes when downloading GGUF/STT/TTS/Ollama artifacts.
- **Static & dependency audits (planned CI/local checks):** `npm audit`, `cargo audit`, `pip-audit`, Ruff/Bandit (Python), ESLint security rules, TypeScript `strict: true`.
- **Keep base runtimes patched:** Address the two outdated patch versions flagged in [ENVIRONMENT_REPORT.md](ENVIRONMENT_REPORT.md) (`Python 3.11.0` and `Oracle JDK 21.0.1`) prior to shipping or handling real personal data.
- **Tauri CSP & capabilities:** Define strict `Content-Security-Policy` (no `unsafe-inline` scripts, no remote CDNs required for core UI) and minimal per-window JSON capability manifests.

---

## 9. Threat Matrix (STRIDE Summary)

| Threat | Category | Severity | Mitigation |
| :--- | :--- | :---: | :--- |
| Prompt injection triggers destructive action | Elevation of Privilege / Tampering | Critical | Non-shell allowlist, backend risk tiers, exact-hash approval ticket, Main-only Tier 2/3 confirm |
| Malicious local webpage calls `127.0.0.1` backend | Spoofing / CSRF / DNS Rebinding | High | Loopback-only + ephemeral bearer token held in Rust + `Host`/`Origin` checks |
| XSS in React WebView leaks API keys | Information Disclosure | High | Strict CSP; secrets & bearer token never exposed to WebView; Windows Credential Manager |
| Silent data upload (screenshots/audio/memory) | Information Disclosure | High | Default-deny Egress Guard; explicit capture indicators; future cloud off by default |
| Stolen laptop exposes plaintext SQLite memories | Information Disclosure | High | Recommend SQLCipher (key in DPAPI/Credential Manager) + BitLocker check (Decision `D-1`) |
| Compromised/lost paired Android phone | Spoofing / Tampering | Medium | Per-device mTLS key in Android Keystore, scoped perms, instant revocation, no Tier 3 remote approval |
| Rogue package in npm/pip/Cargo | Tampering / Supply Chain | High | Lockfiles, audit tools, minimal dependencies, no unknown repo scripts |
| DoS via huge prompt / model / audio buffer | Denial of Service (16 GB RAM) | Medium | Payload size caps, lazy model loading, idle unload timeouts, hardware preflight gate |
| Exposed Ollama port (`0.0.0.0:11434`) on Wi-Fi | Information Disclosure / Abuse | High | Force `OLLAMA_HOST=127.0.0.1:11434` and verify binding during preflight |
