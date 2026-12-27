# OpenUltron — Static Reverse-Engineering Analysis

> **Scope & Method Notice:** This is a **static-only source code review** performed via read-only GitHub REST API / raw file inspection of `https://github.com/codeWithNitish01/OpenUltron` (`main` branch, inspected 2026-12-27). The repository was **not** cloned, no dependencies were installed, no scripts were executed, no servers were launched, and **no penetration testing or runtime verification** was performed.

- **Related Aura Docs:** [MODULE_MAPPING.md](MODULE_MAPPING.md) · [SECURITY_AUDIT.md](SECURITY_AUDIT.md) · [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) · [ARCHITECTURE.md](ARCHITECTURE.md)

---

## 1. Repository Snapshot

| Property | Observed Value |
| :--- | :--- |
| **Repository** | `codeWithNitish01/OpenUltron` |
| **Default Branch** | `main` |
| **Primary License** | `Apache-2.0` (`LICENSE`) |
| **Upstream Origin** | Derivative work of **Stanford OpenJarvis** (`https://github.com/open-jarvis/OpenJarvis`, `Apache-2.0`) per `NOTICE` |
| **Scale** | `2,767` git tree blob entries (~94.8 MB repo size) |
| **Languages / Stack** | Python (`>=3.11,<3.14`), Rust workspace (`17` crates, MSRV `1.89`), React 19 / TypeScript / Vite / Tauri 2 (Desktop + Android), Kotlin plugins, Node.js helper bridges |
| **Last Push (at audit)** | `2026-12-27T16:44:02Z` |
| **Branding Rule** | **Do not copy OpenUltron / Ultron name, branding, logo, or humanoid 3D sentinel head.** Aura remains a completely separate, clean project. |

---

## 2. Structural Overview

OpenUltron combines a broad research framework (inherited from OpenJarvis) with a personal desktop/phone assistant layer ("Ultron"):

```text
OpenUltron (main)
├── src/ultron/
│   ├── server/          # FastAPI app, ultron_brain.py (3,540 lines), pc_control, desktop_control,
│   │                    # pilot_mode, self_dev, ws_bridge, auth_middleware, cloud_router, upload_router
│   ├── security/        # SSRF guard, file_policy, file_utils, capabilities, taint, signing, scanner
│   ├── tools/           # shell_exec, file_read, file_write, approval_store, storage, browser, mcp
│   ├── speech/          # faster-whisper, openai_whisper, deepgram, kokoro, cartesia, elevenlabs, voice_io
│   ├── analytics/       # PostHog client/bridge/identity (hard-disabled via is_analytics_enabled()=False)
│   ├── core/            # credentials.py (plaintext credentials.toml), config, paths, registry
│   ├── memory/          # SQLite durable memory store
│   ├── mining/          # Optional Pearl crypto/compute mining hooks (non-PyPI packages)
│   ├── channels/        # Telegram, WhatsApp Baileys Node bridge, SendBlue, Twilio, BlueBubbles, etc.
│   ├── phone_link.py    # Tailscale `serve` + single shared `phone.key` guard middleware
│   ├── owner_lock.py    # Optional single local `owner.key` gating self_dev/restart
│   └── voice_id.py      # WeSpeaker ResNet34-LM ONNX speaker verification (pinned SHA-256)
├── rust/crates/         # 17-crate Rust workspace (ultron-security, ultron-tools, ultron-python PyO3, etc.)
├── frontend/            # React 19 + TypeScript + Vite + Tauri 2 desktop shell
│   └── src-tauri/       # Tauri config, overly broad shell capabilities, lib.rs sidecar/RAM probe
├── android/             # Tauri 2 Android shell + Kotlin plugins (BrainPlugin, PilotService, VoicePlugin)
└── scripts/install/     # Shell installers (install.sh, pull-model.sh, install-rust.sh, etc.)
```

---

## 3. Notable Architectural Observations

### 3.1 Dual Heritage Creates Massive Surface Area
Because OpenUltron wraps the full OpenJarvis research suite, it ships far more than a personal assistant needs: evaluation harnesses, multi-platform messaging webhooks (Twilio/SendBlue/BlueBubbles/WhatsApp Baileys), `self_dev.py` (spawning headless **Claude Code** CLI with `--permission-mode acceptEdits`), crypto/Pearl mining stubs (`src/ultron/mining/`), and unused PostHog SDK dependencies. Aura should **not** inherit this bloat.

### 3.2 Monolithic Orchestrator (`ultron_brain.py`)
`src/ultron/server/ultron_brain.py` is **3,540 lines** combining:
- OmniRoute + direct cloud provider routing (`openai`, `gemini`, `claude`, `glm`, `deepseek`, `openrouter`, `nvidia`, `custom`)
- Gmail IMAP/SMTP mail reading & sending
- In-memory pending-approval drafts (`PENDING_SECONDS = 120`, lost on restart)
- Voice ID checks, owner lock endpoints, phone pairing & API-key distribution (`/v1/ultron/phone/keys`)
- Presence, reminders, history JSONL, and CSRF/Host middleware (`_check`)

For Aura, splitting routing, policy/approvals, email/tools, voice, and auth into small, testable, single-responsibility modules is much safer and easier to audit.

### 3.3 Cloud-First Reality vs. Local-First Framing
Despite marketing itself as "$0 / offline-capable," `src/ultron/server/ultron_brain.py` defaults to `OMNIROUTE` (`http://127.0.0.1:20128`, model `ultron-free` — an OmniRoute cloud model proxy). `SECURITY-ASSESSMENT.md` explicitly states that chat text and tool results leave the device to OmniRoute by default. Additionally:
- `pyproject.toml`'s `ultron-desktop` extra bundles `edge-tts>=7.0` (Microsoft online cloud TTS).
- `src/ultron/speech/_discovery.py` and `_tts_discovery.py` fall back to cloud STT/TTS (`openai`, `deepgram`, `cartesia`, `elevenlabs`) if env keys exist.
- Aura strictly inverts this: **local-first, zero cloud traffic by default, optional future cloud explicitly disabled.**

### 3.4 Gap Between Self-Assessment and Actual Source Code
OpenUltron's `SECURITY-ASSESSMENT.md` asserts *"No critical/high/medium vulnerabilities were found"* and *"All `subprocess` calls use list args, no `shell=True`"*. Static inspection of the repository reveals multiple material contradictions:
- `src/ultron/tools/shell_exec.py` **does** call `subprocess.run(command, shell=True, ...)` in its Python fallback path.
- `src/ultron/server/app.py` and `src/ultron/server/auth_middleware.py` **disable authentication completely** when `api_key` is empty (default local mode), including WebSocket upgrades (`/v1/agents/events`) and approval routes (`/v1/approvals/*`).
- `DELETE /v1/ultron/owner` disables `owner_lock` with no `owner.key` or `_local_only` check.
- `frontend/src-tauri/capabilities/default.json` grants broad Tauri `shell:*` permissions alongside `'unsafe-inline'` CSP and wildcard `http: https: ws: wss:` `connect-src`.
- Full evidence and severities are detailed in [SECURITY_AUDIT.md](SECURITY_AUDIT.md).

### 3.5 Strong Patterns Worth Learning From
Not everything is weak—several engineering patterns in OpenUltron are thoughtfully implemented:
1. **`src/ultron/security/ssrf.py`**: Comprehensive private/metadata CIDR blocking including CGNAT (`100.64.0.0/10`) and IPv4-mapped/NAT64/6to4 IPv6 unwrapping.
2. **`src/ultron/security/file_policy.py`**: Symlink-chain inspection (`_paths_for_policy`) with case-insensitive matching for Windows/macOS sensitive filenames.
3. **`src/ultron/voice_id.py`**: Pinned SHA-256 checksum verification before replacing downloaded ONNX model weights.
4. **`src/ultron/server/ultron_safety.py`**: Multi-pass regex + Luhn + loaded-env-secret redaction helper for logs/action history.
5. **`src/ultron/server/app.py`**: `Path.resolve()` + `is_relative_to(resolved_root)` traversal guard on SPA static file serving.
6. **`android/.../BrainPlugin.kt` & `AndroidManifest.xml`**: `allowBackup="false"`, HTTPS + host allowlist + `instanceFollowRedirects = false` (prevents forwarding `Authorization` headers on redirect).
7. **Honest PostHog removal**: Runtime telemetry genuinely appears disabled (`is_analytics_enabled()` hardcoded `False`, frontend `analytics.ts` converted to no-ops), even though the dead SDK packages remain listed in manifests.

### 3.6 Windows Hardware Selection Caveat (`frontend/src-tauri/src/lib.rs`)
- `total_ram_gb()` on Windows shells out to `wmic OS get TotalVisibleMemorySize /value`, which is deprecated/removed on modern Windows 11 builds. Aura should use native Win32/Rust memory APIs (e.g., `GlobalMemoryStatusEx` / `sysinfo`).
- `models_that_fit_in()` checks only **total** RAM (`>= 12 GB` selects up to 9B Qwen3.5), ignoring **available/free RAM** and shared iGPU memory. On our 16 GB PC (~5.16 GB free at inspection), Aura must inspect **free RAM** as well before recommending a model.

---

## 4. Strategic Takeaway for Aura

Aura should remain a **clean, independent, greenfield codebase**. Use OpenUltron strictly as a **design reference and anti-pattern guide** (rebuilding core security, auth, approval, pairing, and desktop host layers cleanly to satisfy Aura's stricter privacy and zero-shell-execution invariants). Only narrowly scoped, well-audited pure helpers (like SSRF CIDR logic or symlink-aware filename checks) should even be considered for adaptation—and only with proper `Apache-2.0` + `NOTICE` attribution recorded in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
