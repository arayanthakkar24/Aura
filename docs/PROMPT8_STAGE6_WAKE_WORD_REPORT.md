# Aura — Prompt 8 Stage 6 Report: Optional Wake Word ("Hey Aura")

- **Date:** 2026-12-28
- **Status:** Complete Engine & Guardrails (**strictly OFF by default**; **model NOT downloaded** pending explicit user approval)
- **Git Commit:** None (`HEAD` remains `6e108f8`)

## 1. Audited Official Model Metadata (No Auto-Download)
| Artifact | Size | License / Status |
| :--- | :---: | :--- |
| `sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2` | `16.8 MB` | Official `k2-fsa/sherpa-onnx` `kws-models` release; open-vocabulary `"HEY AURA"` (zero retraining). `DIGEST=None` on GitHub asset metadata — verify hash from release checksum / compute & pin upon approved download. |

*(Avoided `openWakeWord` default pre-trained models due to `CC BY-NC-SA 4.0` non-commercial restrictions.)*

## 2. Implemented Guardrails
- Implemented [wake_word.py](file:///a:/Projects/Aura/services/backend/app/voice/wake_word.py) (**`SherpaKwsWakeWordEngine`** wrapping `sherpa_onnx.KeywordSpotter`).
- Strictly **`enabled=False`** by default; zero automatic mic capture or background threads at startup.
- RAM headroom gate (`min_free_ram_gb=1.0`) blocks enabling when memory is tight.
- Immediate disable (`POST /api/voice/wake-word/disable`) unloads ONNX session cleanly; Push-to-Talk always remains available.
- API routes in [main.py](file:///a:/Projects/Aura/services/backend/app/main.py): `/api/voice/wake-word/{status,configure,disable}`; `server.py` calls `wake_word.disable()` on shutdown.

## 3. Verification
- Covered in [test_voice_stages_4_to_7.py](file:///a:/Projects/Aura/services/backend/tests/test_voice_stages_4_to_7.py): default OFF, missing model (`503`), low-RAM block (`Insufficient free RAM`), safe idempotent disable.
- Real false-positive / false-negative acoustic testing: **`NOT TESTED`** (model not downloaded yet).
