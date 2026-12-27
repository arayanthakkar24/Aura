# Aura — Privacy Policy & Data Governance Specification

- **Status:** Proposed Engineering Commitment (Pre-Implementation Review)
- **Date:** 2026-12-27
- **Scope:** Local Windows 11 desktop app (and future paired Android companion)
- **Related Docs:** [SECURITY_MODEL.md](SECURITY_MODEL.md) · [DATA_FLOW.md](DATA_FLOW.md) · [ARCHITECTURE.md](ARCHITECTURE.md)

---

## 1. Core Privacy Promise

Aura is built so that **your thoughts, files, voice, and memory belong solely to you and stay on your hardware by default**.

- **Zero paid API dependency:** Core functionality runs without any cloud account or subscription.
- **Zero telemetry & zero analytics by default:** No crash reporting, usage metrics, behavioral tracking, ad IDs, or phone-home pings are included or enabled by default.
- **Zero silent uploads:** Aura will **never** silently upload screenshots, files, memory entries, conversation history, or voice recordings to any remote server.
- **Local-first AI:** Inference, memory search, speech-to-text (STT), and text-to-speech (TTS) are designed to run locally on your Windows PC.
- **Explicit consent for any future cloud feature:** Optional cloud AI providers are **disabled by default**, require manual configuration and explicit opt-in, and show what context will leave the PC before sending.

---

## 2. Data Categories & Handling Rules

| Data Category | Collected / Stored? | Default Location | Retention | External Egress? |
| :--- | :--- | :--- | :--- | :--- |
| **Chat conversations** | Yes (for continuity) | Local SQLite DB | Until user deletes | **Never** (unless user explicitly opts into a future cloud provider) |
| **Long-term memories / facts** | Only with user awareness (inspectable/editable) | Local SQLite DB | Until user deletes | **Never** by default |
| **Voice audio recordings** | Transient during active push-to-talk / mic session | In-memory / auto-deleted temp buffer | **Discarded immediately** after local STT unless user clicks Save | **Never** |
| **Screenshots / screen context** | **Not captured** unless explicitly triggered by user per action | In-memory / explicit user preview | Discarded after task completes unless user saves | **Never** silently |
| **Local files referenced in chat** | Only files explicitly selected or approved by user | Remain in original location; excerpts referenced in session | Session-scoped unless saved to memory | **Never** silently |
| **Tool proposals & audit logs** | Yes (for accountability & security) | Local SQLite DB (secrets redacted) | Configurable rotation / user export & wipe | **Never** |
| **API keys / future credentials** | Only if user enables an optional future provider | Windows Credential Manager (DPAPI) | Until user deletes/rotates | Sent **only** to the configured provider endpoint over TLS |
| **Device pairing metadata (future)** | Only if user pairs an Android device | Local SQLite DB + Credential Manager | Until device is revoked/removed | Encrypted pairing exchange only |
| **Telemetry / analytics / crash dumps** | **No** | None | None | **None** |

---

## 3. Capture & Transparency Guarantees

1. **No stealth microphone:** Audio capture occurs only on explicit user action (push-to-talk button, hotkey, or user-enabled voice session) and displays a **persistent visual indicator** in both the HUD orb and main window (plus OS tray state).
2. **No stealth screen capture:** Screen reading/screenshots require explicit per-action user initiation and show a clear preview of the captured region before processing.
3. **No background keylogging or clipboard snooping:** Aura does not passively monitor keystrokes or clipboard history.
4. **Local-only font & UI assets:** The React/Vite frontend bundles all fonts, icons, and styles locally—no external Google Fonts, CDN scripts, or tracking pixels.
5. **Egress visibility:** Whenever any outbound network request *is* permitted (e.g., user-initiated Ollama model download or an opted-in future cloud AI chat), Aura surfaces a clear indicator showing the destination host and logs the event in the local audit log.

---

## 4. User Rights & Local Data Controls

Because all data lives locally under the user's control, Aura will provide first-class controls inside the Main Window:

- **View & Search:** Browse all conversations, stored memories, and audit events.
- **Edit & Correct:** Modify or remove any inaccurate memory entry directly.
- **Selective Delete & "Forget":** Delete individual messages, threads, memories, or saved audio without deleting the entire database.
- **Full Export:** Export conversations/memories to open local formats (JSON / Markdown) with no vendor lock-in.
- **Cryptographic / Clean Wipe:** One-action reset to erase the SQLite database, clear transient caches, revoke paired devices, and purge stored Aura entries from Windows Credential Manager.
- **Device Revocation (future Android):** Immediately inspect and revoke any paired Android device.

---

## 5. Third-Party Components & Future Cloud Providers

- **Ollama & Local Model Weights:** Running Ollama locally does not send prompts to Ollama's servers during inference; however, **pulling a model** makes an outbound download request to the configured model registry (`registry.ollama.ai` or mirror) *only when explicitly initiated by the user*. Users should review individual model licenses before use.
- **Optional Future Cloud AI (Disabled by Default):**
  - Requires explicit user opt-in, manual provider endpoint configuration, and API key entry into Windows Credential Manager.
  - Before sending a request externally, Aura enforces **context minimization** (only the active prompt and user-selected attachments/memories — never bulk database dumps, secrets, or hidden audit logs).
  - Secret-pattern redaction warns the user if a prompt appears to contain tokens, passwords, or private keys before any outbound transmission.
  - Third-party cloud providers are governed by their own privacy policies and terms—Aura displays a clear reminder whenever switching from Local to Cloud mode.

---

## 6. Privacy-by-Design Checklist for Every Future PR/Feature

Before any new feature is merged into Aura:
- [ ] Does it function fully offline / without paid APIs?
- [ ] Does it avoid adding any analytics, telemetry, or remote CDN asset?
- [ ] Does it keep sensitive data out of frontend bundles, URLs, logs, and Git?
- [ ] Does any outbound network call pass through the backend Egress Guard with explicit user consent?
- [ ] Are capture indicators visible for mic/screen access, and are raw buffers discarded by default?
- [ ] Can the user inspect, export, and delete any new persisted data type?
