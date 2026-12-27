# Aura — Technology Stack & Open-Source Licensing

- **Status:** Proposed (Pre-Implementation Review)
- **Date:** 2026-12-27
- **Environment Baseline:** See [ENVIRONMENT_REPORT.md](ENVIRONMENT_REPORT.md)
- **Related Docs:** [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY_MODEL.md](SECURITY_MODEL.md) · [PRIVACY_POLICY.md](PRIVACY_POLICY.md)

---

## 1. Core Stack Summary & License Status

Every core dependency is **free and open-source** (or a free OS-included runtime component on Windows 11). Aura has **zero paid API dependencies**.

| Layer | Technology | License | Free / OSS Status | Current PC Status | Why Chosen |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Frontend Framework** | **React** | MIT | Free & Open Source | Ready via npm (`Node v26.7.0`) | Mature component model, accessible UI ecosystem, great fit for both Chat and HUD windows |
| **Language (Frontend)** | **TypeScript** (`strict: true`) | Apache-2.0 | Free & Open Source | Ready via npm | Compile-time type safety for IPC payloads, approval schemas, and state |
| **Build Tool / Bundler** | **Vite** | MIT | Free & Open Source | Ready via npm | Fast HMR, clean multi-entry builds (Main + HUD), minimal config |
| **Desktop Shell** | **Tauri 2** | Apache-2.0 OR MIT | Free & Open Source | **Missing Rust & VS C++ Build Tools** | Much smaller RAM/disk footprint than Electron (critical on 16 GB RAM), Rust trust boundary, fine-grained per-window capabilities |
| **Host Language** | **Rust & Cargo** | Apache-2.0 OR MIT | Free & Open Source | **Missing** (`rustup` needed) | Memory-safe sidecar manager, IPC broker, Credential Manager bridge, OS integration |
| **Desktop WebView** | **Microsoft Edge WebView2** | Proprietary (Free OS Component) | Free (bundled with Windows 11; not OSS) | **Installed** (`159.0.4402.78`) | Zero extra Chromium download; leverages OS-patched rendering engine |
| **Backend Language** | **Python 3.11.x** | PSF License | Free & Open Source | **Installed `3.11.0`** *(patch upgrade recommended)* | Richest local AI/STT/TTS/tooling ecosystem; readable security-auditable policy logic |
| **Backend Framework** | **FastAPI** | MIT | Free & Open Source | Install later in `.venv` | Async support, OpenAPI schemas, native Pydantic validation for tool inputs |
| **ASGI Server** | **Uvicorn** | BSD-3-Clause | Free & Open Source | Install later in `.venv` | Lightweight, fast loopback ASGI server |
| **Schema Validation** | **Pydantic v2** | MIT | Free & Open Source | Install later in `.venv` | Strict runtime validation rejecting unexpected/malformed LLM tool arguments |
| **Local Database** | **SQLite** (built-in + FTS5) | Public Domain | Free & Open Source | Built into Python 3.11 | Serverless, zero extra daemon RAM, ACID/WAL, fast full-text search via FTS5 |
| **Optional DB Encryption** | **SQLCipher** (Community Ed.) | BSD-style | Free & Open Source (commercial Enterprise exists) | Decision `D-1` (deferred) | Transparent AES-256 encryption at rest for SQLite memories/history |
| **Credential Vault** | **Windows Credential Manager / DPAPI** (via `keyring` crate / OS API) | OS API (Windows); `keyring` MIT/Apache-2.0 | Free OS API + OSS bindings | Built into Windows 11 | Hardware/OS-user-protected secret storage; keeps API keys out of SQLite/Git/frontend |
| **Local AI Runtime (Opt-In)** | **Ollama** | MIT *(runtime only — see model note)* | Free & Open Source | **Not installed** (gate on preflight) | Simple local loopback API (`127.0.0.1:11434`), easy GGUF quantized model management |
| **Local AI Models (Opt-In)** | Small quantized models (1B–3B default; 4B–7B conditional) | **Varies per model** (e.g., Apache-2.0, MIT, Llama/Gemma terms) | Free to download (check each license!) | **None downloaded** | Hardware-appropriate for Ryzen 7 7730U + 16 GB shared RAM |
| **Local STT Option A** | **whisper.cpp** | MIT (Whisper weights: MIT) | Free & Open Source | Optional (Phase 5) | Lightweight C++ CPU inference, tiny/base/small quantized models, low RAM |
| **Local STT Option B** | **faster-whisper** (CTranslate2) | MIT (Whisper weights: MIT) | Free & Open Source | Optional (Phase 5) | Strong Python integration, INT8 CPU quantization |
| **Local TTS Option A** | **Kokoro-82M** | Apache-2.0 | Free & Open Source | Optional (Phase 5) | Natural voice quality, compact 82M model, permissive license |
| **Local TTS Option B** | **Piper** (verify fork!) | Original `rhasspy/piper`: MIT; newer `piper1-gpl` fork: GPL-3.0-or-later | Free & Open Source (verify exact repo & voice license!) | Optional (Phase 5) | Very fast offline CPU synthesis |
| **Local TTS Option C** | **Windows SAPI / WinRT Speech** | Proprietary (Free OS Component) | Free (built into Windows 11; not OSS) | Built into Windows 11 | Zero download, near-zero RAM, instant offline fallback |
| **Optional Cloud AI (Future)** | Provider-agnostic HTTPS adapter | N/A | **Disabled by default**; optional user BYOK/self-hosted | Not implemented | Escape hatch for heavy reasoning without making Aura depend on paid APIs |
| **Android Companion (Future)** | **Kotlin + Android SDK** (or Tauri 2 Mobile evaluation) | Kotlin/Apache-2.0; Android SDK binaries under Google terms | Free (mostly OSS; SDK terms apply) | **Missing Android SDK**; JDK `21.0.1` outdated | Deferred until desktop core is stable |
| **Build Prerequisite (Windows)** | **Visual Studio C++ Build Tools + Windows SDK** | Proprietary (Free for qualifying/build-tools use) | Free installer (not OSS) | **Missing** | Required by Rust MSVC (`x86_64-pc-windows-msvc`) & Tauri Windows compilation |

---

## 2. Hardware Compatibility Check (Basis for Ollama & Speech Choices)

From [ENVIRONMENT_REPORT.md](ENVIRONMENT_REPORT.md):
- **CPU:** AMD Ryzen 7 7730U (8 cores / 16 threads, Zen 3, 15W mobile class)
- **RAM:** 16 GB DDR4-3200 (`15.34 GB` usable, `5.16 GB` free during normal desktop use)
- **GPU:** Integrated AMD Radeon Graphics (`0x15E7`, 512 MB dedicated aperture, shared system RAM) — **no NVIDIA GPU / no CUDA**
- **Storage:** `A:\` **181.34 GB free** (recommended for models/caches) · `C:\` **49.19 GB free** (tight!)

**Design implications:**
1. **Why Tauri 2 instead of Electron?** Electron ships a separate Chromium instance and consumes hundreds of MB more RAM per window—leaving less headroom for local quantized LLMs and STT/TTS.
2. **Why SQLite + FTS5 before a vector DB?** Running an always-on vector database + embedding model increases idle RAM pressure; FTS5 gives fast, deterministic local search at ~0 extra RAM, with lightweight embeddings available as a future opt-in.
3. **Why Ollama is gated by a preflight check:** Aura must verify **free RAM**, **target disk free space (`A:\`, not `C:\`)**, and **bind address (`127.0.0.1`)** before offering model downloads or activating local LLM inference.
4. **Realistic local model guidance:**
   - **1B–3B quantized (`Q4_K_M`):** ~1–2.5 GB RAM — best default balance for responsive CPU chat alongside Windows + IDE.
   - **4B–7B quantized (`Q4_K_M`):** ~3–5.5 GB RAM — feasible only with low context (`2K–4K`) and heavy apps closed; warn user before loading.
   - **13B+ models:** Marked *Not Recommended / Insufficient Memory* by the preflight checker.

---

## 3. Alternatives Considered & Rejected

| Alternative | Why Not Chosen |
| :--- | :--- |
| **Electron** | Much higher RAM/bundle footprint on a 16 GB laptop; weaker default security model compared to Tauri 2 capabilities |
| **Cloud-only LLM backend** | Violates local-first privacy requirement and introduces mandatory paid API dependency |
| **Running LLM directly inside React/JS or exposing Ollama directly to UI** | Bypasses backend policy engine, approval gate, egress guard, and audit log |
| **PostgreSQL / Docker-required DB for desktop app** | Heavyweight operational burden and RAM overhead for a single-user local desktop assistant |
| **Auto-executing shell commands via LangChain/Agent exec tools** | Violates core safety rule ("model output must never directly execute shell commands") |
| **Bundled always-on vector DB (Phase 1)** | Unnecessary RAM/complexity before core memory & privacy workflows are validated |

---

## 4. Open License & Selection Items Before Coding

1. **TTS license confirmation:** Choose between `Kokoro-82M` (Apache-2.0, higher quality, slightly heavier CPU), Windows SAPI (zero disk/RAM fallback), or a specific verified Piper release/fork (MIT vs GPL-3.0-or-later).
2. **Database encryption (`SQLCipher`):** Confirm whether Community Edition BSD licensing + Windows Python wheel build complexity fits Phase 1 or whether to defer behind an OS-encryption check.
3. **Model license notice:** Before downloading any Ollama model weight (Phase 3), Aura should surface the model's license name, parameter size, quantization, RAM estimate, and disk size on `A:\` inside the UI.
4. **Node.js version alignment:** `nvm-windows` currently has `v26.7.0` active (`26.4.0` and `24.19.0` also present). Confirm the preferred version and pin it with `.nvmrc` in Phase 1.
5. **Security patch updates:** Upgrade **Python `3.11.0` → latest `3.11.x`** and (later, for Android) **JDK `21.0.1` → latest JDK `21` LTS** before development begins.
