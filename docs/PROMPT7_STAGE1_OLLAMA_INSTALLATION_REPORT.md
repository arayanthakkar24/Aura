# Aura — Prompt 7 (Stage 1) Report: Ollama + `qwen3:1.7b` Installation & Verification

- **Date:** 2026-12-28
- **Status:** Complete & Verified — **not yet integrated into Aura's chat provider** (no Aura source edits, no voice packages, no Android work, no Git commit)
- **Related Docs:** [PROMPT7_HARDWARE_PREFLIGHT_REPORT.md](PROMPT7_HARDWARE_PREFLIGHT_REPORT.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY_MODEL.md](SECURITY_MODEL.md)

---

## 1. Installer Verification & Installation

| Field | Value |
| :--- | :--- |
| **Download Source** | Official `https://ollama.com/download/windows` → `https://ollama.com/download/OllamaSetup.exe` → GitHub release asset (`ollama/ollama`, repo ID `658928958`) |
| **Installer Path** | `A:\Dev\ollama-installer\OllamaSetup.exe` (`2,109,369,192 B` / `2011.65 MB`) |
| **Installer SHA-256** | `C9863BD8ABEBEE1EDC956B10513EE80E553E8A9E23C23B3B2BA342E9D4FFCD66` |
| **Authenticode Status** | **`Valid`** (`Signature verified.`) |
| **Publisher / Signer** | `CN=Ollama Inc., O=Ollama Inc., L=Toronto, S=Ontario, C=CA` (Issued by `DigiCert G5 CS ECC SHA384 2021 CA1`) |
| **Cert Thumbprint** | `716CD3BC8C02361431A18F56F98C72DE88066103` |
| **Installed Version** | **`0.40.26`** (stable release; non-preview) |
| **Binary Location** | `C:\Users\araya\AppData\Local\Programs\Ollama` (`3,815.04 MB`) |

*(Note: After setup completed silently and spawned the tray child `ollama app.exe`, the waiting PowerShell wrapper was cancelled cleanly once `ollama.exe --version` confirmed `0.40.26`.)*

---

## 2. Environment, Storage & Loopback Configuration

Configured as **user-scoped Windows environment variables** (no unrelated variables modified):

| Variable | Value |
| :--- | :--- |
| `OLLAMA_MODELS` | `A:\AuraModels\ollama` |
| `OLLAMA_HOST` | `127.0.0.1:11434` |
| `OLLAMA_KEEP_ALIVE` | `5m` |
| `OLLAMA_NO_CLOUD` | `1` |

### Verified Storage & Network State
- **Listening Address Verified:** `127.0.0.1:11434` (`State: Listen`, **never** `0.0.0.0`). Verified both during install/pull and during the benchmark run. Server was stopped cleanly after verification (`OllamaStillListening=False`).
- **Model Storage Verified:** `A:\AuraModels\ollama` = **`1,296.33 MB`** (`C:\Users\araya\.ollama\models\blobs` = **`0` bytes** / does not exist).
- **Only Model Installed:** `ModelsFolderItems=1` → `A:\AuraModels\ollama\manifests\registry.ollama.ai\library\qwen3\1.7b`.
- **Disk Space After Install + Pull:**
  - `A:\` **`174.50 GB` free** (down from `177.73 GB`; includes `OllamaSetup.exe` `1.96 GB` + `qwen3:1.7b` `1.27 GB`)
  - `C:\` **`32.99 GB` free** (down from `36.76 GB`; Ollama binaries only, zero models)

> **Important Shell Note:** Existing terminals or tray processes launched *before* setting the user-scoped variables will not see `OLLAMA_MODELS=A:\AuraModels\ollama` until restarted or launched from a fresh environment (as observed once when `ollama ps` fell back to checking `C:\Users\araya\.ollama\models`). Restart Windows Explorer / sign out-in or pass env vars explicitly when spawning `ollama serve`.

---

## 3. Model Metadata & Verified License (`qwen3:1.7b` ONLY)

| Field | Value |
| :--- | :--- |
| **Tag** | `qwen3:1.7b` (no `latest`, `4b`, or other models pulled) |
| **Manifest ID / Digest** | `sha256:8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7` (`859 B`) |
| **Config Digest** | `sha256:517ccaff02fe9f99718ab2f478e611aa2813c36263eeed86c2427bc122d14ad8` |
| **Model Weights Layer** | `sha256:3d0b790534fe4b79525fc3692950408dca41171676ed7e21db57af5c65ef6ab6` (`1,359,279,776 B` / `1.4 GB` decimal) |
| **License Layer** | `sha256:d18a5cc71b84bc4af394a31116bd3932b42241de70c77d2b76d69a314ec8aa12` (`11,338 B`) |
| **Architecture / Params** | `qwen3` / `2.0B` |
| **Quantization** | **`Q4_K_M`** (`GGUF`) |
| **Context Length** | `40960` max (tested at Aura cap **`4096`**) |
| **Capabilities** | `completion`, `tools`, `thinking` (`default: true`, `levels: false, true`) |
| **Verified License** | **Apache License, Version 2.0 (January 2004)** — verified via `ollama show --license qwen3:1.7b` |

---

## 4. Local CPU-First Inference Benchmark

Run against `http://127.0.0.1:11434/api/chat` with `options: {"num_ctx": 4096, "num_gpu": 0, "temperature": 0.3}`, `think: false`, `keep_alive: "5m"`:

- **System RAM Before Load:** `15.34 GB` usable · **`4.51 GB` free** (`10.84 GB` used)
- **Loaded Model Size (`/api/ps`):** `1,886,629,395 B` (`~1.76 GiB`), **`size_vram: 0`** (confirmed CPU-only, `runner: llamacpp`)
- **Idle Unload Verified (`/api/ps`):** `expires_at` set **`5m`** ahead of completion (`02:08:32+05:30` after `02:03:32+05:30`)

| Test | Cold / Warm | Load (s) | Prompt Eval (s) | TTFT (s) | Tokens | Speed (`tok/s`) | Wall (s) | Min Free RAM (GB) | Peak RAM Delta (GB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. English Intro** | Cold | `2.08` | `0.19` | **`2.63`** | `30` | **`20.04`** | `4.26` | `2.80` | `+1.71` |
| **2. English Privacy** | Warm | `0.00` | `0.22` | **`0.56`** | `53` | **`18.42`** | `3.50` | `2.80` | `+1.71` |
| **3. Hindi / Hinglish** | Warm | `0.00` | `0.23` | **`0.57`** | `211` | **`18.24`** | `12.23` | `2.77` | `+1.74` |
| **4. Tool Proposal JSON** | Warm | `0.02` | `1.09` | **`3.30`** | `36` | **`18.72`** | `3.49` | `2.74` | `+1.77` |

*(Measurement caveat on CPU usage: The script sampled `Get-Process -Name ollama*`, capturing only `0.02–0.11 s` of Go HTTP proxy CPU time rather than the underlying `llamacpp` runner subprocess CPU utilization. During active generation, all-core CPU usage was not independently sampled via performance counters.)*

### Actual Test Responses
1. **English (Intro):**
   > *"I'm Aura, a privacy-focused desktop assistant designed to help you stay secure and efficient. I prioritize your privacy and data protection at every step."*
2. **English (Loopback Privacy):**
   > *"Keeping an AI assistant offline on 127.0.0.1 improves privacy by preventing unauthorized access to your data and limiting the assistant's ability to collect or transmit information. It also ensures that your interactions are not logged or stored on external servers."*
3. **Hindi / Hinglish:**
   > Produced repetitive, grammatically awkward Hinglish (*"aapke own ke liye safal hai"* repeated across 211 tokens instead of 2 short sentences). Clear quality limitation at `1.7B` with `think=false`.
4. **Structured Tool Proposal (NOT Executed):**
   ```json
   {
     "id": "call_ea6skjnw",
     "function": {
       "index": 0,
       "name": "aura_create_sandbox_file",
       "arguments": {
         "relative_path": "hello.txt",
         "content": "Hello from local Qwen3"
       }
     }
   }
   ```
   Verified `A:\AuraData\sandbox\hello.txt` does **not** exist (`SandboxHelloExists=False`).

---

## 5. Security Verification & Remaining Limitations

- **Confirmed:**
  - Loopback-only binding (`127.0.0.1:11434`), `OLLAMA_NO_CLOUD=1`, zero telemetry enabled by Aura.
  - Zero Aura files modified; SQLCipher AES-256, Credential Manager, and Prompt 6 approval engine untouched.
  - Zero additional models, zero STT/TTS packages, zero Git commits.
  - Tool proposal produced valid JSON only and was **not** executed.
- **Limitations / Follow-Up Notes:**
  - **Hinglish quality at `1.7B`:** Noticeably weaker and verbose/repetitive compared to English; consider testing `think: true` or a stronger model (`phi4-mini` / `qwen3:4b`) only after closing heavy apps and obtaining separate user approval.
  - **No `OllamaProvider` integration yet:** Aura continues running `MockProvider` until Stage 2 is explicitly approved.
  - **CPU % telemetry caveat:** `llama-server` runner CPU % was not directly captured during the `ollama*` process poll.
  - **Installer cleanup option:** `A:\Dev\ollama-installer\OllamaSetup.exe` (`1.96 GB`) can be deleted whenever desired to reclaim space on `A:`.
  - **Desktop app env restart:** Open a fresh shell or restart Ollama tray app so it picks up the newly configured user-scoped `OLLAMA_MODELS=A:\AuraModels\ollama` and `OLLAMA_HOST=127.0.0.1:11434`.
  - **Not tested yet:** Vulkan iGPU acceleration on Barcelo-U (`DEV_15E7`, driver `31.0.21916.2`). CPU-only performance (`18–20 tok/s`, `0.56 s` warm TTFT, `+1.77 GB` RAM) is already fast and reliable.
