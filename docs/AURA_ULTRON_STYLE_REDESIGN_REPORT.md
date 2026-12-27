# Aura — ULTRON-Style Holographic Redesign & HTTP Fix Report

- **Date:** 2026-12-28 (Local time, IST / UTC+05:30)
- **Workspace:** `A:\Projects\Aura`
- **Status:** **Complete & Verified** — **no Git commit created**, **no new packages installed**, **no security features weakened**, **no Prompt 6/7/8 started**.

---

## 1. Backend Error Root Cause & Fix (`Malformed HTTP response from backend`)

### Observed Symptoms
- UI showed: `Malformed HTTP response from backend`, `BACKEND OFFLINE`, `LOCAL: MOCK`, `DB NOT ACTIVE`.

### Exact Root Cause (Reproduced Live Against `app.server` + Uvicorn/h11)
In `apps/desktop/src-tauri/src/backend_client.rs`, `loopback_request()` called:
```rust
let _ = stream.shutdown(Shutdown::Write);
```
immediately after flushing the HTTP/1.1 request. On **Windows + Uvicorn/h11**, sending an immediate TCP `FIN` causes the server handler to abort before writing the response, returning **`0` bytes**:

```text
WITH SHUT_WR bytes received:    0 b''
WITHOUT SHUT_WR bytes received: 425 b'HTTP/1.1 200 OK\r\ncontent-length: 186\r\n...'
```

Note that `A:\AuraData\aura.db` had already been created (`4096` bytes, **locked by the running backend**, confirming Windows Credential Manager + SQLCipher startup succeeded — only the Rust socket read was returning `0` bytes!).

### Fix Applied
- Removed `stream.shutdown(Shutdown::Write)` from `apps/desktop/src-tauri/src/backend_client.rs` (`Connection: close` cleanly terminates the socket after Uvicorn flushes the full response).
- Added explicit empty-response error handling (`"Backend closed connection without sending an HTTP response"`).
- Added Rust regression test `loopback_request_receives_full_response_without_premature_fin` (**PASS**).
- Preserved honest UI status logic: **`SQLCipher AES-256`** displays *only* after `/api/status` returns `encryption_decision === "sqlcipher"` and `persistence_mode === "sqlite"`.

---

## 2. ULTRON Reference Analysis & Design Mapping

Inspected OpenUltron's public layout architecture read-only (`README.md`, `frontend/src/components/Layout.tsx`, `SystemPulse.tsx`, `frontend/src/pages/UltronPage.tsx`, `frontend/src/index.css`, `frontend/src-tauri/src/overlay.html`). **Zero OpenUltron code, assets, logos, or branding were copied.**

| OpenUltron Reference Pattern | Original Aura Recreation *(Obsidian / Midnight Navy / Electric Cyan / Ice Blue / Deep Violet)* |
| :--- | :--- |
| Full-bleed holographic stage (no heavy left sidebar) | Full-bleed `100vw × 100vh` obsidian stage with animated drift grid (`56px`), faint scanline vignette, and radial core illumination |
| Travelling top system pulse (`SystemPulse.tsx`) | `2px` top **System Pulse** beam (cyan/violet drift when thinking, crimson on error, muted when offline) |
| Top command bar with digital clock & drawers | Brand mark + **`AURA`** tracked wordmark · center compact nav pill bar (**Core · History · Memory · Voice · Tools · Auto · Privacy · Settings**) · live `tabular-nums` **HH:MM:SS clock + date**, **HUD**, and **Sync** |
| Dominant central neural dust-cloud Core | **3D Projected Fibonacci-Sphere Neural Particle Core** (`<canvas>`, 220 depth-sorted particles + subtle neural links + state-driven ripple/contraction) framed by **4 counter-rotating SVG rings** (72-tick calibration scale, orbital violet/cyan nodes, iris arcs, inner stabilizer) + volumetric luminous nucleus |
| Left floating transcript overlay (`jv-log`) | Floating **Transcript** glass panel (`min(326px, 26vw)`) with holographic corner ticks, live messages, `+ New` and `All (N)` triggers |
| Right floating telemetry rail (`jv-right`) | Floating mask-faded rail (`min(304px, 24vw)`) with **Security Matrix**, **Quick Directives**, and live **Session Activity** feed |
| Bottom floating command capsule (`jv-bar`) | Centered glass command capsule (`min(760px, 100%)`) with voice preview toggle, input, luminous **Transmit** button, and inline hints |
| Slide-over glass drawers (`jv-drawer`) | Working drawers over blurred scrim for **History**, **AI Memory**, **Voice Assistant (7-state Core preview)**, **Tools**, **Automation (4-tier matrix)**, **Privacy & Security**, and **Settings** |
| Separate holographic HUD | Transparent frameless always-on-top **`310×340`** window at bottom-right work-area corner (`24px` margin) featuring a compact **`102px` 3D Particle Aura Core**; click expands glass command drawer, double-click opens Main Window |

---

## 3. Animation & Performance Implementation (AMD Radeon iGPU-Friendly)

- **3D Neural Particle Cloud:** Pure 2D HTML5 `<canvas>` math (no WebGL shader overhead, no Three.js dependency, capped DPR `<= 2`, 220 points on main Core / 72 on HUD Core).
- **7 Distinct States:** `idle`, `listening`, `thinking`, `processing`, `speaking`, `error` (subtle rose warning), `offline` (dimmed static slate).
- **CSS Transform / Opacity Animations:** Rotating SVG rings, acoustic waveform bars, travelling top beam, drifting holographic grid, drawer slide-in, HUD pop-in, and message fade-in.
- **Reduced Motion:** Full `@media (prefers-reduced-motion: reduce)` override plus canvas animation stop under reduced motion or `offline`.

---

## 4. Files Modified

- `apps/desktop/src-tauri/src/backend_client.rs` (fixed `SHUT_WR` premature TCP FIN bug + empty-response error + loopback regression test)
- `apps/desktop/src-tauri/tauri.conf.json` (HUD `310×340`)
- `apps/desktop/src/styles/tokens.css` (refined obsidian/cyan/indigo/violet glass tokens)
- `apps/desktop/src/components/AuraCore.tsx` & `AuraCore.css` (3D Fibonacci-sphere particle cloud + 4 counter-rotating rings + inner nucleus)
- `apps/desktop/src/windows/main/App.tsx` & `main.css` (full-bleed ULTRON-style holographic command center + slide-over drawers)
- `apps/desktop/src/windows/hud/hud.tsx` & `hud.css` (satellite 3D-core HUD + glass expand drawer)
- `apps/desktop/src/lib/aura.test.tsx` (updated assertions for full command-center layout & 3D Core states)
- `docs/AURA_ULTRON_STYLE_REDESIGN_REPORT.md` (this report)

---

## 5. Verification Results (`48/48` Tests Passing)

| Check | Result | Exit Code |
| :--- | :--- | :---: |
| **`vitest run`** (`apps/desktop`) | **`6 passed`** (`46ms` — command center layout, panels, honest `DB Not Active`, all 7 3D Core states, HUD, IPC client) | **`0`** |
| **`npx tsc --noEmit`** | **Pass** (0 errors) | **`0`** |
| **`npm run build`** (`vite v8.4.6`) | **Pass** (`156ms`) | **`0`** |
| **`cargo check`** (`src-tauri`) | **Pass** (0 errors, 0 warnings, `1.68s`) | **`0`** |
| **`cargo test`** (`src-tauri`) | **`13 passed`** (incl. new `loopback_request_receives_full_response_without_premature_fin` & `locate_backend_finds_repo_venv_even_with_external_target_dir`) | **`0`** |
| **`pytest`** (`services/backend`) | **`29 passed`**, 1 Starlette `httpx2` warning | **`0`** |
| **`ruff check app tests`** | **`All checks passed!`** | **`0`** |
| **Live `SHUT_WR` reproduction** | Confirmed `WITH SHUT_WR = 0 bytes` vs `WITHOUT SHUT_WR = 425 bytes (HTTP/1.1 200 OK)` | **`0`** |

---

## 6. Remaining Limitations & How to Visually Inspect

1. **Close any old running Aura window first**, then restart so the fixed Rust binary and redesigned UI load:
   ```powershell
   cd A:\Projects\Aura\apps\desktop
   npm run tauri dev
   ```
   Verify the status ribbon turns green: **`BACKEND ONLINE`**, **`LOCAL · MOCK`**, **`SQLCIPHER AES-256`**, **`127.0.0.1 ONLY`**.
2. **Screenshots not captured automatically:** This non-interactive tool session cannot capture live Windows GUI screenshots of the running WebView2 desktop windows. Please inspect the live Main Window and bottom-right Floating HUD on your monitor.
3. **Unimplemented future phases stay honestly labeled:** Voice STT/TTS (**Phase 5**), non-shell Tools & 4-tier Automation (**Phase 4**), interactive Memory editing, and Ollama (**Phase 3**).
4. **No Git commit created; Prompt 6/7/8 not started; zero security controls weakened.**
