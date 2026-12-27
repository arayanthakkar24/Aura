# Aura — Prompt 7 (Stage 2) Report: Ollama Provider Integration

- **Date:** 2026-12-28
- **Status:** Complete & Verified (no UI redesign, no additional models, no voice packages, no Android work, no Git commit)
- **Active Local Model:** `qwen3:1.7b` (`Q4_K_M`, Apache-2.0, `A:\AuraModels\ollama`, CPU-first `num_gpu=0`, `num_ctx=4096`, `think=false`, `keep_alive=5m`)
- **Related Docs:** [PROMPT7_HARDWARE_PREFLIGHT_REPORT.md](PROMPT7_HARDWARE_PREFLIGHT_REPORT.md) · [PROMPT7_STAGE1_OLLAMA_INSTALLATION_REPORT.md](PROMPT7_STAGE1_OLLAMA_INSTALLATION_REPORT.md) · [PROMPT6_APPROVAL_ENGINE_REPORT.md](PROMPT6_APPROVAL_ENGINE_REPORT.md)

---

## 1. Provider Architecture & Security Implementation

| Area | File(s) | Key Details |
| :--- | :--- | :--- |
| **Provider Abstraction** | [mock.py](file:///a:/Projects/Aura/services/backend/app/providers/mock.py) | Extended `BaseLLMProvider` with `check_status()`, `stream_reply()`, `ProviderHealthStatus`, `RawToolCall`, `StreamChunk`, and typed error classes (`ProviderOfflineError`, `ModelUnavailableError`, `ProviderTimeoutError`). **`MockProvider` preserved** as explicit testing/fallback provider. |
| **Ollama Provider** | [ollama.py](file:///a:/Projects/Aura/services/backend/app/providers/ollama.py) | Stdlib `http.client` (zero new packages). Strictly validates loopback-only URL (`127.0.0.1`, `localhost`, `::1`; rejects `0.0.0.0`, LAN, external hosts, embedded credentials). Locks model to `APPROVED_OLLAMA_MODELS = {"qwen3:1.7b"}`. Enforces `num_ctx=4096`, `num_gpu=0`, `think=False`, `keep_alive="5m"`, bounded `temperature` (`0.0–1.0`), connect timeout (`3s`), response timeout (`60s`), `512 KB` stream cap, 4096-token history trimming, secret redaction before sending prompts, and socket-level `abort_socket()` on cancellation. |
| **Provider Router** | [router.py](file:///a:/Projects/Aura/services/backend/app/providers/router.py) | `resolve_provider(settings)` supports `auto` (probes `/api/tags`; selects `OllamaProvider` **only** when healthy & `qwen3:1.7b` installed, else falls back transparently to `MockProvider(fallback_active=True)`), `ollama` (strict, reports `offline` / `model_unavailable` honestly), and `mock` (explicit mock mode). |
| **Config & Sidecar** | [config.py](file:///a:/Projects/Aura/services/backend/app/core/config.py), [server.py](file:///a:/Projects/Aura/services/backend/app/server.py), [middleware.py](file:///a:/Projects/Aura/services/backend/app/core/middleware.py) | Added `ollama_model`, `ollama_num_ctx`, `ollama_num_gpu`, `ollama_think`, `ollama_keep_alive`, `ollama_temperature`, `ollama_timeout_seconds`. `server.py` resolves provider via `resolve_provider(settings)`. Chat rate limiter covers both `/api/chat` and `/api/chat/stream`. |
| **Streaming, Cancel & Tool Gating** | [main.py](file:///a:/Projects/Aura/services/backend/app/main.py) | Added `POST /api/chat/stream` (NDJSON: `start` → `token`* → `tool_proposal`* → `done` \| `cancelled` \| `error`) and `POST /api/chat/cancel` (sets event + closes HTTP socket immediately). **Persists user + assistant turns only after successful completion** (zero partial/duplicate orphans on cancel, timeout, or error). Untrusted model `tool_calls` route exclusively through Prompt 6 `ApprovalManager.propose()` (FK-safe `conversation_id`). |
| **Shared Contracts** | [schemas.py](file:///a:/Projects/Aura/services/backend/app/api/schemas.py), [contracts.json](file:///a:/Projects/Aura/shared/contracts.json), [api_types.ts](file:///a:/Projects/Aura/shared/api_types.ts) | Added `ProviderState`, extended `SystemStatusResponse` (`provider_state`, `model_name`, `model_loaded`, `fallback_active`, `provider_detail`), added `ChatCancelRequest`/`Response`, `ChatStreamEvent`, and `tool_proposals` on `ChatResponse`. |
| **Tauri Rust Host** | [backend_client.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/backend_client.rs), [main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs) | Added `CHAT_IO_TIMEOUT` (`90s`), chunked/unchunked NDJSON streaming client (`loopback_stream_lines`), `aura_chat_stream` (emits `aura://chat-stream` to Main Window), and `aura_cancel_chat` (`ensure_main_window()`-guarded). |
| **UI Status & Cancel (no redesign)** | [App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx), [ipc.ts](file:///a:/Projects/Aura/apps/desktop/src/lib/ipc.ts), [types/index.ts](file:///a:/Projects/Aura/apps/desktop/src/types/index.ts) | Added `formatProviderBadge()` showing `Ollama Connected`, `Model Loaded`, `Generating`, `Model Unavailable`, `Offline`, or `Offline · Mock Fallback`. Wired streaming preview bubble + **Stop** button inside existing command capsule. Voice drawer remains Phase 5 / inactive. |

---

## 2. Two Real Bugs Caught & Fixed During Verification

1. **False `cancelled` event at end of normal stream (`ollama.py`):** The `finally:` block in `stream_reply()` unconditionally called `cancel_event.set()` even after `item.done`, causing `main.py` to emit `cancelled` instead of `done`. Fixed by tracking `completed = True` on normal termination before checking `cancel_event` in `finally:`.
2. **SQLite FK failure on tool proposal in brand-new chat (`main.py`):** Because messages are persisted only after generation completes, routing an untrusted tool call with an unsaved `conversation_id` triggered `IntegrityError: FOREIGN KEY constraint failed`. Fixed by checking `repo.get_conversation(conversation_id)` and passing `None` if the conversation does not exist yet (zero orphan rows created if cancelled).

---

## 3. Exact Verification & Test Counts

| Suite | Command | Result | Exit Code |
| :--- | :--- | :--- | :---: |
| Backend unit + security + integration | `pytest -q` (incl. 15 new tests in [test_ollama_provider.py](file:///a:/Projects/Aura/services/backend/tests/test_ollama_provider.py)) | **`53 passed`**, `0 failed`, `1` Starlette `httpx2` deprecation warning | `0` |
| Backend lint | `ruff check app tests` | **All checks passed** | `0` |
| Frontend tests | `npm test` (Vitest) | **`10 passed`**, `0 failed` (incl. all 6 provider badges + stream/cancel IPC) | `0` |
| TypeScript check | `npx tsc --noEmit` | **0 errors** | `0` |
| Vite production build | `npm run build` | **Built in `253 ms`** (`vite v8.4.6`; existing `__dirname` warning) | `0` |
| Rust compile check | `cargo check` | **0 errors, 0 warnings** | `0` |
| Rust unit tests | `cargo test` | **`16 passed`**, `0 failed` (incl. chunked NDJSON stream decoder) | `0` |

### Live End-to-End Test (Real Ollama `0.40.26` + `qwen3:1.7b`, Disposable Encrypted DB)
Run against `http://127.0.0.1:11434` (`OLLAMA_MODELS=A:\AuraModels\ollama`, `OLLAMA_NO_CLOUD=1`, temp `AURA_DATA_DIR`, **`LIVE_EXIT=0`**):
- **`STATUS_BEFORE`:** `provider=ollama`, `provider_state=ollama_connected`, `model=qwen3:1.7b`, `loaded=False`
- **`LIVE_EN` (streaming):** `ttft=1.95 s`, `wall=2.05 s`, `stream_chunks=2`, `reply='Hello.'`
- **`STATUS_AFTER`:** `provider=ollama`, `provider_state=model_loaded`, `loaded=True`
- **`LIVE_HINGLISH`:** `wall=2.04 s` (echoed prompt phrasing awkwardly — confirms `1.7B` Hinglish quality limit)
- **`LIVE_TOOL_GATED`:** `aura.create_sandbox_file` → **`pending_approval`**, **`file_created=False`** (not auto-executed!)
- **`LIVE_SQLCIPHER_OK`:** Non-plaintext SQLCipher header verified; exact 2 turns persisted per completed conversation.

---

## 4. Security Verification Checklist
- Loopback-only endpoint (`127.0.0.1:11434`); `0.0.0.0`, LAN, external hosts, and embedded credentials rejected.
- Only `qwen3:1.7b` allowed (`qwen3:latest`, `qwen3:4b`, `llama3.2:3b`, and arbitrary models rejected).
- `OLLAMA_NO_CLOUD=1`; Aura `cloud_enabled=false`, `telemetry_enabled=false`, `allow_shell_exec=false`.
- Secrets scrubbed from outgoing prompt text (`Bearer ...`, 32+ hex strings) and unrelated conversations never leaked.
- All model tool calls treated as untrusted proposals: Tier 2 gated behind Main-Window-only single-use tickets; Tier 3 and unknown shell tools blocked & audited.
- SQLCipher AES-256 and Windows Credential Manager untouched; `MockProvider` preserved.

---

## 5. Known Limitations & Scope Confirmation
- **Hinglish quality:** `qwen3:1.7b` (`think=false`) produces weak/repetitive Hinglish compared to English.
- **No automatic tool-definition injection on every casual chat turn yet:** Sending all JSON tool schemas on every prompt adds ~2–3 s prompt-eval latency on CPU (observed in Stage 1); `OllamaProvider.stream_reply(..., tools=...)` is ready and tested when explicit tool-assisted prompts are enabled.
- **Environment restart note:** Desktop app / Ollama tray app must inherit user-scoped `OLLAMA_MODELS=A:\AuraModels\ollama` and `OLLAMA_HOST=127.0.0.1:11434` (launch from a fresh shell or restart tray app).
- **Not done (strictly out of scope):** No extra models downloaded, no voice/STT/TTS packages installed, no Android work started, no Git commit created.
