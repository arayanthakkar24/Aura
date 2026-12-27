# Aura — Development Environment Report

- **Generated:** 2026-12-27 (Local time, IST / UTC+05:30)
- **Workspace:** `a:\Projects\Aura` (currently empty; no source files or Git repo yet)
- **Inspection Mode:** Read-only diagnostics only. No packages were installed, no models were downloaded, no system settings were modified, and no credentials/tokens/SSH keys/personal files were read.

---

## Executive Summary

| Area | Status | Notes |
| :--- | :--- | :--- |
| **OS & Architecture** | Ready | Windows 11 Home Single Language 26H2 (Build `26300.10075`), 64-bit (`x64`) |
| **Hardware (CPU / RAM / GPU)** | Moderate (CPU-bound AI) | Ryzen 7 7730U (8C/16T), 16 GB RAM (15.34 GB usable), integrated AMD Radeon GPU (no NVIDIA/CUDA) |
| **Disk Space** | Caution on `C:\` | `A:\` has **181.34 GB free**; `C:\` has only **49.19 GB free** (80% used) |
| **Python / pip** | Installed (Outdated patch) | Python `3.11.0`, pip `26.2.1` |
| **Node.js / npm** | Installed | Node `v26.7.0` (active via `nvm-windows 1.2.2`), npm `11.19.0` |
| **Git** | Installed | Git `2.55.0.windows.3` (plus GitHub CLI `2.102.0`) |
| **Rust / Cargo** | **Missing** | Required if Aura uses Rust / Tauri / native core |
| **Java JDK** | Installed (Outdated patch, `JAVA_HOME` unset) | Oracle JDK `21.0.1` LTS |
| **Android SDK / Build Tools** | **Missing** | Required for Android companion/mobile builds (`adb`, `sdkmanager`, build-tools) |
| **Visual Studio C++ Build Tools / Windows SDK** | **Missing** | Only VC++ Redistributables are installed; no `cl.exe`, no `vswhere.exe`, no Windows SDK |

---

## 1. Windows Version & Architecture

| Property | Value |
| :--- | :--- |
| **Edition / Caption** | Microsoft Windows 11 Home Single Language |
| **Display Version** | `26H2` |
| **OS Version / Build** | `10.0.26300` (Build `26300.10075`) |
| **Edition ID** | `CoreSingleLanguage` |
| **Architecture / System Type** | `64-bit` / `x64-based PC` |
| **PowerShell** | Windows PowerShell `5.1.26100.10068` |
| **Windows Developer Mode** | Enabled (`AllowDevelopmentWithoutDevLicense = 1`) |

---

## 2. Hardware: CPU, RAM, GPU & Disk Space

### CPU
- **Model:** AMD Ryzen 7 7730U with Radeon Graphics
- **Manufacturer / Architecture:** AuthenticAMD, `x64` (`Architecture: 9`)
- **Cores / Logical Processors:** `8` cores / `16` threads
- **Base Clock:** `2000 MHz` (2.0 GHz)
- **Hardware Virtualization:** `VirtualizationFirmwareEnabled: True`
  - *Note:* `SecondLevelAddressTranslationExtensions` reported `False` from `Win32_Processor`; on Windows systems with WSL 2 / Hyper-V active, Windows commonly masks SLAT from the root query even when supported by the CPU. WSL 2 (`docker-desktop`) is active on this machine.

### RAM
- **Installed Modules:** 2 × 8 GB Samsung `M471A1G44CB0-CWE` DDR4-3200 (dual-channel, 16 GB physical)
- **Total Usable Physical RAM:** `15.34 GB` (`16,474,550,272` bytes — remainder reserved by firmware/iGPU)
- **Free RAM at Inspection Time:** `5.16 GB` (~10.18 GB in active use)

### GPU
- **Adapter:** AMD Radeon (TM) Graphics (Integrated, `0x15E7`)
- **Driver Version / Date:** `31.0.21916.2` (`2024-06-18`)
- **Dedicated Adapter RAM Reported:** `0.5 GB` (uses shared system memory beyond aperture)
- **Resolution:** `1920 × 1080`
- **Discrete NVIDIA GPU / CUDA:** Not present (`nvidia-smi` not found)

### Storage
- **Physical Disk:** `SOLIDIGM SSDPFKNU512GZH` — NVMe SSD, `476.94 GB`, Health: `Healthy`

| Drive | Used | Free | Total | Notes |
| :--- | :---: | :---: | :---: | :--- |
| **`A:\`** | 53.03 GB | **181.34 GB** | 234.37 GB | Houses `a:\Projects\Aura` — recommended for SDKs, caches & models |
| **`C:\`** | 191.54 GB | **49.19 GB** | 240.73 GB | System drive (~80% full) — avoid filling with large SDKs/emulators/models |

### Local AI Feasibility Assessment (Conservative)
> **Important:** This laptop should **not** be assumed capable of running large local AI models.

- **No discrete GPU / no CUDA / 16 GB shared RAM / ~5 GB free under typical desktop load** means local LLM workloads are **CPU-bound and memory-constrained**.
- **Not practical locally:** Large models (13B+, 30B, 70B), heavy training/fine-tuning, or high-throughput concurrent inference.
- **Realistic local envelope:**
  - Lightweight embeddings, VAD, classification, and small speech-to-text models (e.g., ONNX Runtime / `whisper.cpp` tiny–small quantized) — good fit.
  - Small quantized LLMs (GGUF `Q4_K_M` / `Q4_0` via CPU inference): **1B–3B** parameters comfortably; **4B–7B** only with tight context windows and heavy background apps closed (expect modest token speed).
- **Architecture takeaway for Aura:** Build a **model-provider abstraction** that defaults to privacy-preserving, lightweight local processing and allows optional, explicit-consent connections to a user-chosen self-hosted or encrypted remote backend when heavier reasoning is needed.

---

## 3. Python & pip

| Tool | Status | Version | Path |
| :--- | :--- | :--- | :--- |
| `python` | Installed | `Python 3.11.0` | `C:\Users\araya\AppData\Local\Microsoft\WindowsApps\python.exe` (redirects to real install) |
| `python3` | Installed | `Python 3.11.0` | `C:\Users\araya\AppData\Local\Microsoft\WindowsApps\python3.exe` |
| `py` launcher | Installed | Launcher `3.13.6150.0` (`-V:3.11 *`) | `py.exe` |
| Direct binary | Installed | `Python 3.11.0` | `C:\Users\araya\AppData\Local\Programs\Python\Python311\python.exe` |
| `pip` / `pip3` | Installed | `pip 26.2.1` | `C:\Users\araya\AppData\Local\Programs\Python\Python311\Scripts\pip.exe` |

**Notes:**
- `Python 3.11.0` is the initial release (missing subsequent 3.11.x security/bugfix patches). Consider updating to the latest Python 3.11.x or 3.12.x security patch release when approved.
  - Official source: https://www.python.org/downloads/windows/
- Always use project-isolated virtual environments (`.venv`) instead of global `pip install`.

---

## 4. Node.js & npm

| Tool | Status | Version | Path |
| :--- | :--- | :--- | :--- |
| `node` | Installed | `v26.7.0` (active) | `C:\nvm4w\nodejs\node.exe` → symlink to `C:\Users\araya\AppData\Local\nvm\v26.7.0` |
| `npm` | Installed | `11.19.0` | `C:\nvm4w\nodejs\npm.ps1` |
| `npx` | Installed | `11.19.0` | `C:\nvm4w\nodejs\npx.ps1` |
| `pnpm` | Missing | — | Not found in `PATH` |
| `nvm` (`nvm-windows`) | Installed | `1.2.2` | `C:\Users\araya\AppData\Local\nvm\nvm.exe` |

**Installed Node versions in `nvm-windows`:**
- `* 26.7.0` (currently active, 64-bit)
- `26.4.0` *(also still listed in Windows uninstall registry)*
- `24.19.0`

**Note:** `pnpm` is optional (only needed if we choose it as the JS package manager for monorepo/strict dependency isolation). Official source: https://pnpm.io/installation (or via Corepack/npm after approval).

---

## 5. Git (and Related VCS Tooling)

| Tool | Status | Version | Path |
| :--- | :--- | :--- | :--- |
| `git` | Installed | `git version 2.55.0.windows.3` | `C:\Program Files\Git\cmd\git.exe` |
| `gh` (GitHub CLI) | Installed | `2.102.0` (`2026-09-30`) | Available in `PATH` |

---

## 6. Rust & Cargo

| Tool | Status | Version | Path |
| :--- | :--- | :--- | :--- |
| `rustc` | **Missing** | — | Not found in `PATH` or `~/.cargo/bin` |
| `cargo` | **Missing** | — | Not found in `PATH` or `~/.cargo/bin` |
| `rustup` | **Missing** | — | Not found in `PATH` or `~/.rustup` |
| `CARGO_HOME` / `RUSTUP_HOME` | Unset | — | — |

- **Why it is needed:** Required if Aura uses **Rust** for its privacy-first core engine, cryptographic/memory modules, or **Tauri** desktop application shell (note: **Microsoft Edge WebView2 Runtime `159.0.4402.78`** is already installed, which pairs well with Tauri).
- **Important prerequisite on Windows:** Installing the MSVC Rust target (`x86_64-pc-windows-msvc`) requires **Visual Studio C++ Build Tools + Windows SDK** (see Section 8).
- **Disk tip:** On install, consider setting `CARGO_HOME` and `RUSTUP_HOME` to a folder on `A:\` to preserve `C:\` space.
- **Official installation source:**
  - Rustup (`rustup-init.exe`): https://rustup.rs/
  - Official guide: https://www.rust-lang.org/tools/install

---

## 7. Android SDK, Java JDK & Android Build Tools

| Component | Status | Details |
| :--- | :--- | :--- |
| **Java JDK (`java` / `javac`)** | Installed (Outdated patch) | Oracle Java SE Development Kit `21.0.1` LTS (`2023-10-17`, 64-bit) at `C:\Program Files\Java\jdk-21` (on `PATH` via `C:\Program Files\Common Files\Oracle\Java\javapath\`) |
| **`JAVA_HOME`** | **Unset** | Should point to `C:\Program Files\Java\jdk-21` (or updated JDK 21) for Gradle/Android CLI builds |
| **Android Studio** | **Missing** | Not found at `C:\Program Files\Android\Android Studio` or in uninstall registry |
| **Android SDK** | **Missing** | Not found at `%LOCALAPPDATA%\Android\Sdk` or common `C:\` / `A:\` paths |
| **`ANDROID_HOME` / `ANDROID_SDK_ROOT`** | **Unset** | — |
| **`adb` / `sdkmanager` / `gradle`** | **Missing** | Not found in `PATH` |
| **Existing user caches** | Present | `C:\Users\araya\.android\` (cache + `analytics.settings`) and `C:\Users\araya\.gradle\` (Gradle `9.1.0` wrapper dist & caches) |

- **Why Android SDK & Build Tools are needed:** Required only when building, debugging, signing, or testing an **Android companion app** (e.g., native Kotlin, Tauri Mobile, or cross-platform Android build). Includes Platform-Tools (`adb`), Build-Tools, Android SDK Platforms, and optionally NDK/CMake if compiling Rust/C++ for Android.
- **Disk tip:** The Android SDK + NDK + Emulator system images easily consume 10–25+ GB. Install the SDK to **`A:\`** (setting `ANDROID_HOME` and optionally `GRADLE_USER_HOME` on `A:\`) to avoid exhausting `C:\`.
- **Official installation sources:**
  - Android Studio & Command-Line Tools: https://developer.android.com/studio
  - Updated JDK 21 LTS (recommended security patch upgrade over `21.0.1`):
    - Eclipse Temurin (OpenJDK): https://adoptium.net/temurin/releases/?version=21
    - Oracle JDK 21: https://www.oracle.com/java/technologies/downloads/#java21

---

## 8. Visual Studio C++ Build Tools & Windows Build Tools

| Component | Status | Details |
| :--- | :--- | :--- |
| **Visual Studio / Build Tools Installer (`vswhere.exe`)** | **Missing** | Not found at `C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe` |
| **MSVC Compiler (`cl.exe`)** | **Missing** | Not found in `PATH` or under `Microsoft Visual Studio` directories |
| **Windows 10/11 SDK** | **Missing** | `C:\Program Files (x86)\Windows Kits\10\Include` does not exist |
| **Visual Studio Directories** | Empty leftovers | `C:\Program Files\Microsoft Visual Studio\2022` and `C:\Program Files (x86)\Microsoft Visual Studio\Shared` exist but are empty |
| **VC++ Redistributables** | Installed | Runtime-only packages (2008, 2010, 2012, 2013, 2022/v14 `14.50.35719`) — **cannot compile code** |
| **`cmake`** | **Missing** | Not found in `PATH` |
| **`ninja`** | **Missing** | Not found in `PATH` |

- **Why they are needed:**
  - **Visual Studio C++ Build Tools** (workload: *"Desktop development with C++"* including MSVC v143+ toolset and Windows 10/11 SDK) is required to compile **Rust MSVC binaries**, **Tauri Windows apps**, **native Node.js addons (`node-gyp`)**, and **Python packages with C/C++ extensions** (or local engines like `llama.cpp` / `whisper.cpp`).
  - **CMake / Ninja** are needed if Aura builds C/C++ native libraries directly (e.g., `llama.cpp`, `whisper.cpp`, or certain Rust `-sys` crates).
- **Official installation sources:**
  - Visual Studio C++ Build Tools: https://visualstudio.microsoft.com/visual-cpp-build-tools/
  - CMake: https://cmake.org/download/
  - Ninja: https://ninja-build.org/

---

## 9. Other Relevant Tools Detected

| Tool | Version / Status | Relevance to Aura |
| :--- | :--- | :--- |
| **Microsoft Edge WebView2 Runtime** | `159.0.4402.78` | Already installed — ready for Tauri desktop UI on Windows |
| **Docker Desktop** | `4.90.0` (Docker Engine CLI `29.7.2`) | Available if isolated/containerized dev services are desired (uses WSL 2) |
| **winget** | `v1.30.320` | Available for scripted, reproducible installs once approved |
| **Antigravity IDE / Antigravity** | `2.10.0` / `2.33.0` | Current development IDE |
| **Ollama** | Not installed | Optional later if a local model runner is chosen (not required) |

---

## 10. Security & Hygiene Findings (Read-Only Observations)

1. **Outdated patch versions on existing runtimes:**
   - Python `3.11.0` (Oct 2022) and Oracle JDK `21.0.1` (Oct 2023) are missing subsequent security patch releases. Updating both to current patch levels before handling sensitive data is strongly recommended.
2. **Tight system drive (`C:\`):**
   - With `49.19 GB` free, installing VS Build Tools + Android SDK + Rust directly on `C:\` risks dropping free space to unhealthy levels. Route SDKs, build caches, and any local model files to `A:\`.
3. **Unset toolchain environment variables:**
   - `JAVA_HOME`, `ANDROID_HOME`, `ANDROID_SDK_ROOT`, `CARGO_HOME`, and `RUSTUP_HOME` are currently unset.
4. **Windows Developer Mode enabled:**
   - Allows non-elevated symlinks and sideloaded dev apps (convenient for dev workflows, slightly broader local surface area — keep awareness when testing untrusted packages).
5. **No repository initialized yet:**
   - Before writing code, initialize Git in `a:\Projects\Aura` with a strict `.gitignore` covering `.env`, secrets, local databases, model weights, and build artifacts.

---

## 11. Recommended Next Steps (Awaiting User Approval)

No changes have been made. Please confirm which target architecture Aura will start with before we install anything:

1. **Desktop / Core-first (Windows, e.g., Tauri + Rust + Web UI or Python backend):**
   - Install **Visual Studio C++ Build Tools** (*Desktop development with C++* + Windows SDK).
   - Install **Rust & Cargo** via `rustup` (storing `CARGO_HOME` / `RUSTUP_HOME` on `A:\`).
   - Optionally patch **Python 3.11.x** and add **CMake** only if building native C/C++ inference engines.
2. **Android companion app (when ready):**
   - Patch **JDK 21 LTS** and configure `JAVA_HOME`.
   - Install **Android SDK Command-Line Tools** (or **Android Studio**) pointing `ANDROID_HOME` to `A:\`.
3. **Project bootstrap:**
   - Initialize Git and baseline architecture/security docs (`docs/`) once you approve the stack.
