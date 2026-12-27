# Aura — Prompt 8 Stage 4 Report: Offline Text-to-Speech (TTS)

- **Date:** 2026-12-28
- **Status:** Complete (adapters, bounded queue, encrypted settings persistence, SAPI EN active; **Kokoro-82M download NOT performed** pending explicit GPL-3.0 `espeak-ng` license approval)
- **Git Commit:** None (`HEAD` remains `6e108f8`)

## 1. Official Model Metadata Audited (No Auto-Download)
| Artifact | Size | Published SHA-256 | License & Note |
| :--- | :---: | :--- | :--- |
| `kokoro-multi-lang-v1_0.tar.bz2` | `333.7 MB` | `554078e536e7f426be00f3bda601307dbc26b3baa3607af962abe61fe167c25c` | Weights **Apache-2.0** (4 Hindi voices: `hf_alpha`, `hf_beta`, `hm_omega`, `hm_psi` + EN) · **⚠ Bundled `espeak-ng-data` is GPL-3.0** |
| **Windows SAPI** (active now) | `0 MB` | OS built-in | English only (`Microsoft David`, `Hazel`, `Zira`) |

## 2. Implemented Modules
- [tts_config.py](file:///a:/Projects/Aura/services/backend/app/voice/tts_config.py): `TtsPreferences` (`engine`, `voice`, `speed` `0.5–2.0`, `volume` `0.0–1.0`, `auto_speak=False`), `KOKORO_VOICES`.
- [tts_engine.py](file:///a:/Projects/Aura/services/backend/app/voice/tts_engine.py): `TtsEngine` ABC, **`WindowsSapiTtsAdapter`** (real `Rate` & `Volume`, text piped over `stdin`, instant `stop()`), and **`KokoroSherpaTtsEngine`** (`sherpa_onnx.OfflineTts`, CPU-only, RAM guard, `winsound.SND_MEMORY` zero-disk playback).
- [tts_manager.py](file:///a:/Projects/Aura/services/backend/app/voice/tts_manager.py): Bounded 8-sentence queue, immediate cancel/stop, automatic cleanup, encrypted SQLCipher `settings` persistence (`voice.tts_preferences`).
- Authenticated API routes in [main.py](file:///a:/Projects/Aura/services/backend/app/main.py): `/api/voice/tts/{status,preferences,speak,stop}`.
- `repository.py`: Added `get_setting()` / `set_setting()` on `ConversationRepository` (encrypted SQLCipher `settings` table; zero secrets stored).

## 3. Verification
- Covered in [test_voice_stages_4_to_7.py](file:///a:/Projects/Aura/services/backend/tests/test_voice_stages_4_to_7.py): SQLCipher persistence round-trip, queue bound (`<= 8`), stop/cancel, missing Kokoro clean fallback, Hindi availability reported honestly as `False` until Kokoro is approved & installed.
- Full backend `pytest -q`: **`71 passed`**, `0 failed` (exit `0`).
