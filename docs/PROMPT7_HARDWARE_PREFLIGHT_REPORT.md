# Aura — Prompt 7 (Part 1): Local AI Hardware Preflight & Voice Architecture

- **Date:** 2026-12-28
- **Mode:** Inspection & Architecture Preflight Only (zero installations, zero model downloads, zero env/code changes, no Git commit)
- **Status:** Complete — awaiting explicit user approval before installing Ollama, models, or STT/TTS packages
- **Related Docs:** [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY_MODEL.md](SECURITY_MODEL.md) · [TECH_STACK.md](TECH_STACK.md) · [PROMPT6_APPROVAL_ENGINE_REPORT.md](PROMPT6_APPROVAL_ENGINE_REPORT.md)

---

## 1. Live Hardware & System Findings (Read-Only Inspection)

Inspected directly on `2026-12-28` via read-only Windows PowerShell CIM/Registry queries:

| Component | Actual Value Observed | Architectural Implication |
| :--- | :--- | :--- |
| **OS & Architecture** | Microsoft Windows 11 Home Single Language, `26H2` (Build `26300.10075`), `64-bit` | Meets Ollama Windows requirement (Windows 10 22H2+) |
| **CPU** | AMD Ryzen 7 7730U with Radeon Graphics (`AMD64 Family 25 Model 80 Stepping 0`, Zen 3 Barcelo-U) | **8 cores / 16 threads**, base `2.0 GHz` (`MaxClockMHz=2000`), 15W mobile class |
| **Installed / Usable RAM** | **16 GB total** (`2 × 8 GB` DDR4-3200 dual-channel, `SMBIOSMemoryType=26`); **`15.34 GB` usable** | Dual-channel DDR4-3200 helps CPU bandwidth; ~0.66 GB reserved by hardware/iGPU |
| **Available RAM (Live)** | **`4.34 GB` free** (`11.00 GB` in use at inspection) | **Primary bottleneck.** Closing browsers/heavy apps frees headroom; idle Aura must stay lean |
| **GPU & Memory** | AMD Radeon (TM) Graphics (`PCI\VEN_1002&DEV_15E7&SUBSYS_8BC7103C&REV_C4`) | Integrated Vega-family APU (**no NVIDIA GPU / no CUDA**). Reported `512 MB` (`AdapterRAM` / `qwMemorySizeMB=512`) is the **shared UMA aperture**, *not* dedicated VRAM |
| **GPU Driver & Vulkan Loader** | Driver `31.0.21916.2` (`2024-06-18`); `vulkan-1.dll` present (`1.3.300.0`) | Driver is ~2.5 years old; no `*amdvlk*.json` matched in `DriverStore\FileRepository` (ICD name/status unverified without launching Vulkan probe) |
| **Drive `A:` (Recommended)** | `234.37 GB` total · **`177.73 GB` free** (`NTFS`) | Use for `OLLAMA_MODELS`, speech weights, and Aura data |
| **Drive `C:` (Constrained)** | `240.73 GB` total · **`36.77 GB` free** (`NTFS`) | **Tight.** Do *not* store LLM or speech weights on `C:\` |
| **Python (Aura venv)** | `Python 3.11.9` (`services/backend/.venv/Scripts/python.exe`) | Verified and ready |
| **Ollama Status** | Not in `PATH` (`OllamaInPath=False`), `0` processes running | Not installed (as expected) |
| **`A:\AuraModels`** | Does not exist yet | Must be created when Part 2 is approved |
| **`A:\AuraData`** | Exists (`aura.db` `4,096 B`, `aura.db-shm` `32,768 B`, `aura.db-wal` `984,712 B`, `sandbox/`) | Encrypted SQLCipher store active |

### Current Aura Project Configuration
From [config.py](file:///a:/Projects/Aura/services/backend/app/core/config.py) and [aura.default.toml](file:///a:/Projects/Aura/config/aura.default.toml):
- `host = "127.0.0.1"`, `port = 47821`, `allow_lan = false`, `require_auth = true`
- `data_dir = "A:\AuraData"`, `models_dir = "A:\AuraModels"`, `ollama_models_dir = "A:\AuraModels\ollama"`
- `provider = "mock"` (default), `ollama_host = "http://127.0.0.1:11434"` (strict loopback validator rejects LAN/`0.0.0.0`/credentials)
- `require_hardware_preflight = true`, `cloud_enabled = false`, `telemetry_enabled = false`, `save_voice_recordings = false`, `save_screenshots = false`
- `ticket_ttl_seconds = 90`, `allow_shell_exec = false`, `tier2_main_window_only = true`, `tier3_main_window_only = true`

---

## 2. Ollama Compatibility Assessment (Confirmed vs. Theoretical)

Based on official Ollama Windows documentation (`docs.ollama.com`) and AMD APU architecture details:

| Capability | Status | Evidence & Notes |
| :--- | :--- | :--- |
| **Windows 11 `x64` (`26H2`)** | **Confirmed Supported** | Official Ollama Windows docs require Windows 10 22H2+ (Home or Pro). |
| **CPU-only inference (Ryzen 7 7730U, 8C/16T AVX2)** | **Confirmed Supported** | Reliable baseline on Windows; no GPU driver quirks. Safe default for Aura. |
| **AMD ROCm / HIP on Windows (`DEV_15E7` iGPU)** | **Not Confirmed / Likely Unsupported Out-of-the-Box** | Official Ollama Windows ROCm docs require a **ROCm v7 / HIP7-capable** driver stack (targeted primarily at discrete RDNA3/newer GPUs). Barcelo-U (`DEV_15E7`, Vega-family Zen 3 APU) with a June 2024 driver (`31.0.21916.2`) should **not** be assumed ROCm-compatible. |
| **Vulkan backend on Windows (integrated Radeon)** | **Documented, Unverified on This Exact PC** | Ollama enables Vulkan by default as the fallback when ROCm is unavailable and documents `GGML_VK_VISIBLE_DEVICES` / `OLLAMA_VULKAN=1`. **However**, real usability on Barcelo-U (`DEV_15E7`) with driver `31.0.21916.2` has **not** been tested yet; it may require a newer AMD Adrenalin driver and could be unstable or slower than CPU depending on UMA memory bandwidth. |
| **Shared RAM caution** | **Confirmed Hardware Limit** | Integrated graphics share the same DDR4-3200 memory pool as Windows and Aura. Offloading layers to iGPU does *not* add VRAM capacity. |

**Bottom line:** Plan Aura around **CPU-only inference as the guaranteed baseline** (`127.0.0.1:11434`), treating Vulkan iGPU acceleration as an *optional, benchmarked experiment* only after Ollama is installed and AMD driver status is verified.

---

## 3. Lightweight Local Model Comparison (16 GB Shared RAM)

All candidates below are realistic quantized (`Q4`-class) models in the official `ollama.com/library` registry. Sizes, RAM estimates, and CPU speeds are **approximate planning estimates** for a 15W 8C/16T DDR4-3200 laptop (actual tokens/sec must be measured in Part 2 with `ollama run --verbose` — never assumed from vendor benchmarks).

| Model & Suggested Tag | Params | Default Quant | Approx. Download | Est. Total RAM (2K–4K ctx) | Expected CPU Feel (7730U, 2K–4K ctx) | Context Window (Max / Aura Cap) | Tool / Function Calling | License (Verify Exact Tag Before Dist.) | Strengths | Limitations |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| **`qwen3:1.7b`** | ~1.7B | `Q4_K_M` | ~1.1–1.4 GB | ~2.0–2.8 GB | Fast (~18–30 tok/s est.) | 32K–40K / **cap 4K** | Yes (native tool + thinking mode) | **Apache-2.0** (confirm tag manifest) | Very low RAM; fits even with `4.34 GB` free right now; permissive license; strong tool JSON for its size | Shallow world knowledge; thinking mode adds latency unless disabled for simple chat |
| **`llama3.2:3b`** | ~3.2B | `Q4_K_M` | ~2.0 GB | ~3.2–4.2 GB | Moderate (~10–18 tok/s est.) | 128K / **cap 4K** | Yes (native tool calling) | **Llama 3.2 Community License** (custom terms; attribution/scale limits) | Balanced English chat + tool calling; compact 2 GB download; well-tested ecosystem | Tight if only 4.3 GB RAM is free (close heavy apps); custom non-OSI license |
| **`qwen2.5:3b`** | ~3.0B | `Q4_K_M` | ~1.9 GB | ~3.0–4.0 GB | Moderate (~10–18 tok/s est.) | 128K / **cap 4K** (note: Ollama often defaults lower) | Yes (reliable structured JSON) | **Qwen Research License** (restrictive commercial terms vs Apache-2.0) | Good multilingual & structured JSON output; ~1.9 GB download | **License caveat** (custom research license); tight with <4.5 GB free RAM |
| **`phi4-mini`** (`phi4-mini:3.8b`) | ~3.8B | `Q4_K_M` / `Q4_0` | ~2.3–2.6 GB | ~3.6–4.8 GB | Moderate-slow (~8–15 tok/s est.) | 128K / **cap 2K–4K** | Yes (function calling supported) | **MIT License** | Strong reasoning/coding for size; very permissive MIT license | Heavier RAM than 1.7B/3B; likely triggers paging if IDE + browser remain open at `4.34 GB` free |
| **`qwen3:4b`** | ~4.0B | `Q4_K_M` | ~2.5–2.6 GB | ~4.0–5.2 GB | Slow-moderate (~7–14 tok/s est.) | 32K–128K / **cap 2K–4K** | Yes (native tool + thinking mode) | **Apache-2.0** (confirm tag manifest) | Best overall quality & Apache-2.0 license in sub-5B tier; strong tool calling | **Borderline** with only `4.34 GB` free RAM today; best only after closing heavy apps |
| **`gemma3:4b`** *(extra ref.)* | ~4.0B | `Q4_K_M` / QAT | ~2.5–3.3 GB | ~4.0–5.5 GB | Slow-moderate (~7–13 tok/s est.) | 128K / **cap 2K–4K** | Limited/template-dependent (verify Ollama template) | **Google Gemma Terms of Use** (custom terms) | Strong general writing & 140+ languages; QAT variants available | Custom license; multimodal vision adds RAM/overhead Aura doesn't need yet |

> **Why `13B+` and even `7B–8B` are NOT recommended:** A `7B–8B` `Q4_K_M` model is ~4.5–5.0 GB on disk and requires ~6–8+ GB RAM once runtime buffers + KV cache are allocated. With **`4.34 GB` currently free** out of `15.34 GB`, `7B+` would cause heavy Windows paging and sluggishness.

### Recommended Model Strategy for This PC
1. **Primary Safe Default:** **`qwen3:1.7b`** (Apache-2.0, ~1.1–1.4 GB download, ~2.0–2.8 GB RAM with `num_ctx=4096`)
   - *Why:* It is the only strong modern tool-calling candidate that fits **comfortably inside the currently observed `4.34 GB` free RAM** without closing the IDE/browser, leaves headroom for Aura + future offline STT/TTS, and carries a clean **Apache-2.0** license.
2. **Optional Higher-Quality Upgrade (when `>= 6 GB` RAM is free):** **`phi4-mini`** (MIT, ~2.3–2.6 GB) **or** **`qwen3:4b`** (Apache-2.0, ~2.5–2.6 GB)
   - *Why:* Both avoid custom non-OSI licenses (`Llama`/`Qwen2.5-3B`/`Gemma`) and give better reasoning than 1.7B when heavy background apps are closed.
3. **Avoid by default:** `qwen2.5:3b` (custom Qwen Research License) unless the user specifically reviews and accepts its terms.
4. **Always enforce Aura context caps:** Pass `num_ctx: 2048` (low RAM) or `4096` (normal) explicitly rather than letting Ollama expand toward 32K–128K KV caches. Set `keep_alive` idle unload (e.g., `5m`) so Aura frees RAM automatically when idle.

---

## 4. Offline-First Voice Architecture

Voice remains **100% optional, lazy-loaded, and strictly user-triggered** (push-to-talk button / explicit hotkey with a visible active-mic indicator — **zero** always-on listening, **zero** background microphone activation, and **zero** silent audio persistence).

### 4.1 Speech-to-Text (STT) Options

| Option | Runtime | Windows CPU Fit | Approx. Model Size / RAM | Offline & Languages | License | Assessment |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`whisper.cpp`** *(Recommended)* | Pure C/C++ (GGML/AVX2 binary) | Excellent; instant startup, no PyTorch overhead | `base.en` / `base` `q5_1`: ~60–150 MB disk, **~0.5–1.0 GB RAM**; `small` `q5_1`: ~190–490 MB disk, **~1.0–1.5 GB RAM** | Fully offline; multilingual (`base`/`small`) or English-only (`.en`) | **MIT** (engine & Whisper weights) | **Best fit** for Aura's 16 GB RAM budget and lightweight Tauri sidecar architecture |
| **`faster-whisper`** | Python + CTranslate2 (INT8 CPU) | Very good (up to ~4× faster than stock PyTorch Whisper) | `base` INT8: ~145 MB disk, **~0.8–1.2 GB RAM**; `small` INT8: ~465 MB disk, **~1.2–2.0 GB RAM** | Fully offline; multilingual | **MIT** (code & Whisper weights) | Strong alternative if pure-Python integration inside `services/backend/.venv` is preferred; adds CTranslate2 native wheels |

### 4.2 Text-to-Speech (TTS) Options

| Option | Windows CPU Fit | Approx. Size / RAM | Voice Quality | Offline & Languages | License | Assessment |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`Kokoro-82M`** (ONNX) *(Primary Quality Option)* | Fast on Ryzen 7 7730U (faster than real-time est. with ONNX CPU) | ~82M params (~80–330 MB quantized/FP32), **~300–600 MB RAM** | Natural, expressive (best in compact class) | Fully offline; English + select languages (check exact voice packs) | **Apache-2.0** | **Best balance** of natural quality, RAM footprint, and permissive licensing |
| **Windows SAPI / WinRT Speech** *(Zero-Install Fallback)* | Instant, near-zero CPU | **0 MB download**, negligible RAM | Basic / robotic OS voices | Fully offline; depends on installed Windows language packs | Proprietary (free OS component) | Great optional **zero-download fallback** before installing TTS weights |
| **Piper (`rhasspy/piper` vs `piper1-gpl`)** | Extremely fast | ~20–100 MB/voice, **~200–500 MB RAM** | Clear, slightly robotic | Fully offline; broad language support | **CAUTION:** Original `rhasspy/piper` is **MIT** (archived/older); active `piper1-gpl` fork is **GPL-3.0-or-later** | Avoid bundling `piper1-gpl` without legal review due to GPL copyleft obligations |

### 4.3 Combined Voice + LLM RAM Budget (Conservative Estimate)

| Configuration | Est. Peak RAM | Fits in `4.34 GB` Free? | Fits with Heavy Apps Closed (~9–10 GB Free)? |
| :--- | :---: | :---: | :---: |
| **`qwen3:1.7b` (`4K ctx`) + `whisper.cpp base` + `Windows SAPI`** | ~3.0–3.8 GB | Tight, feasible (lazy-unload STT) | Yes, comfortably |
| **`qwen3:1.7b` (`4K ctx`) + `whisper.cpp base` + `Kokoro-82M`** | ~3.3–4.4 GB | **No if all resident simultaneously** — use lazy load/unload | Yes, comfortably |
| **`qwen3:4b` (`4K ctx`) + `whisper.cpp small` + `Kokoro-82M`** | ~5.5–7.5 GB | **No** | Yes, if browsers/IDEs are closed |

**Key design rule:** Never keep LLM + STT + TTS all loaded simultaneously in RAM by default. Implement **lazy load on use + automatic idle unload** (and purge audio buffers in memory immediately after transcription).

---

## 5. Storage Requirements Plan (`A:\AuraModels`)

`C:\` has only **`36.77 GB` free** — keep **all** weights and caches on **`A:\` (`177.73 GB` free)**:

| Artifact | Target Path | Est. Disk Size |
| :--- | :--- | :---: |
| Ollama Windows binary | Default installer location (`C:\Users\<user>\AppData\Local\Programs\Ollama`) | ~0.5–1.5 GB (verify before install) |
| Primary LLM (`qwen3:1.7b`) | `A:\AuraModels\ollama` (`OLLAMA_MODELS`) | ~1.1–1.4 GB |
| Optional comparison LLM (`qwen3:4b` or `phi4-mini`) | `A:\AuraModels\ollama` | ~2.3–2.6 GB |
| STT weights (`whisper.cpp base` + optional `small`) | `A:\AuraModels\speech\stt` | ~0.15–0.65 GB |
| TTS weights (`Kokoro-82M` ONNX + voices) | `A:\AuraModels\speech\tts` | ~0.15–0.40 GB |
| **Total planned footprint on `A:\`** | | **~3.7–5.1 GB** (~2.5% of free `A:\` space) |

---

## 6. Security & Privacy Considerations

All Prompt 6 invariants remain unchanged when local AI & voice are added in Part 2:

1. **Loopback-only Ollama:** Bind with `OLLAMA_HOST=127.0.0.1:11434` (never `0.0.0.0`). Aura's [config.py](file:///a:/Projects/Aura/services/backend/app/core/config.py) already rejects LAN hosts and embedded credentials.
2. **Untrusted Model Output:** All LLM responses and tool-call JSON payloads are treated as **untrusted proposals**. Model output **never** bypasses `PolicyEngine`, `ToolRegistry` allowlisting, `ApprovalManager` single-use Main-Window tickets, or `SQLiteAuditLogger`.
3. **Zero shell execution:** `allow_shell_exec = false` remains permanently enforced regardless of model prompt/output.
4. **Microphone privacy:** Zero automatic mic access, zero wake-word background capture unless explicitly designed and opted in later, visible recording indicator in Main/HUD while capturing, and immediate zeroing/deletion of ephemeral PCM buffers after STT.
5. **No telemetry / no cloud:** Disable Ollama cloud/telemetry features if offered; keep Aura `cloud_enabled = false` and `telemetry_enabled = false`.
6. **Model integrity & license prompt:** Verify model tags/manifests and SHA-256 digests where published; display exact model license, size, and RAM warning inside Aura's UI before enabling any download.
7. **Database & credentials untouched:** SQLCipher 4 AES-256 (`A:\AuraData\aura.db`) and Windows Credential Manager (`Aura/DatabaseKey/v1`) remain the sole secret/persistence boundary.

---

## 7. Phased Installation Plan (Pending Explicit User Approval)

**Do NOT run any of these until explicitly approved:**

1. **Step A — Confirm AMD Driver & Free RAM** (optional user action): Review whether to update the June 2024 AMD Radeon driver (`31.0.21916.2`) via official AMD Adrenalin only if testing Vulkan acceleration later.
2. **Step B — Install Ollama (CPU-first):**
   - Source: official `https://ollama.com/download/windows`.
   - Create `A:\AuraModels\ollama` and set `OLLAMA_MODELS=A:\AuraModels\ollama` and `OLLAMA_HOST=127.0.0.1:11434` (user-scoped).
   - Verify listener is bound strictly to `127.0.0.1:11434` (`Get-NetTCPConnection`).
3. **Step C — Pull Single Small Model (`qwen3:1.7b`):**
   - Pull into `A:\AuraModels\ollama`.
   - Run real local benchmark (`tokens/sec`, TTFT, RAM delta via Task Manager/CIM, `num_ctx=4096`) and test structured JSON tool-proposal output against Aura's strict validator (without auto-execution).
   - Optionally test `phi4-mini` or `qwen3:4b` only if user approves the extra ~2.5 GB download and free RAM check passes.
4. **Step D — Implement `OllamaProvider` + Hardware Preflight Gate in Aura:**
   - Replace/supplement `MockProvider` with an opt-in `OllamaProvider` behind the existing `BaseLLMProvider` interface, keeping `MockProvider` as fallback and keeping loopback/size/timeout guards.
   - Add live Windows RAM/disk preflight check before loading models.
5. **Step E — Offline Voice Integration (Separate Approval):**
   - Evaluate & install `whisper.cpp` (MIT) and `Kokoro-82M` (Apache-2.0) — or start with Windows SAPI fallback — using lazy load/unload and explicit push-to-talk controls.

---

## 8. Remaining Uncertainties

1. **Exact Vulkan driver support on `DEV_15E7` (`31.0.21916.2`):** `vulkan-1.dll` (`1.3.300.0`) is present, but no `*amdvlk*.json` file matched in `DriverStore\FileRepository`. Actual Vulkan GPU detection/stability and speed vs. CPU can only be confirmed after Ollama is installed (with `OLLAMA_DEBUG=1`).
2. **Real-world CPU token speed:** Estimates (`tok/s`) are planning ranges only and depend on laptop power profile, thermals, and background RAM pressure.
3. **Free RAM variance:** `4.34 GB` free was measured while IDE and background apps were open. Available headroom will be higher when fewer apps run, and lower under heavy multitasking.
4. **Exact license text of selected Ollama tags:** Always inspect the pulled tag's `LICENSE` via `ollama show --license <tag>` before shipping or redistributing any weights.
5. **Stale `app.server` processes:** Earlier Prompt 6 inspection noted 6 older `python.exe -m app.server` processes (01:09–01:12 AM) that may be consuming small amounts of RAM if not tied to an active Aura window.
