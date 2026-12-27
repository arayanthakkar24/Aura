# OpenUltron → Aura Module Mapping & Classification

> **Classification Key:**
> - **REUSE** — Safe, clean, minimal-dependency component suitable to copy directly (retaining required license & `NOTICE` attribution).
> - **ADAPT** — Sound core idea or partial helper worth re-implementing/adapting selectively with Aura hardening + attribution if code is copied.
> - **REBUILD** — Concept needed in Aura, but OpenUltron's implementation fails Aura's security, privacy, modularity, or hardware constraints; build cleanly from scratch.
> - **EXCLUDE** — Unnecessary bloat, risky capability, conflicting branding, or violates Aura's privacy-first/no-shell goals; do not include.

- **Important:** Aura currently adopts **zero** copied code (`REUSE` = 0 modules). Everything below guides Phase 1–6 engineering cleanly.
- **Related Docs:** [REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md) · [SECURITY_AUDIT.md](SECURITY_AUDIT.md) · [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)

---

## 1. Backend & Core Modules (`src/ultron/`)

| OpenUltron Module / Path | Classification | License | Rationale | Target Aura Component |
| :--- | :---: | :--- | :--- | :--- |
| `src/ultron/security/ssrf.py` | **ADAPT** | Apache-2.0 | Very strong CIDR + IPv6-embedded IPv4 unwrapping logic; adapt into Aura's future Egress Guard (add DNS-rebinding TOCTOU mitigation at socket connect time). | `services/backend/app/core/egress.py` |
| `src/ultron/security/file_policy.py` | **ADAPT** | Apache-2.0 | Good symlink-chain + case-insensitive Windows sensitive filename check; expand to protect Aura DB, browser profiles, OS credential stores, and default-deny outside allowlisted directories. | `services/backend/app/policy/file_policy.py` |
| `src/ultron/server/ultron_safety.py` (`redact` / `looks_secret`) | **ADAPT** | Apache-2.0 | Useful secondary secret-scrubbing layer (patterns, Luhn check, env values) for logs & future cloud preview. **Do not** copy its monolithic `ultron.db` helper directly. | `services/backend/app/core/redaction.py` |
| `src/ultron/voice_id.py` (checksum download pattern) | **ADAPT** | Apache-2.0 *(model: CC-BY-4.0)* | Pinned SHA-256 verification before atomic file replace is excellent for model downloads. Only consider WeSpeaker speaker ID itself later (with CC-BY-4.0 attribution). | `services/backend/app/providers/model_verifier.py` |
| `src/ultron/server/app.py` (SPA static path guard) | **ADAPT** | Apache-2.0 | Clean `resolve()` + `is_relative_to()` traversal check; overall `app.py` is too bloated and keyless by default—rebuild factory cleanly. | `services/backend/app/main.py` |
| `src/ultron/server/auth_middleware.py` | **REBUILD** | Apache-2.0 | Fails open (disables auth when `api_key` empty); allows keyless WS connections; uses base64url subprotocol token transport. Aura requires mandatory ephemeral CSPRNG bearer token via Rust host proxy. | `services/backend/app/core/auth.py` |
| `src/ultron/server/middleware.py` | **REBUILD** | Apache-2.0 | CSP contains `'unsafe-inline' 'unsafe-eval'`; emits `HSTS` even on plain local HTTP. Rebuild with strict CSP, proper headers, and `Host`/`Origin` enforcement. | `services/backend/app/core/middleware.py` |
| `src/ultron/server/ws_bridge.py` | **REBUILD** | Apache-2.0 | Good disconnect-handling pattern, but relies on keyless fallback auth and no Origin check on WS upgrade. Aura prefers Tauri-proxied SSE first; authenticated WS only if needed. | `services/backend/app/api/events.py` |
| `src/ultron/server/ultron_brain.py` | **REBUILD** | Apache-2.0 | 3,540-line monolith defaulting to OmniRoute cloud, in-memory approvals lost on restart, flawed `DELETE /v1/ultron/owner`, and `GET /v1/ultron/phone/keys` exporting cloud API keys. | `services/backend/app/{api,providers,policy}/` |
| `src/ultron/server/approval_routes.py` | **REBUILD** | Apache-2.0 | Lacks route-level CSRF/auth, lacks risk-tier UI-surface checks, and lacks single-use `action_hash`-bound tickets. | `services/backend/app/policy/approvals.py` |
| `src/ultron/server/pc_control.py` | **REBUILD** | Apache-2.0 | Good intent (confirm close/delete/startup changes), but conversational "yes" confirmation is weaker than typed backend ticket binding. Rebuild strictly as allowlisted non-shell handlers. | `services/backend/app/tools/system/` |
| `src/ultron/server/desktop_control.py` | **EXCLUDE** *(defer Phase 5+)* | Apache-2.0 | Arbitrary UI clicking/typing via Windows UIA carries high prompt-injection risk; defer until Aura's core policy engine & approval UX are battle-tested. | — (future evaluation) |
| `src/ultron/server/cloud_router.py` | **REBUILD** | Apache-2.0 | Reads plaintext `cloud-keys.env` and routes models by string prefix silently. Aura keeps cloud disabled by default and keys in Windows Credential Manager. | `services/backend/app/providers/cloud_disabled.py` |
| `src/ultron/core/credentials.py` | **REBUILD** | Apache-2.0 | Stores secrets in plaintext `credentials.toml` (POSIX `0o600` doesn't encrypt or isolate properly on Windows). Use Windows Credential Manager / DPAPI via Rust host. | `apps/desktop/src-tauri/src/secrets.rs` |
| `src/ultron/security/file_utils.py` | **ADAPT** | Apache-2.0 | Atomic temp-file write + `os.replace` pattern is good, but POSIX `chmod` is insufficient on Windows NTFS ACLs. Adapt atomic write pattern for non-secret local config. | `services/backend/app/core/fs_utils.py` |
| `src/ultron/tools/shell_exec.py` | **EXCLUDE** | Apache-2.0 | Uses `subprocess.run(..., shell=True)` fallback. Directly violates Aura's absolute rule: *"Model output must never directly execute shell commands."* | **Excluded permanently** |
| `src/ultron/tools/file_read.py` & `file_write.py` | **REBUILD** | Apache-2.0 | Fail-open when `_allowed_dirs` is empty; `file_read.py` leaks existence before directory check. Rebuild default-deny inside explicit user-approved roots only. | `services/backend/app/tools/files.py` |
| `src/ultron/server/upload_router.py` | **REBUILD** | Apache-2.0 | Unbounded `await upload.read()` into RAM (OOM risk on 16 GB PC) and no standalone auth/CSRF check. | `services/backend/app/api/ingest.py` |
| `src/ultron/phone_link.py` | **REBUILD** | Apache-2.0 | Single shared static `phone.key` in plaintext; relies on external `tailscale serve` CLI; cannot revoke individual phones or assign per-device scopes. | Future Phase 6 mTLS pairing service |
| `src/ultron/owner_lock.py` | **REBUILD** | Apache-2.0 | Plaintext `owner.key` and disable endpoint lacks verification (`DELETE /v1/ultron/owner`). Aura uses mandatory session auth + step-up confirmation. | `services/backend/app/core/auth.py` |
| `src/ultron/memory/store.py` | **REBUILD** | Apache-2.0 | Plaintext SQLite without encryption-at-rest decision or FTS5-first minimal design; rebuild lean schema with strict user inspect/edit/export/delete APIs. | `services/backend/app/db/memory.py` |
| `src/ultron/speech/_discovery.py` & `_tts_discovery.py` | **REBUILD** | Apache-2.0 | Auto-falls back silently to cloud STT/TTS if env keys exist. Aura must never silently fall back from local speech to cloud speech. | `services/backend/app/providers/speech.py` |
| `src/ultron/server/app_tracker.py` | **EXCLUDE** | Apache-2.0 | Background tracking of active desktop apps is unnecessary surveillance surface for Aura MVP. | — |
| `src/ultron/server/self_dev.py` & `claude_code_runner/` | **EXCLUDE** | Apache-2.0 | Spawns external headless coding agent CLI with `--permission-mode acceptEdits`; far outside Aura's safe assistant scope. | — |
| `src/ultron/server/bugbounty.py` | **EXCLUDE** | Apache-2.0 | Out-of-scope offensive/security scanning tooling; unrelated to personal assistant core. | — |
| `src/ultron/mining/` (Pearl mining) | **EXCLUDE** | Apache-2.0 | Unrelated crypto/compute mining referencing non-PyPI external packages. Severe supply-chain & scope mismatch. | — |
| `src/ultron/analytics/` & `analytics_routes.py` | **EXCLUDE** | Apache-2.0 | PostHog code & `posthog` dependency remain wired even though hard-disabled. Aura includes zero analytics code or SDKs. | — |
| `src/ultron/channels/` (WhatsApp Baileys, Twilio, SendBlue, etc.) | **EXCLUDE** | Apache-2.0 | Heavy third-party webhook & Node bridge attack surface; not in Aura's Phase 1–5 requirements. | — |
| `src/ultron/evals/` & `learning/` | **EXCLUDE** | Apache-2.0 | Stanford research evaluation suite; irrelevant bloat for Aura desktop. | — |

---

## 2. Desktop, Rust & Frontend Modules

| OpenUltron Module / Path | Classification | License | Rationale | Target Aura Component |
| :--- | :---: | :--- | :--- | :--- |
| `frontend/src-tauri/tauri.conf.json` | **REBUILD** | Apache-2.0 | CSP allows `'unsafe-inline'` and wildcard `connect-src http: https: ws: wss:`; includes updater endpoint pointing to OpenUltron GitHub releases. | `apps/desktop/src-tauri/tauri.conf.json` |
| `frontend/src-tauri/capabilities/default.json` | **REBUILD** | Apache-2.0 | Overly permissive (`shell:allow-execute`, `shell:allow-spawn`, `shell:allow-stdin-write`, `shell:allow-kill`, `shell:allow-open`). Aura uses least-privilege per-window capabilities (`main` vs `hud`). | `apps/desktop/src-tauri/capabilities/` |
| `frontend/src-tauri/src/lib.rs` | **REBUILD** | Apache-2.0 | Uses deprecated `wmic` on Windows and picks Ollama models from **total** RAM rather than **available** RAM; bundles cloud extras in `uv sync` string. | `apps/desktop/src-tauri/src/main.rs` |
| `frontend/src/lib/analytics.ts` | **EXCLUDE** | Apache-2.0 | No-op stub for removed PostHog; Aura simply omits analytics completely (and excludes `posthog-js`). | — |
| `frontend/public/sentinel/` (3D head scan) | **EXCLUDE** | **CC-BY-3.0** (+ three.js MIT) | OpenUltron visual branding & third-party head scan asset. **Do not copy.** | Aura original orb/HUD UI |
| `rust/crates/ultron-security/` | **ADAPT** *(reference only)* | Apache-2.0 | Useful conceptual reference for SSRF/taint/rate-limiting patterns; Aura keeps Phase 1 Rust host focused and lightweight rather than pulling a 17-crate workspace. | `apps/desktop/src-tauri/` + Python policy |
| `scripts/install/*.sh` | **EXCLUDE** | Apache-2.0 | Platform-specific bash installers downloading external binaries/scripts; Aura uses transparent, reviewed setup steps. | — |
| `Start Ultron.cmd` | **EXCLUDE** | Apache-2.0 | Auto-runs `npx -y npm@11.19.0 install` on missing venv; Aura documents explicit, approved setup commands. | — |

---

## 3. Android Companion Modules (Deferred — Phase 6)

| OpenUltron Module / Path | Classification | License | Rationale | Target Aura Component |
| :--- | :---: | :--- | :--- | :--- |
| `android/.../BrainPlugin.kt` (HTTP client pattern) | **ADAPT** *(design)* | Apache-2.0 | Good pattern: HTTPS-only, host allowlist, `instanceFollowRedirects = false` (prevents key leaks on redirect). Do not copy key-sharing logic from PC. | Future `apps/android/` |
| `android/.../AndroidManifest.xml` (`allowBackup="false"`) | **ADAPT** *(design)* | Apache-2.0 | Always keep `allowBackup="false"` and explicitly disable cleartext traffic in release builds. Remove unnecessary `REQUEST_INSTALL_PACKAGES` unless user-approved sideloading is needed. | Future `apps/android/` |
| `android/.../PilotService.kt` | **EXCLUDE** *(defer/rebuild)* | **MIT** (`OpenPhoneUse`) + Apache-2.0 | AccessibilityService screen automation is extremely high-privilege; only evaluate with strict risk-based approvals in a much later phase. | — |

---

## 4. Summary Counts

| Classification | Count (entries above) | Meaning for Aura |
| :--- | :---: | :--- |
| **REUSE** | **0** | No verbatim code copied — Aura remains completely clean and independent |
| **ADAPT** | **8** | Selective defensive patterns/concepts (with attribution if any snippet is later copied) |
| **REBUILD** | **16** | Core components rebuilt from scratch to satisfy Aura's strict security/privacy model |
| **EXCLUDE** | **13** | Bloat, high-risk capabilities, telemetry stubs, mining, or OpenUltron branding/assets |
