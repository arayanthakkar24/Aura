# Third-Party Licenses & Attribution Audit — OpenUltron Reference

> **Purpose:** Document licensing obligations identified during the static-only audit of `https://github.com/codeWithNitish01/OpenUltron` (`main` branch, 2026-12-27). **Not legal advice.** Aura is built as a separate, clean project; if any code or concept is later adapted verbatim from OpenUltron, these notices must be preserved.

- **Related Docs:** [REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md) · [MODULE_MAPPING.md](MODULE_MAPPING.md) · [SECURITY_AUDIT.md](SECURITY_AUDIT.md) · [TECH_STACK.md](TECH_STACK.md)

---

## 1. Repository & Derivative-Work Licenses

| Component | Source / Owner | License | Attribution / Obligation | Aura Status |
| :--- | :--- | :--- | :--- | :--- |
| **OpenUltron** | `codeWithNitish01/OpenUltron` (Copyright 2026 Nitish) | **Apache-2.0** (`LICENSE`) | Retain `LICENSE`, copyright notices, and relevant `NOTICE` entries if distributing copied/derivative code; document modifications; **no trademark/branding rights granted** (do not copy Ultron name/logo). | Reference only (0 verbatim files copied) |
| **Stanford OpenJarvis** *(upstream)* | `open-jarvis/OpenJarvis` (Hazy Research & Scaling Intelligence Lab, Stanford University; paper `arXiv:2605.17172`) | **Apache-2.0** (per `NOTICE`) | Must retain OpenJarvis copyright/attribution paragraph from `NOTICE` if any OpenJarvis-derived code is reused. | Reference only |
| **OpenPhoneUse** *(in `android/CREDITS.md`)* | `joungminsung/OpenPhoneUse` (Copyright 2026 joungminsung) | **MIT** | Retain full MIT copyright & permission notice if any code from `PilotService.kt` is reused. | **Excluded** (deferred) |
| **Ultron instant commands** *(in `android/CREDITS.md`)* | Contributed by Vikas Kashyap (`#83`) | Under repo **Apache-2.0** | Retain attribution if adapted. | **Excluded** |
| **Lee Perry-Smith 3D Head Scan** (`frontend/public/sentinel`) | Lee Perry-Smith (Infinite Realities), loaded via `three.js` examples | **CC-BY-3.0** | Attribution + change indication required if used. | **EXCLUDED** (branding/visual look — do not copy!) |
| **three.js** | three.js authors | **MIT** | Retain MIT license notice if bundled. | **Not used** |
| **WeSpeaker ResNet34-LM** (`voxceleb_resnet34_LM.onnx`) | WeSpeaker authors (`wenet-e2e/wespeaker`, Hugging Face) | **CC-BY-4.0** | Attribution + link to license + note any changes if downloaded/used. | Optional future evaluation only |

---

## 2. Key Dependency Manifest Notes (Not Exhaustive SBOM)

Because Aura is **not** adopting OpenUltron's manifests verbatim, this highlights notable licensing and risk items observed in `pyproject.toml`, `frontend/package.json`, and `rust/Cargo.toml`:

### Python (`pyproject.toml` — Core & Key Extras)
- **Permissive (typical):** `fastapi` (MIT), `uvicorn` (BSD-3-Clause), `pydantic` (MIT), `httpx` (BSD-3-Clause), `psutil` (BSD-3-Clause), `tomlkit` (MIT), `faster-whisper` (MIT), `sounddevice` (MIT), `soundfile` (BSD-3-Clause), `kokoro` (Apache-2.0).
- **Watch items / exclusions in OpenUltron:**
  - `posthog` — **Exclude** from Aura (telemetry SDK).
  - `edge-tts` — Unofficial wrapper around Microsoft Edge online TTS (**cloud service**, non-local; verify service ToS — **exclude** from Aura's local-only default!).
  - `nvidia-ml-py` / `pynvml` — Unnecessary on this AMD iGPU laptop.
  - `mining-pearl-cpu` (`pearl_mining`, `pearl_gateway`, `miner_base`) — Not on PyPI; external build-from-pin licenses not auditable from `pyproject.toml`. **Exclude.**
  - `av` (PyAV) / FFmpeg transitively via `faster-whisper` — Review FFmpeg LGPL/GPL build flags of bundled wheels before redistributing desktop installers.
  - `espeak-ng` (referenced comment for `kokoro` G2P fallback) — **GPL-3.0** if bundled as a binary! Verify licensing before distributing `espeak-ng` with a closed or differently licensed installer.
  - `openwakeword` — Check both library license and pre-trained wake-word model weights separately if ever evaluated.

### Frontend (`frontend/package.json`)
- **Permissive (typical):** `react` (MIT), `typescript` (Apache-2.0), `vite` (MIT), `@tauri-apps/api` (MIT/Apache-2.0), `tailwindcss` (MIT), `lucide-react` (ISC), `zustand` (MIT), `katex` (MIT).
- **Exclude from Aura:** `posthog-js`, `@tauri-apps/plugin-shell` (security posture), `@tauri-apps/plugin-updater` (unless Aura sets up its own signed release infrastructure).

### Rust (`rust/Cargo.toml`)
- Core crates (`serde`, `tokio`, `reqwest`, `rusqlite`, `sha2`, `uuid`, `ed25519-dalek`, `url`) are standard dual **MIT / Apache-2.0** (verify full transitive tree with `cargo deny` / `cargo about` before Aura release builds).

### AI Model Weights (Separate from Runtime License!)
- **Ollama** runtime is **MIT**, and **Whisper** weights are **MIT**, **Kokoro-82M** is **Apache-2.0**.
- Individual LLM weights (e.g., Qwen, Llama, Gemma, Mistral variants) have **independent model licenses** (ranging from Apache-2.0/MIT to custom community/use-restriction licenses). Aura's future model manager must display the exact license name and link before downloading any weight.

---

## 3. Compliance Checklist If Any OpenUltron Code Is Later Adapted

Currently Aura contains **zero** code copied from OpenUltron. If we later copy or port any specific helper (e.g., `ssrf.py` CIDR logic or `file_policy.py` symlink-chain helper):
1. Include the full **Apache-2.0 `LICENSE`** text in Aura's repo/distribution.
2. Add an entry to Aura's `NOTICE` file attributing **OpenUltron** (Copyright 2026 Nitish) and **OpenJarvis** (Hazy Research / Scaling Intelligence Lab, Stanford University).
3. Add a brief header comment in the adapted file stating it was adapted from OpenUltron and noting modifications made.
4. **Never** copy OpenUltron / Ultron logos, icons, product names, README text, or the `CC-BY-3.0` humanoid sentinel head scan.
5. Run automated license checks (`pip-licenses`, `cargo-deny`, npm license checker) before shipping any Aura release.

---

## 4. Exact OpenUltron `NOTICE` Summary (For Reference)
- Derivative work of **OpenJarvis** (`https://github.com/open-jarvis/OpenJarvis`, `Apache-2.0`, Hazy Research & Scaling Intelligence Lab, Stanford University).
- States explicitly that OpenUltron is independent and not affiliated with or endorsed by OpenJarvis authors or Stanford University.
- Attributes the `frontend/public/sentinel` head scan to Lee Perry-Smith (Infinite Realities, `CC-BY-3.0`), `three.js` (`MIT`), and `WeSpeaker ResNet34-LM` (`CC-BY-4.0`).

---

## 5. Aura Active Dependency Attributions (Decision D-1 — SQLCipher)

| Component | Version | License | Source / Copyright | Obligation |
| :--- | :---: | :--- | :--- | :--- |
| **`sqlcipher3`** | `0.7.0` | **zlib/libpng** | `coleifer/sqlcipher3` (Copyright 2004–2007 Gerhard Häring, `pysqlite3` lineage; wheel `sqlcipher3-0.7.0-cp311-cp311-win_amd64.whl`, SHA-256 `a42a8d312cb7f51ae4e0be346188b9720eeebb9b924e026220e7c9d56218fa0f`) | Do not misrepresent origin; retain license notice (`sqlcipher3-0.7.0.dist-info/licenses/LICENSE`). |
| **SQLCipher Community Edition** | `4.22.0 community` *(bundled)* | **BSD-3-Clause** | `sqlcipher/sqlcipher` (Copyright Zetetic LLC) | Retain copyright, conditions, disclaimer, and no-endorsement clause in binary/source distributions. |
| **OpenSSL** | *(statically linked in wheel)* | **Apache-2.0** | `openssl.org` (The OpenSSL Project) | Retain Apache-2.0 license notice in distributions. |
