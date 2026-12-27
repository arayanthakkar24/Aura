# Security Policy

Aura is a local-first personal AI assistant built around least privilege and fail-closed defaults.

## Core Security Guarantees
- **Loopback only:** Backend (`127.0.0.1`) and optional local Ollama (`127.0.0.1:11434`) never bind to `0.0.0.0` by default.
- **Mandatory authentication:** Privileged backend routes require a per-session CSPRNG bearer token held only by the Tauri Rust host.
- **No direct LLM-to-shell execution:** Model output cannot invoke `shell=True`, `eval`, `exec`, or arbitrary OS commands.
- **Risk-based approvals:** Every tool action is validated, canonicalized, and authorized in backend code with single-use approval tickets.
- **No secrets in frontend or Git:** Future optional API keys are stored in Windows Credential Manager / DPAPI only.
- **Strict Tauri capabilities:** No `shell:allow-*` plugin permissions are granted to any WebView window.

## Reporting Vulnerabilities
If you publish Aura, configure private vulnerability reporting (do not open public issues with exploit details). Remove secrets, personal files, and private logs from any report.

See [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md) for full architecture details.
