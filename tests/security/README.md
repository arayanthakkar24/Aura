# Security Tests

Defensive verification tests planned for Aura:
- Mandatory bearer token enforcement on all privileged routes (401 when missing/invalid).
- `Host` / `Origin` rejection (CSRF & DNS rebinding defense).
- Default-deny Egress Guard and zero cloud fallback.
- Risk-tier approval ticket hash binding, expiry, single-use consumption, and Main-Window-only enforcement.
- Static check forbidding `shell=True`, `eval`, `exec`, and Tauri `shell:allow-*` grants.
