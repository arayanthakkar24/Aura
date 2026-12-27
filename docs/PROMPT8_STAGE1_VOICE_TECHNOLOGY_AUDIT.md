# Aura — Prompt 8 (Stage 1): Voice Intelligence Technology & Hardware Compatibility Audit

- **Date:** 2026-12-28
- **Project Root:** `A:\Projects\Aura`
- **Mode:** Inspection & Architecture Audit Only (**zero** installs, downloads, clones, env/PATH changes, source edits, microphone access, or Git commits)
- **Target Pipeline:** `Microphone → VAD → STT → Aura LLM (qwen3:1.7b) → TTS → Speaker` (plus future opt-in `"Hey Aura"` wake word, **disabled by default**)
- **Status Legend:** `PASS` (inspected & verified) · `BLOCKED` (constraint/missing component) · `NOT TESTED` (cannot be verified without Stage 2 install/runtime test)

---

## 1. Hardware, Audio Metadata & Environment Findings

Inspected strictly read-only on `2026-12-28` (**no microphone opened, no audio recorded, no audio played**):

| Item | Actual Finding | Voice Pipeline Impact | Status |
| :--- | :--- | :--- | :---: |
| **OS & Architecture** | Windows 11 Home Single Language, Build `26300`, `64-bit` | Standard x64 ONNX Runtime & C++ binaries supported | `PASS` |
| **CPU** | AMD Ryzen 7 7730U (`8` cores / `16` threads, Zen 3 Barcelo-U) | Strong multi-core CPU for quantized STT/TTS/VAD | `PASS` |
| **CPU Instruction Sets** | `SSE2=True`, `SSE3=True`, `SSE4_1=True`, `SSE4_2=True`, `AVX=True`, **`AVX2=True`**, `AVX512F=False` | Enables AVX2-optimized `sherpa-onnx` / `whisper.cpp` CPU kernels (no AVX-512) | `PASS` |
| **RAM (Usable / Live Free)** | **`15.34 GB` usable · `2.48 GB` free** at inspection | **Critical constraint.** Must use ultra-light models + sequential/lazy load & unload — never load heavy STT + TTS + LLM simultaneously when RAM is low | `PASS` |
| **Integrated GPU** | AMD Radeon Graphics (`PCI\VEN_1002&DEV_15E7`, 512 MB shared UMA aperture, no CUDA) | Plan voice strictly **CPU-only**; GPU adds no dedicated VRAM | `PASS` |
| **Disk Space** | `A:` **`174.50 GB` free** · `C:` **`32.91 GB` free** | Store **all** voice models under `A:\AuraModels\speech\` | `PASS` |
| **Audio Input (Metadata)** | `Microphone Array (AMD Audio Device)` (`ACP\VEN_1022&DEV_15E2`) | Present & `OK` (not opened) | `PASS` |
| **Audio Outputs (Metadata)** | `Speaker (Realtek(R) Audio)`, `Headphones (TUNE EASE)`, `Headset (TUNE EASE)`, `Headset (TUNE EASE Hands-Free)` | Present & `OK` (note Bluetooth Hands-Free profile switches to lower mono sample rate if selected as mic) | `PASS` |
| **Windows SAPI Voices (Metadata)** | `Microsoft David Desktop` (`en-US`), `Microsoft Hazel Desktop` (`en-GB`), `Microsoft Zira Desktop` (`en-US`) | **English only — ZERO Hindi SAPI voices installed.** Zero-download English fallback | `PASS` |
| **Python / Rust / CMake** | `Python 3.11.9` (venv), `rustc 1.101.0`, **`CMakeInPath=False`** | Prefer **prebuilt wheels/binaries** (`sherpa-onnx` pip wheel or official Windows prebuilt archive) so no CMake rebuild is required | `PASS` |

---

## 2. Speech-to-Text (STT) Comparison

| Criterion | A. `whisper.cpp` | B. `sherpa-onnx` |
| :--- | :--- | :--- |
| **Windows 11 x64 CPU** | Excellent (`AVX2` GGML kernels; prebuilt release binaries available) | Excellent (`AVX2` ONNX Runtime; prebuilt Python wheels & C/Rust binaries — no CMake needed) |
| **AMD iGPU Compatibility** | Vulkan builds exist, **untested** on `DEV_15E7` (CPU-only recommended) | CPU-only recommended on Windows (DirectML optional/unverified) |
| **True Streaming** | **No native token streaming** (encoder-decoder; uses sliding 2–5 s chunk windows) | **Yes — native low-latency streaming** (Zipformer-Transducer / CTC) *and* can also run offline models like Whisper |
| **English Support** | Excellent (`base.en`/`small.en`/`base`/`small`) | Excellent (streaming Zipformer EN, Paraformer, or Whisper) |
| **Hindi & Hinglish** | **Very strong for Hinglish** (multilingual + Latin/Romanized fine-tunes like `Whisper-Hindi2Hinglish` converted to GGML; `small` sweet spot) | Good for **Devanagari Hindi** (IndicConformer / Salesken streaming Hindi); **weaker out-of-the-box for Romanized Hinglish** unless paired with Whisper model |
| **VAD Integration** | External (basic energy threshold in examples; pair with Silero VAD) | **Built-in first-class Silero VAD** pipeline |
| **Model Disk Size** | `tiny`: ~75 MB · `base`: ~142 MB · `small`: ~466 MB · `medium`: ~1.5 GB | Streaming INT8 Zipformer EN/HI: **~50–200 MB** |
| **Est. RAM (CPU)** | `tiny`/`base`: ~0.4–0.8 GB · `small`: **~1.0–1.5 GB** | INT8 streaming: **~0.2–0.5 GB** |
| **Latency (7730U CPU)** | Chunk-based (~0.5–2.0 s after pause for `base`/`small`) | **True live partials** (<200–400 ms per chunk est.; `NOT TESTED` locally) |
| **Python Integration** | `pywhispercpp` / subprocess CLI | Official `sherpa-onnx` PyPI wheel (Windows x64, Python 3.11) |
| **Rust Integration** | `whisper-rs` (often needs CMake/LLVM to build on Windows) | `sherpa-rs` / prebuilt C API (`onnxruntime` DLL) |
| **License** | **MIT** (engine & OpenAI Whisper weights) | **Apache-2.0** (framework; verify each downloaded model card!) |
| **Maintenance & Security** | Very active (`ggml-org/whisper.cpp`), local-only, no telemetry | Very active (`k2-fsa/sherpa-onnx`), local-only, no telemetry |

**STT Verdict:** **`sherpa-onnx`** is the strongest **primary runtime** on this RAM-constrained PC (`~200–500 MB` RAM, native streaming, built-in Silero VAD, Apache-2.0, prebuilt Python 3.11 wheel, zero CMake). **`whisper.cpp` (`base`/`small`)** is the best **fallback / Hinglish accuracy option** when higher code-switching accuracy is needed and extra RAM is free.

---

## 3. Text-to-Speech (TTS) Comparison

> **Important:** Framework support for Hindi does **not** guarantee every model supports Hindi. Only verified Hindi-capable voices are listed below.

| Criterion | A. `Kokoro-82M` (v1.0 ONNX via `sherpa-onnx`) | B. `sherpa-onnx` VITS / Piper / MMS Hindi Models | C. Windows SAPI (`System.Speech`) |
| :--- | :--- | :--- | :--- |
| **Offline / CPU-only** | Fully offline, fast on 7730U CPU | Fully offline, very fast on CPU | Fully offline, instant OS built-in |
| **English Voices** | Yes (natural, expressive multi-voice) | Yes (varies per model; Piper EN sounds clear/light) | **Yes — Verified installed:** David (`en-US`), Hazel (`en-GB`), Zira (`en-US`) |
| **Hindi Voices** | **Yes — v1.0 includes 4 native Hindi voices:** `hf_alpha`, `hf_beta`, `hm_omega`, `hm_psi` (requires Hindi G2P / `espeak-ng-data`) | **Model-dependent:** Meta MMS Hindi VITS (`hin`) supports Devanagari; Piper Hindi voices exist selectively (verify individual voice card) | **NO Hindi voice installed** on this PC |
| **Naturalness** | **Best in compact class** (human-like prosody) | Decent / slightly robotic (Piper faster, flatter) | Basic / robotic (acceptable fallback only) |
| **Model Disk Size** | ~80–330 MB (INT8/FP32 ONNX + voice pack + `espeak-ng-data`) | ~20–100 MB per voice | **0 MB** |
| **Est. RAM Usage** | **~300–600 MB** | **~150–400 MB** | **Negligible** (<20 MB) |
| **Startup Latency** | Low (~0.5–1.5 s cold load ONNX; `NOT TESTED`) | Very low (<0.5 s) | Instant |
| **Streaming / Chunked** | Sentence-chunked streaming (synthesize sentence by sentence) | Sentence-chunked | Native event-driven speak/stop |
| **License & Commercial Caveat** | Weights: **Apache-2.0** · Runtime: **Apache-2.0 / MIT** · **⚠ CAUTION: `espeak-ng` phonemizer/data used for Hindi G2P is GPL-3.0** | `sherpa-onnx`: Apache-2.0 · `piper1-gpl`: **GPL-3.0-or-later** · Meta MMS: **CC-BY-NC 4.0** (non-commercial!) — verify every model card! | Proprietary (free OS component; zero redistribution) |

**TTS Verdict:** **`Kokoro-82M` (via `sherpa-onnx` ONNX)** for natural **English + native Hindi (`hf_alpha`/`hf_beta`/`hm_omega`/`hm_psi`)**, with explicit license notice regarding **`espeak-ng` (GPL-3.0)** if Aura is ever redistributed externally. **Windows SAPI** as the zero-download, zero-RAM **English-only fallback**.

---

## 4. Wake Word & Voice Activity Detection (VAD) Comparison

### 4.1 Voice Activity Detection (VAD)

| Option | Windows CPU | Disk Size | RAM | Offline | License | Assessment |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Silero VAD (ONNX)** *(Recommended)* | `< 1 ms` per `30 ms` chunk on 1 CPU thread | **~2 MB** | **~10–30 MB** | Yes, no telemetry | **MIT** | Best-in-class, natively built into `sherpa-onnx` |
| WebRTC VAD | Very fast C heuristic | `< 1 MB` | `< 5 MB` | Yes | BSD-3-Clause | Higher false positives in noisy rooms vs Silero |

### 4.2 Wake-Word Engine (`"Hey Aura"` — **Disabled by Default!**)

| Option | Windows CPU | Custom `"Hey Aura"` Setup | False-Activation Risk | Offline | License |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **`sherpa-onnx` Keyword Spotting (KWS)** *(Recommended)* | Lightweight ONNX INT8 Zipformer KWS (~20–40 MB, low CPU) | **Open-vocabulary — NO retraining!** Put `"HEY AURA"` in `keywords.txt` & tune boost/threshold | Moderate-low (tuneable with Silero VAD gating + threshold) | Yes | **Apache-2.0** (code; verify model card) |
| **`openWakeWord`** | Very light (~2–10 MB classifier + embedding model) | Requires synthetic training pipeline to generate `hey_aura.onnx` | Low once well-trained on negative samples | Yes | Code: **Apache-2.0** · Default pre-trained models: **CC BY-NC-SA 4.0** (non-commercial) |

**Wake-word privacy policy:** Remains **OFF by default** in Stage 2+. Microphone stays closed until the user explicitly enables Push-to-Talk or opts into Wake Word with a persistent active-mic indicator and instant mute toggle.

---

## 5. Combined Resource Budget (16 GB RAM, `qwen3:1.7b` Active)

Observed live baseline during this audit: **`15.34 GB` usable RAM**, **`2.48 GB` free** (`4.3–4.5 GB` free in earlier sessions when fewer apps were open). Loaded `qwen3:1.7b` (`num_ctx=4096`, CPU-only) consumes **`~1.71–1.77 GB`**.

| Mode | Component RAM Breakdown | Est. Total Aura AI/Voice RAM | Safe at `2.5–4.5 GB` Free? |
| :--- | :--- | :---: | :--- |
| **Idle (No Voice)** | `qwen3:1.7b` (idle unload `5m`) + Aura app | `~0.2 GB` (unloaded) / `~1.9 GB` (loaded) | Yes |
| **Concurrent All-Loaded** | `qwen3:1.7b` (`1.8`) + `whisper.cpp small` (`1.3`) + `Kokoro-82M` (`0.5`) + VAD (`0.03`) | **`~3.6–4.2 GB`** | **RISKY** when only `2.48 GB` free! |
| **Recommended Sequential / Lazy Pipeline** | VAD (`~30 MB`) → load/run `sherpa-onnx` INT8 STT (`~0.35 GB`) → free/idle-unload → run `qwen3:1.7b` (`~1.75 GB`) → run `Kokoro-82M` (`~0.45 GB`) or SAPI (`~0.02 GB`) | **`~0.4–2.2 GB` peak incremental** | **YES — safe & stable on 16 GB!** |

**Strategy:**
1. Keep **Push-to-Talk** as default (zero continuous mic/CPU cost).
2. Use **sequential turn handling** + **lazy loading + idle unload** (e.g., unload STT/TTS after `2–3 min` idle, Ollama `5m`).
3. Gate optional **Wake Word** behind a live free-RAM check (`>= 1.0 GB` free headroom) and explicit user opt-in.
4. Keep **interruption (barge-in)** cheap: cancelling TTS playback stops the audio output stream immediately and triggers `POST /api/chat/cancel` if the LLM is still generating.

---

## 6. Aura Architecture Integration & Security Guarantees

Based on inspection of Aura's current codebase:
- **Frontend:** [App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx) already has a **Voice** drawer (currently marked Phase 5 / inactive), a mic preview toggle button, `AuraCore` states (`idle`, `listening`, `thinking`, `processing`, `speaking`, `error`, `offline`), and `AudioWaveform`.
- **HUD:** [hud.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/hud/hud.tsx) already renders compact `AuraCore` + `AudioWaveform` and calls `aura_hud_chat` (no Tier 2/3 approvals).
- **Tauri Rust Host:** [main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs) & [backend_client.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/backend_client.rs) enforce `ensure_main_window()`, loopback-only HTTP/NDJSON streaming, and `aura_cancel_chat`.
- **Backend:** [main.py](file:///a:/Projects/Aura/services/backend/app/main.py), [ollama.py](file:///a:/Projects/Aura/services/backend/app/providers/ollama.py), and [config.py](file:///a:/Projects/Aura/services/backend/app/core/config.py) enforce Bearer auth, `Host`/`Origin` checks, `qwen3:1.7b` lock, cancellation (`POST /api/chat/cancel`), and Prompt 6 `ApprovalManager` gating.

### Proposed Voice Data Flow (100% Local)
1. **Explicit Mic Permission & Mute:** Default state is **`MUTED / OFF`**. Only clicking Push-to-Talk (or explicitly enabling opt-in Wake Word) opens `Microphone Array (AMD Audio Device)` with a **visible active-mic indicator** in Main Window & HUD.
2. **Audio Stays Local:** PCM audio goes strictly to the local `services/backend/app/voice/` adapter (or future Rust audio capture over loopback) — **zero raw audio is ever sent to Ollama**, cloud APIs, or persisted to disk (`save_voice_recordings = false`). Ephemeral PCM buffers are zeroed/discarded immediately after transcription.
3. **Text-Only Handoff to LLM:** Only the **recognized transcript string** is passed to existing `POST /api/chat/stream` (via `OllamaProvider` → `qwen3:1.7b`). User can review/edit transcript before sending in Push-to-Talk mode.
4. **Zero Security Bypass:** Speech transcripts are treated identically to untrusted typed input — **never** bypassing Prompt 6 `PolicyEngine`, `ToolRegistry` allowlist, `ApprovalManager` Main-Window-only Tier 2 tickets, or Tier 3 blocks.
5. **TTS Playback & Interruption:** Stream sentence chunks into local TTS (`Kokoro-82M` / SAPI fallback) → play to selected output device. Clicking **Stop / Mute** immediately aborts TTS playback **and** calls `/api/chat/cancel` if generation is still running.
6. **Honest Status Indicators:** Expose explicit `voice_state` (`disabled`, `muted`, `listening`, `transcribing`, `speaking`, `stt_unavailable`, `tts_unavailable`, `error`) — never claim voice is active when engines/models are absent.

---

## 7. License Summary Table

| Component | License | Commercial / Redistribution Note |
| :--- | :--- | :--- |
| `sherpa-onnx` framework | **Apache-2.0** | Permissive; keep attribution notices |
| `whisper.cpp` + OpenAI Whisper weights | **MIT** | Permissive; keep attribution notices |
| `Silero VAD` (ONNX) | **MIT** | Permissive |
| `Kokoro-82M` model weights | **Apache-2.0** | Permissive |
| **`espeak-ng` / `espeak-ng-data`** *(used by Kokoro Hindi G2P)* | **GPL-3.0** | **Copyleft!** Separate process / clear notice / legal review required before binary redistribution |
| `Windows SAPI` | Proprietary (OS built-in) | Free on Windows 11; do not redistribute OS DLLs |
| `openWakeWord` default models | **CC BY-NC-SA 4.0** *(code Apache-2.0)* | Non-commercial restriction on default pre-trained wake words |
| Meta `MMS` Hindi VITS | **CC-BY-NC 4.0** | Non-commercial restriction — avoid for commercial distribution |
| `piper1-gpl` | **GPL-3.0-or-later** | Copyleft — avoid bundling without legal review |

---

## 8. Final Recommendation for This Hardware

| Role | Recommended Choice | Why It Fits This PC (`7730U`, `16 GB` RAM, `2.5–4.5 GB` Free, No CUDA) |
| :--- | :--- | :--- |
| **Primary STT** | **`sherpa-onnx`** (INT8 streaming Zipformer EN + optional Indic/Hindi model) | True low-latency streaming, ~200–500 MB RAM, built-in Silero VAD, Apache-2.0, prebuilt Python 3.11 Windows wheel (no CMake required) |
| **Fallback STT** | **`whisper.cpp`** (`base` / `small` `Q5_1` GGML, prebuilt release binary) | Best Hinglish/code-switching accuracy when user has extra RAM free; MIT license |
| **Primary TTS** | **`Kokoro-82M` v1.0 ONNX** (via `sherpa-onnx`, EN + native Hindi `hf_alpha`/`hf_beta`/`hm_omega`/`hm_psi`) | Best natural quality for compact size (~300–600 MB RAM), Apache-2.0 weights *(review GPL-3.0 `espeak-ng` obligation before distributing)* |
| **Fallback TTS** | **Windows SAPI** (`David` / `Hazel` / `Zira` — **EN only**) | `0 MB` download, instant startup, negligible RAM |
| **VAD** | **Silero VAD (ONNX)** | ~2 MB model, `< 1 ms/chunk` on 1 CPU thread, MIT, natively integrated with `sherpa-onnx` |
| **Wake-Word Engine** *(Future, OFF by default)* | **`sherpa-onnx` Keyword Spotting (KWS)** | Open-vocabulary `"HEY AURA"` via config text (zero retraining), Apache-2.0, shares existing `sherpa-onnx` runtime |

---

## 9. Proposed Stage 2 Installation Order & Disk Budget (`A:\AuraModels\speech\`)

*(Pending explicit user approval — **nothing** installed yet!)*

1. `services/backend/app/voice/` adapter interfaces + **Windows SAPI** EN fallback (`0 MB` download, verify play/stop IPC & mute controls first).
2. **`sherpa-onnx`** prebuilt Windows x64 wheel + **Silero VAD ONNX** (`~2 MB`) → `A:\AuraModels\speech\vad\`.
3. **`sherpa-onnx` INT8 streaming EN model** (~`70–150 MB`) → `A:\AuraModels\speech\stt\`; verify Push-to-Talk end-to-end with `qwen3:1.7b`.
4. **`Kokoro-82M` ONNX + voices** (~`150–330 MB` incl. `espeak-ng-data`) → `A:\AuraModels\speech\tts\`; test EN + HI synthesis & barge-in stop.
5. *(Optional)* **`whisper.cpp` prebuilt binary + `base` (`~142 MB`) or `small` (`~466 MB`)** for Hinglish STT testing → `A:\AuraModels\speech\whisper\`.
6. *(Optional, last, OFF by default)* **`sherpa-onnx` KWS model** (`~20–40 MB`) for opt-in `"Hey Aura"`.

- **Total expected disk usage on `A:\`:** **~`0.35–1.0 GB`** (out of **`174.50 GB`** free on `A:\`; `C:\` untouched except small Python wheel site-packages).
- **Expected incremental RAM (sequential mode):** **`~0.35–0.60 GB`** peak above Aura/Ollama baseline.

---

## 10. Risks & Limitations
- **Live free RAM (`2.48 GB`) is tight:** Concurrent LLM + Whisper `small` + Kokoro could trigger paging; sequential lazy load/unload is mandatory.
- **No Hindi SAPI voice:** Hindi TTS requires downloading `Kokoro-82M` (and addressing `espeak-ng` GPL-3.0 obligations if redistributed).
- **Hinglish STT vs TTS mismatch:** `qwen3:1.7b` already showed weak Hinglish phrasing in Stage 2/3, so Devanagari/Hinglish voice chats will sound limited until a stronger local LLM is approved later.
- **Bluetooth Hands-Free profile:** Using `TUNE EASE Hands-Free` mic drops output audio quality to mono 16 kHz HFP on Windows; prefer laptop `Microphone Array` + stereo `Headphones` if audio quality matters.
- **Not tested locally yet:** Actual latency/CPU/accuracy of `sherpa-onnx`, `Kokoro-82M`, and `whisper.cpp` (`NOT TESTED` — Stage 1 is inspection-only).

---

## 11. Exact Files Inspected & Confirmation
- **Inspected:** [config.py](file:///a:/Projects/Aura/services/backend/app/core/config.py), [main.py](file:///a:/Projects/Aura/services/backend/app/main.py), [ollama.py](file:///a:/Projects/Aura/services/backend/app/providers/ollama.py), [mock.py](file:///a:/Projects/Aura/services/backend/app/providers/mock.py), [main.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/main.rs), [backend_client.rs](file:///a:/Projects/Aura/apps/desktop/src-tauri/src/backend_client.rs), [App.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/main/App.tsx), [hud.tsx](file:///a:/Projects/Aura/apps/desktop/src/windows/hud/hud.tsx), [TECH_STACK.md](file:///a:/Projects/Aura/docs/TECH_STACK.md), [PROMPT7_STAGE2_OLLAMA_INTEGRATION_REPORT.md](file:///a:/Projects/Aura/docs/PROMPT7_STAGE2_OLLAMA_INTEGRATION_REPORT.md).
- **Confirmation:** **Zero** packages installed, **zero** models/binaries downloaded, **zero** repositories cloned, **zero** system/env/PATH changes, **zero** microphone accesses/recordings, **zero** existing source edits, and **no Git commit** created. Only `docs/PROMPT8_STAGE1_VOICE_TECHNOLOGY_AUDIT.md` was created.
