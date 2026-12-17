# StockProof current handoff

## Active scope

PRD 2.8 (`SP-47` / `SP-T41`) adds direct mobile Camera2 document scanning, a multi-provider Vision + Text LLM pipeline with a 5-tier fallback cascade, SQLite `scan_extractions` persistence, a live multi-stage progress bar and toast notification stack synced with the native Android toolbar, 50-file / 80 MB per-case capacity, and hardened worst-case verification on top of GSTR-2B coverage checks (`SP-46`), Salvage splits (`SP-45`), two-pass OCR + e-invoice QR (`SP-43`), and full-stack security hardening (`SP-44`). Use [STOCKPROOF_STARTUP.md](STOCKPROOF_STARTUP.md) when picking up work.

## Observed on 17 December 2026

- **SP-T41 verified (Camera2 scanner, Vision/Text LLM 5-tier cascade, live progress bar, 50-file scale & worst-case hardening)**:
  - Pure engine module `stockproof/llm_vision.py` supports 16 providers (NVIDIA NIM, Local OpenAI-compatible, Groq, Gemini, OpenRouter, Together, Fireworks, Mistral, OpenAI, HuggingFace Router, Anthropic Claude, xAI Grok, SambaNova, Cerebras, DeepSeek and GitHub Models) in a round-robin cross-provider mutual fallback ring (`build_mutual_fallback_plan`, configurable via `STOCKPROOF_LLM_PRIORITY`, with live `.env` hot-reload, `/models` probing, fatal-auth fast-failover, API-key scrubbing, 15-char GSTIN camera-moire normalization, and deterministic local two-pass RapidOCR + ZBar QR fallback).
  - Persists structured scan records in SQLite `scan_extractions` (`POST/GET /api/scans`, protected in `_prune_blobs` and `integrity_check`). Raised case capacity to 50 files / 80 MB (`MAX_FILES = 50`, `MAX_BUNDLE_FILES = 50`, `MAX_BUNDLE_ENTRIES = 80`, `96 MB` uncompressed ZIP cap, `25` files per Stock Ledger batch).
  - Built native Android `CameraScanActivity.java` (OIS/EIS stabilization, AF-lock, sharpness check, contrast enhance, rotate) and synced live progress (`#op-progress`, `#toast-stack`, `Retry save`/`Retry reconcile`) to the native toolbar via `StockProofBridge.reportProgress` in `android/build/stockproof-debug.apk` (48.5 KB).
  - Hardened parser bugs uncovered by worst-case testing in `stockproof/documents.py`: horizontal side-by-side metadata splitting (`_split_metadata_segments`), multi-page `(CONTINUED)` / GST tax summary footers, non-numeric `Condition` cells, and TallyPrime `Billed Qty` CSV aliases.
  - Audited 7 physical phone-camera scans on OnePlus 9 (`LE2111`, API 34) against [generate_scan_pack.py](../scripts/generate_scan_pack.py) ground truth (23/23 line items, 7/7 doc IDs, 7/7 dates, 7/7 kinds, 6/6 totals exact) and passed all 5 live mobile worst-case scenarios (empty/corrupt scans, 0-item blank photo warnings, adversarial invoice `#10` holding `JH-BDL` + blank carton factor, simulated SQLite outage + `Retry save` recovery, native path-traversal/20 MB/unsafe-URL guards, rotation, zero logcat crashes).
- **Full verification gate**: 174 pytest tests passed (163 StockProof including 7 LLM/engine checks and 15 worst-case tests + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, and `scripts/check_stockproof.py` passed.

## Not done

- Refresh `submission/stockproof-pitch.html`, `submission/stockproof-case-study.md`, `output/pdf/stockproof-one-page-pitch.pdf` and `output/stockproof-demo.mp4` (`--artifacts`) to reflect v2.8 capabilities, and replace `[Add the registered team members]` in `submission/stockproof-pitch.html`.
- SP-T39 local multi-GB VLM weights and SP-T40 hosted multi-tenant pilot remain proposed pending hosting/partner decisions.

## Next callable step

Sync `submission/stockproof-pitch.html` and `submission/stockproof-case-study.md` to v2.8 and run `.\.venv\Scripts\python.exe scripts\verify_stockproof_browser.py --artifacts` to verify all 5 Playwright flows and regenerate the 1-page pitch PDF and captioned demo MP4.
