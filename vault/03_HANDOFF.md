# StockProof current handoff

## Active scope

PRD 2.7 adds a pure-engine **GSTR-2B purchase coverage check** (`SP-46` / `SP-T38`) on top of the quantity-only Salvage and damage schedule, security-hardened local three-stage StockProof prototype (M1 to M5, DPDP consent ledger, two-pass OCR agreement with content-addressed caching, and GST e-invoice QR verification). Use [STOCKPROOF_STARTUP.md](STOCKPROOF_STARTUP.md) when picking up work.

## Observed on 14 December 2026

- **SP-T38 verified (GSTR-2B purchase coverage check, CSV and XLSX)**:
  - Added pure engine module `stockproof/gstr2b.py` (enforced by `test_engine_does_not_import_web_or_storage`) parsing UTF-8 CSV and GST-portal XLSX workbooks (`openpyxl` read-only mode with ZIP-bomb <= 24 MB uncompressed, <= 64 entries, path-traversal, <= 6 MB, <= 2,000 rows, duplicate-header and null-byte guards).
  - Cross-checks in-period GSTR-2B invoices against uploaded purchase invoices by normalized invoice number and optional e-invoice `seller_gstin` without creating or altering stock quantities, surfacing a `gstr2b_missing_invoice` checklist warning when GSTR-2B lists unuploaded in-period invoices.
  - Wired `inputs.gstr2b` into immutable vault sealing, blob GC/integrity checks, `diff_versions`, `.zip` bundle export/tamper verification/restore, `redact_export` (masking supplier GSTIN and PII), CLI `reconcile --gstr2b`, Claim Pack (`#gstr2b-panel`, `#gstr2b-coverage`), Surveyor Review (`#surveyor-gstr2b`), and `printablePacket`.
  - Added synthetic fixture `stockproof/fixtures/gstr2b-sample.csv` and `tests/test_stockproof_gstr2b.py`.
- **Full verification gate**: 153 pytest tests passed in 482.39s (142 StockProof + 11 Countercheck), Ruff passed (0 errors), `scripts/check_stockproof.py` passed, `node --check` passed on all 4 JS files, and `scripts/verify_stockproof_browser.py` passed desktop, vault, ledger/broker, surveyor and mobile flows in 50s.

## Not done

- Refresh `submission/stockproof-pitch.html`, `submission/stockproof-case-study.md`, `output/pdf/stockproof-one-page-pitch.pdf` and `output/stockproof-demo.mp4` (`--artifacts`) to reflect v2.7 capabilities (25 eval cases, two-pass OCR + e-invoice QR, salvage schedule, GSTR-2B coverage check). `submission/stockproof-pitch.html` still holds `[Add the registered team members]`; replace with registered team names before 15 December 2026 and complete personal registration steps in [event-brief.md](../submission/event-brief.md).
- SP-T39 heavy extraction tiers (layout VLM, Indic OCR, Qwen3-VL, local LLM mapper) remain blocked on GPU/hosting decision, multi-GB model download approval, and licence review.

## Next callable step

Sync `submission/stockproof-pitch.html` and `submission/stockproof-case-study.md` to v2.7 (adding registered team names if provided) and run `.\.venv\Scripts\python.exe scripts\verify_stockproof_browser.py --artifacts` to regenerate and visually inspect the 1-page pitch PDF and captioned demo MP4.
