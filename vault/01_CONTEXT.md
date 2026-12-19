# StockProof engineering context

## Snapshot

- Workspace `E:\Python\Paytm Devsemble Hackathon`, with no top-level Git metadata observed at startup.
- Primary entry `python -m stockproof`. Local HTTP binds `127.0.0.1:8780` by default. The original Countercheck has its own `app.py` entry point.
- `stockproof/documents.py` validates inputs and extracts source lines from CSV, text PDF, scanned PDFs and PNG/JPEG images. RapidOCR 3.10.1 runs the bundled model with ONNX Runtime on the device.
- `stockproof/catalog.py` matches source SKU, aliases and character similarity. `stockproof/reconcile.py` checks date, sign, multiplicity, evidence and reviews before computing a supported balance.
- `stockproof/web/` supplies editable catalog, file type controls, case dates, provisional state, per-product evidence, source inspection, reversible review, exclusions, and JSON and printable HTML export.

## Observed sample results

The bundled sample is synthetic. Its tea balance is 60 packs. The source chain is opening CSV `0`, invoice PDF `10 cartons x 12`, two POS CSV lines `-20` and `-16`, and slip `RET-982` recognized by OCR `-2 cartons x 12`. The second product has 43 packs. Broom starts at eight pieces and the sale shorthand must be reviewed before two pieces are deducted. A sale dated 17 November falls after the 16 November cutoff.

## Verification on 8 December 2026

- Project pytest reported 30 passed, comprising 19 StockProof cases and 11 Countercheck regression tests. Ruff passed for `stockproof`, `tests` and `scripts`. `node --check stockproof/web/app.js` also passed. Pytest now discovers `tests/` explicitly, keeping the independent reference repositories outside the project gate.
- Desktop Playwright exercised the generated files, source disclosures, the review and export flow, stale-input export blocking and actual re-upload through the normal form. Mobile Playwright verified the 390 px layout and review interaction.
- A named TXT test caught the missing `Doc ID` shorthand. The parser was corrected and the complete project suite passed afterward. The scanned PDF test used a raster-only rendering of the return slip.
- The local preview answered requests on port 8780. The exported one-page pitch and live browser recording live in `output/`. Their source and rebuild commands are linked in the README.

## PRD 0.3 increment

- 35 project tests passed. The added cases cover replacing an AI suggestion while preserving its original SKU and score, protecting exact matches, holding an incompatible unit, retrying OCR at a smaller size and retaining other evidence if the retry fails. The demo return slip also reconciled at the smaller retry size.
- Desktop Playwright exercised source inspection, matched the original PNG download byte for byte, applied and undid a review, and opened the exported HTML as a local file. It verified the 60-pack formula, checksum register, review note and excluded movement. It printed the packet to PDF, confirmed the register was present and verified source text stays inert.
- Mobile Playwright verified the 390 px layout and review interaction. Ruff and JavaScript syntax checks passed. The editable one-page pitch, case study and recorded walkthrough were updated for the evidence workflow.

## PRD 0.4 increment, 10 December 2026

- `stockproof/store.py` adds a SQLite case vault: content-addressed document storage, immutable sealed versions chained by SHA-256, a hash-chained audit log, export verification and case erasure. `stockproof/__main__.py` adds `/api/cases`, `/api/cases/{id}`, `/api/cases/{id}/versions/{n}`, `DELETE /api/cases/{id}` and `/api/verify`, plus `--database`. The browser gains a case title, Save sealed version, a Saved cases panel with version history, and an evidence file check.
- 43 project tests passed: the earlier 35 plus 8 vault cases. Ruff passed. `node --check` passed for `app.js` and `packet.js`.
- `scripts/verify_stockproof_browser.py` passed its desktop, vault and mobile flows. The vault flow uses its own database at `.runtime/stockproof/verify-vault.sqlite3` and leaves the default vault untouched.
- The pitch PDF, case study and demo video were not rebuilt and do not show the vault.
- The [architecture](04_ARCHITECTURE.md) sets the three-stage product direction and milestones M1 to M7. Only M1 was built in 0.4.

## PRD 0.5 increment, 10 December 2026

- Finished and hardened Stock Ledger (M3) and Cover Check (M4) in `stockproof/store.py`, `stockproof/__main__.py`, `stockproof/documents.py` and `stockproof/web/dashboard.js`:
  - Fixed dashboard initialization (`dashboard.js` self-initializes on defer load), fixed New shop form routing, persistent notices, null/review rendering, `.table-scroll` mobile safety, query-string `?as_of=`/`?start=` parsing, empty-shop position status, and case-delete blob preservation for `ledger_entries`.
  - Replaced the stubbed `_estimate_unit_cost` with `_documented_unit_costs` reading invoice `unit_cost` via `ItemMatcher`, tracing every valuation line to `document_id`, `file`, `date` and `line`. Cover check refuses to treat missing opening counts as ending balance, distinguishes `adequate`, `partial`, `underinsured` and `unknown`, and shows a non-advice broker-review notice.
  - Added inline policy editing, individual ledger entry removal (`DELETE /api/shops/{id}/documents/{entry_id}`), and direct **Open in claim pack** handoff (`GET /api/shops/{id}/claim-inputs`) connecting Stage 1/2 to Stage 3.
  - Removed external Google Fonts imports and tightened CSP to strictly loopback/local (`default-src 'self'`).
- Built M2 extraction harness and interfaces:
  - Added `Extractor` base interface (`CsvExtractor`, `TextExtractor`, `PdfExtractor`, `ImageOcrExtractor`) and `detect_document_kind` in `stockproof/documents.py`, wired via `POST /api/detect-kind` into both Claim Pack and Stock Ledger uploads.
  - Added a 13-case synthetic labelled evaluation set under `tests/eval_set/` (CSV including Hindi/Devanagari UTF-8 aliases, TXT, text PDF, scanned PDF, PNG and JPEG, including 5 adverse abstention cases) and `scripts/eval_stockproof.py`.
  - Observed synthetic eval results: 100.0% row precision, 100.0% row recall, 0 adverse false counts, 100.0% kind detection accuracy; warm medians: CSV 1.6 ms, TXT 1.6 ms, PDF text 5.5 ms, image OCR 1283.6 ms, scanned PDF 1939.8 ms.
  - Enforced architecture rule 8.1 via AST import test `test_engine_does_not_import_web_or_storage`.
- 56 project tests passed (45 StockProof + 11 Countercheck), Ruff passed, `scripts/check_stockproof.py` passed, `node --check` passed on `app.js`, `packet.js` and `dashboard.js`, and `scripts/verify_stockproof_browser.py` passed desktop, vault, ledger and mobile flows.

## PRD 0.6 increment, 10 December 2026

- Built local Surveyor Review and Seal Registry (M5) in `stockproof/store.py`, `stockproof/__main__.py`, `stockproof/web/app.js`, `stockproof/web/surveyor.html` and `stockproof/web/surveyor.js`:
  - Added `shares` and `review_comments` tables in the SQLite vault with expiring, revocable read-only surveyor review links (`/share/{token}`) pinned to a sealed version.
  - Added status-only seal registry lookup (`GET /verify/{seal}` returning `registered`, `version`, `sealed_at`, `status` with zero document content), version-scoped original file downloads (`GET /api/shares/{token}/files/{hash}`), and per-line `accepted` / `queried` comments (`POST /api/shares/{token}/comments`) with content-free audit logging.
- Updated submission artifacts (`submission/stockproof-pitch.html`, `submission/stockproof-case-study.md`) and added CDP screencast fallback to `record_demo` in `scripts/verify_stockproof_browser.py`. Regenerated `output/pdf/stockproof-one-page-pitch.pdf` (1 page A4) and `output/stockproof-demo.mp4` (52.5 s, 169 frames covering Claim Pack, OCR/source inspection, Review, Sealed Vault, Surveyor Review link, Stock Ledger and Cover Check) and visually inspected the rendered PDF page and extracted frames.
- 59 project tests passed (48 StockProof + 11 Countercheck), Ruff passed, `scripts/check_stockproof.py` passed, `node --check` passed on `app.js`, `packet.js`, `dashboard.js` and `surveyor.js`, and `scripts/verify_stockproof_browser.py` passed desktop, vault, ledger, surveyor and mobile flows.

## PRD 0.7 increment, 10 December 2026

- Added per-shop remembered alias memory (`shop_aliases` table in `stockproof/store.py`, `GET/POST/DELETE /api/shops/{id}/aliases`, inline Shop Detail + Position review UI in `dashboard.js`) so bookkeepers fix unfamiliar shorthand once and reuse it across weekly ledger positions, cover checks and claim-pack handoffs while rejecting conflicting mappings.
- Added historical sealed version JSON download buttons in `#history` (`app.js`) and **Export review record** JSON download on `/share/{token}` (`surveyor.js`).
- Hardened multi-page PDF parsing in `stockproof/documents.py` (skipping `Page N of M` / `Continued` lines), added a 2-page mixed selectable+scanned PDF (`tests/eval_set/multipage-mixed-invoice.pdf`, expanding `scripts/eval_stockproof.py` to 14 cases at 100.0% precision, 100.0% recall, 0 adverse false counts, 100.0% kind accuracy), and added `tests/test_stockproof_stress.py` covering adversarial files (path traversal, oversize, encrypted PDF, 9-page PDF, corrupt PDF/PNG, XSS strings) and 8-thread concurrent SQLite vault writes with verified audit chain integrity.
- 63 project tests passed (52 StockProof + 11 Countercheck), Ruff passed, `scripts/check_stockproof.py` passed, `node --check` passed on all 4 JS files, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 0.8 increment, 10 December 2026

- Added cryptographic vault integrity auditing (`Vault.integrity_check`, `GET /api/vault/health`, live `#vault-health` badge in Saved Cases) plus offline CLI subcommands `python -m stockproof verify <export.json>` and `python -m stockproof audit` verifying audit chains, every version's seal chain and every stored blob's SHA-256 bytes.
- Upgraded `stockproof/documents.py` and `parse_unit_cost` for Indian GST-style wholesale invoices: leading serial numbers (`S.No.`, `1 | ...`, `1.`), explicit pack-factor phrases (`12/ctn`, `pack of 12`, `(6 packs)`), and currency-prefixed rates (`Rs. 125`, `INR 170.00`). Expanded `tests/eval_set/manifest.json` to 16 cases (100.0% precision, 100.0% recall, 0 adverse false counts, 100.0% kind accuracy).
- Made `stockproof/web/packet.js` standalone and added a **Print-ready packet** button on `/share/{token}` (`surveyor.html` / `surveyor.js`) that embeds the **Surveyor review notes** table directly inside the printable HTML packet.
- 66 project tests passed (55 StockProof + 11 Countercheck), Ruff passed, `scripts/check_stockproof.py` passed, `node --check` passed on all 4 JS files, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 0.9 increment, 10 December 2026

- Added local DPDP consent ledger (`consents` table in `stockproof/store.py`, `GET/POST/DELETE /api/cases/{id}/consents`, consent UI in `app.js`): issuing a surveyor share link records `claim_evidence_share` (`dpdp-v1`) consent, and withdrawing sharing consent atomically revokes all active surveyor links for that case in one transaction.
- Added pure PII excerpt redactor `stockproof/redact.py` (covered by the AST engine-import boundary test) masking email, PAN, 12-digit ID and Indian mobile tokens in surveyor displays and printable packets when `redact_pii` is enabled on a share, while keeping sealed export bytes untouched for `GET /verify/{seal}`.
- Added Broker portfolio readiness summary (`Vault.broker_summary`, `GET /api/broker/summary`, **Broker overview** tab in `dashboard.js`) aggregating registered shops, claim-ready count, underinsured count, documented stock value and total sum insured.
- 68 project tests passed (57 StockProof + 11 Countercheck), Ruff passed, `scripts/check_stockproof.py` passed, `node --check` passed on all 4 JS files, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.0 increment, 10 December 2026

- Added sealed version diff (`Vault.diff_versions`, `GET /api/cases/{id}/diff?from=A&to=B`, **Compare vN to vM** table in `#history`) showing status, coverage, file, manual SKU override and per-SKU balance deltas between any two immutable sealed versions.
- Added self-contained offline evidence bundle ZIP export (`GET /api/cases/{id}/bundle` and `GET /api/shares/{token}/bundle`, zero new runtime dependencies via `zipfile`) packaging `evidence.json`, byte-identical `originals/*`, `SHA256SUMS.txt`, `README-VERIFY.txt`, and (for shares) `surveyor-review.json`.
- Extended offline CLI `python -m stockproof verify <bundle.zip>` and browser verifier (`POST /api/verify-bundle`, `#verify-file` accepting `.json` and `.zip`) to verify both the `evidence.json` SHA-256 seal and every original source file inside `originals/` against its sealed input hash. Updated `submission/stockproof-pitch.html`, `submission/stockproof-case-study.md` and `output/pdf/stockproof-one-page-pitch.pdf` (1 page A4, visually verified) to match v1.0 metrics (16 labelled synthetic cases).
- 69 project tests passed (58 StockProof + 11 Countercheck), Ruff passed, `scripts/check_stockproof.py` passed, `node --check` passed on all 4 JS files, `scripts/eval_stockproof.py` passed 16/16 cases, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.1 increment, 10 December 2026

- Added OCR `image_size` capture alongside `bounds` in `stockproof/documents.py` and rendered pixel-aligned `.ocr-highlight-box` overlays inside both the merchant `#source-dialog` (`app.js`) and a new read-only `#surveyor-source-dialog` (`surveyor.html` / `surveyor.js`, fetching version-scoped originals and respecting `redact_pii`). Visually inspected `.runtime/stockproof/source-dialog.png` confirming exact box alignment on `RET-982` (`[61, 381, 904, 418]` on `1260x610` px).
- Surfaced surveyor line-level review comments back into the merchant case workspace via `Vault.list_case_comments` (`GET /api/cases/{id}` `comments`), rendering a **Surveyor review notes** table in `#history`, inline `Surveyor queried` / `Surveyor accepted` indicators on evidence lines, and surveyor notes inside merchant print-ready packets while keeping audit logs strictly content-free.
- Added standalone inert-CSP `printableCoverCheck(shop, coverCheck)` in `stockproof/web/packet.js` wired to **Print-ready cover report** in `stockproof/web/dashboard.js` with documented invoice cost traces and the broker-review non-advice notice.
- 69 project tests passed (58 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.2 increment, 10 December 2026

- Added Indian billing/POS/Tally CSV header alias normalization (`CSV_HEADER_ALIASES` / `normalize_csv_headers`) in `stockproof/documents.py` for both `parse_csv` and `detect_document_kind`, rejecting duplicate/conflicting mapped columns. Added 2 labelled synthetic fixtures (`tests/eval_set/csv-billing-pos-sales.csv`, `tests/eval_set/csv-tally-purchase.csv`), expanding `scripts/eval_stockproof.py` to 18 cases (100.0% precision, 100.0% recall, 0 adverse false counts, 100.0% kind accuracy).
- Added formula-injection-safe CSV stock schedule export (`stockScheduleCsv` in `stockproof/web/packet.js`) wired to **Export CSV** in both Claim Pack (`index.html`, `app.js`, disabled on stale inputs) and Surveyor Review (`surveyor.js`).
- Added an interactive hash-chained Audit Trail disclosure (`#case-audit-trail`) with **Download audit JSON** inside Saved Cases (`app.js`).
- 70 project tests passed (59 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.3 increment, 10 December 2026

- Added verified offline ZIP evidence bundle restoration (`Vault.unpack_bundle` in `stockproof/store.py`, `POST /api/import-bundle` in `stockproof/__main__.py`, and **Open verified bundle in workspace** in `index.html` / `app.js`). Hardened `verify_bundle` against ZIP path traversal (`..` / absolute paths) and rejected any tampered or incomplete bundle before unpacking.
- Updated `submission/stockproof-pitch.html`, `submission/stockproof-case-study.md`, and re-exported `output/pdf/stockproof-one-page-pitch.pdf` (1 page A4, visually verified via `.runtime/stockproof/pitch-v13-check.png`) to match exact v1.3 metrics (18 labelled synthetic cases, OCR highlight overlays, billing/POS CSV adapter, re-importable ZIP bundles).
- 70 project tests passed (59 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows (including deleting a saved case, verifying its exported ZIP, and restoring it cleanly into the workspace).

## PRD 1.4 increment, 10 December 2026

- Added pure-engine `build_readiness_checklist` in `stockproof/reconcile.py` returning deterministic ordered `checklist` items (`unreadable_source`, `duplicate_conflict`, `missing_opening`, `low_ocr`, `unmatched_sku`, `missing_pack_factor`, `negative_balance`, `coverage_unconfirmed`, or `ready`), rendered in `#readiness-checklist` (`app.js`) and embedded in `printablePacket` (`packet.js`).
- Upgraded `_run_demo_walkthrough` in `scripts/verify_stockproof_browser.py` and ran `--artifacts` to regenerate `output/pdf/stockproof-one-page-pitch.pdf` (1 A4 page) and `output/stockproof-demo.mp4` (52.7 s, 179 frames showing OCR bounding-box highlight, readiness checklist, vault audit trail, DPDP surveyor review and broker portfolio overview), visually inspecting 4 extracted frames.
- 71 project tests passed (60 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py --artifacts` passed all 5 browser flows.

## PRD 1.5 increment, 10 December 2026

- Added Devanagari numeral normalization (`normalize_indic_digits` in `stockproof/documents.py`, applied in `parse_date`, `parse_columns`, `_clean_factor_token`, `whole`, and `parse_unit_cost` while preserving raw Devanagari text in `SourceLine.text`) plus Indian FMCG unit abbreviations (`pkt`/`pkts`, `btl`/`btls`, `nos`/`no`, `ctns`, `bx`) in `catalog.py` and `documents.py`. Expanded `tests/eval_set/manifest.json` to 20 labelled synthetic cases (`csv-devanagari-numerals.csv`, `txt-fmcg-abbrev-invoice.txt`) at 100.0% precision, 100.0% recall, 0 adverse false counts and 100.0% kind accuracy.
- Added interactive Stock Ledger Position per-SKU evidence drill-down (`#d-pos-evidence` in `dashboard.js`) plus formula-safe CSV exports for Stock Ledger Position (**Export position CSV**) and Broker Portfolio Overview (`brokerPortfolioCsv` / **Export broker CSV** in `packet.js` and `dashboard.js`).
- 72 project tests passed (61 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.6 increment, 11 December 2026

- Extended `stockproof/redact.py` (covered by the AST engine-import boundary test) to mask Indian GSTIN (`[REDACTED-GSTIN]`), bank IFSC (`[REDACTED-IFSC]`) and UPI VPA (`[REDACTED-UPI]`) handles alongside email, PAN, 12-digit ID and Indian mobile tokens while preserving stock quantities, SKU codes, document IDs and dates.
- Added offline batch CLI subcommand `python -m stockproof reconcile` in `stockproof/__main__.py` supporting explicit `kind:path` or auto-detected file paths (Windows drive-letter safe), `--attested`, `--save-title`, `--out-bundle` ZIP export and deterministic 0/2/1 exit codes, enabling scriptable 30-case retrospective pilot batch runs.
- 73 project tests passed (62 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.7 increment, 11 December 2026

- Added editable shop catalog support in `Vault.update_shop` (`stockproof/store.py`), `POST /api/shops/{id}` (`stockproof/__main__.py`), and collapsible `#d-shop-catalog` editor (`dashboard.js`), enforcing referential integrity against `shop_aliases` so a SKU with active remembered aliases cannot be silently dropped.
- Added Saved Cases search filtering (`#case-search` in `index.html` / `app.js`) by title, status, dates or seal prefix, plus a one-click **Copy link** button on active surveyor review links.
- 74 project tests passed (63 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.8 increment, 11 December 2026

- Fixed Devanagari size-token normalization inside `stockproof/catalog.py` (`normalized()` now applies `normalize_indic_digits`) so Devanagari size tokens such as `२५०` match `250` while keeping the `२५०` vs `५००` size guard intact.
- Added atomic, integrity-verified SQLite vault backups (`Vault.backup_to_file` / `Vault.backup_bytes` using `sqlite3.Connection.backup()` + post-backup `integrity_check()`), wired via `GET /api/vault/backup` (origin-gated with `X-StockProof-SHA256`), `python -m stockproof backup <dest.sqlite3>`, and **Backup vault (.sqlite3)** in Saved Cases.
- Added drag-and-drop file upload zone (`#file-dropzone`) and visible content-based kind-detection traces (`Type detected from content: ...`) in `index.html`, `styles.css` and `app.js`.
- 75 project tests passed (64 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 1.9 increment, 11 December 2026

- Extended `parse_date` in `stockproof/documents.py` to accept unambiguous Indian Tally/GST date formats (`DD.MM.YYYY`, `DD-Mon-YYYY`, `DD Mon YYYY`, `DD Month YYYY` with Devanagari numeral normalization) and extended `detect_document_kind` / `POST /api/detect-kind` to return `document_date` (latest valid date found in CSV/TXT/PDF content, or `null`).
- Upgraded Stock Ledger upload (`dashboard.js`) to support multi-file auto-dated batch uploads (up to 8 files per batch) with automatic kind and document-date detection.
- 76 project tests passed (65 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 2.0 increment, 11 December 2026

- Upgraded `parse_columns` in `stockproof/documents.py` to parse Indian GST tax invoice tables with optional 4-to-8-digit HSN/SAC columns (`HSN_CELL`), route currency-prefixed retail-unit `Rate` columns (`COST_CELL`) directly to `unit_cost` without requiring a blank pack-factor cell, and ignore trailing GST % and amount columns. Added `tests/eval_set/txt-gst-hsn-invoice.txt`, expanding `scripts/eval_stockproof.py` to 21 labelled synthetic cases (100.0% precision, 100.0% recall, 0 adverse false counts, 100.0% kind accuracy; warm medians: CSV 1.9 ms, TXT 1.6 ms, PDF text 5.2 ms, image OCR 1208.8 ms, scanned PDF 1722.7 ms).
- Wired Claim Pack (`stockproof/web/index.html`, `stockproof/web/app.js`) to display content-detected dates alongside kind-detection traces, automatically fill blank `Opening date` and `Cutoff date` from uploaded documents without overwriting user edits, and provide one-click **Import catalog CSV** and **Download catalog CSV** actions.
- Cleaned up historical documentation drift in `vault/00_PRD.md` (section 4.2 API routes and section 11 v1.1-v2.0 change log) and `vault/04_ARCHITECTURE.md` (sections 7 and 8).
- 77 project tests passed (66 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 2.1 increment, 12 December 2026

- Hardened `Vault.add_document` (`stockproof/store.py`) and `uploadDocuments` (`stockproof/web/dashboard.js`) with an idempotent Stock Ledger duplicate guard: re-uploading identical file bytes under the same kind returns `duplicate: true` without creating clutter entries (summarized cleanly in batch upload notices), while uploading identical bytes under a conflicting kind returns 400.
- Expanded whole packaged-goods catalog base units in `stockproof/catalog.py` and `stockproof/documents.py` to include `pouch`, `jar`, `tin`, `tube` and `sachet` (with plural/abbreviation aliases), and fixed a pre-existing regex bug in `UNIT_PATTERN` (`boxes?` -> `box(?:es)?`) so singular `box` parses cleanly on text/PDF/OCR invoices.
- Rendered the **Surveyor readiness checklist** (`#surveyor-checklist`) directly on the read-only `/share/{token}` Surveyor Review page (`stockproof/web/surveyor.js`).
- Synced `submission/stockproof-pitch.html` and `submission/stockproof-case-study.md` to 21 labelled synthetic cases, regenerated `output/pdf/stockproof-one-page-pitch.pdf`, and visually verified page 1 via `.runtime/stockproof/pitch-v21-check.png` (1 crisp A4 page, zero overflow).
- 78 project tests passed (67 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 2.2 increment, 12 December 2026

- Added formula-injection-safe row-by-row **Evidence lines CSV** (`evidenceLinesCsv` in `stockproof/web/packet.js`, wired into Claim Pack `index.html`/`app.js` with stale-state disabling and Surveyor Review `surveyor.js` respecting `redact_pii`) and **Export cover CSV** (`coverCheckCsv` in `packet.js` / `dashboard.js`) carrying documented invoice cost traces.
- Extended offline batch CLI `python -m stockproof reconcile` (`stockproof/__main__.py`) with `--overrides PATH` (replaying saved manual SKU review decisions into reconciliation and vault sealing) and `--out-csv PATH` (writing RFC-4180 formula-safe stock schedule CSV via `write_bytes` for Windows CRLF safety).
- 78 project tests passed (67 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 2.3 increment, 12 December 2026

- Hardened `Vault._documented_unit_costs` (`stockproof/store.py`) to detect and exclude conflicting duplicate invoice copies (distinct `file_hash` values sharing `(issuer, document_id)`), preventing held duplicates from leaking a `unit_cost` into Cover Check valuation.
- Shared `format_stock_schedule_csv` in `stockproof/store.py` (eliminating duplication with `__main__.py`) and bundled `stock-schedule.csv` (plus its SHA-256 entry in `SHA256SUMS.txt`) inside every case and surveyor `.zip` evidence bundle.
- Exposed `checklist` in `Vault.shop_position` and rendered `#d-pos-checklist` inside Stock Ledger Position (`stockproof/web/dashboard.js`) so Claim Pack, Surveyor Review and Stock Ledger Position share one consistent readiness checklist.
- 79 project tests passed (68 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 2.4 increment, 12 December 2026

- Observed hardware: torch 2.12.1 CPU build, no CUDA, 16 threads. `paddleocr` is installed globally but fails on import in the sandbox (`C:\Users\ankit\.paddlex` not writable). Heavy model tiers are therefore not built.
- Added engine module `stockproof/readers.py`: a geometry-preserving enhanced second OCR pass with box-matched digit agreement (disagreement holds the line), and GST e-invoice QR decoding (ZBar via installed `pyzbar` first, then OpenCV variants) with `DocNo`/`DocDt`/`ItemCnt` cross-checks and optional RS256 verification using a user-supplied key.
- Measured finding: the OpenCV QR encoder emits some QR versions that neither OpenCV nor ZBar can decode (about 860 to 900 byte payloads). `scripts/create_extraction_samples.py` round-trips each synthetic QR before saving. Real IRP QR density on actual invoices is untested.
- Measured finding: RapidOCR emitted a fullwidth colon in `Date：12/11/2026`, which dropped the date header. `parse_text` now NFKC-normalises before matching while keeping raw excerpts.
- 80 project tests passed, `scripts/eval_stockproof.py` passed 25/25 (100% precision and recall, 0 adverse false counts), and browser checks passed, including reader traces in both source dialogs.

## PRD 2.5 increment, 13 December 2026

- Completed a full-stack security audit and fixed all confirmed High, Medium and Low findings (H1-H3, M1-M5, L1-L9):
  - **Privacy & masked shares (H1, H2, M5)**: added server-side `redact_export` in `stockproof/store.py` (masking evidence, review, excluded rows, issuers, document IDs, review notes, overrides and e-invoice fields on `redact_pii` shares) and withheld raw `/files/{hash}` and `/bundle` downloads on masked links; expanded `stockproof/redact.py` to cover case-insensitive PAN/GSTIN/IFSC, split phones, bank account numbers and Devanagari digits.
  - **Engine & DoS hardening (H3, L1, L2)**: fixed quadratic ReDoS in `TABLE_HEADER` and `parse_text`, added a 500-char line cap in `enumerate_text`, rejected bidi/invisible control characters in `check_upload`, rejected weak (<2048-bit)/non-RSA keys, non-finite JSON, `RecursionError` and multi-QR conflicts in `stockproof/readers.py`, and added bounded content-addressed OCR/QR line caching (`STOCKPROOF_OCR_CACHE`, disabled during `eval_stockproof.py` CLI runs) so repeat review/save actions complete in <1s.
  - **HTTP, vault, bundle & CLI hardening (M1-M4, L3-L9)**: added 64-connection cap, `WORKERS` semaphore coverage on heavy GET/OCR/bundle routes, `Referrer-Policy`/`X-Frame-Options`/COOP/CORP headers, RFC 5987 UTF-8 `Content-Disposition`, strict ZIP validation (32-entry cap, duplicate-name rejection, sanitised `unverified` imported comments, unregistered-bundle warning), hardened CSV formula escaping (leading whitespace, fullwidth symbols, strict numeric type check), atomic temp-file writes for backups/CLI outputs, and bounded pre-read size checks in CLI `verify` and `reconcile`.
- Added 25 reader edge-case tests (`tests/test_stockproof_readers.py`) and 43 security regression tests (`tests/test_stockproof_security.py`). All 148 project tests passed (137 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows.

## PRD 2.6 increment, 13 December 2026

- Added quantity-only **Salvage and damage schedule** (`validate_salvage` in `stockproof/reconcile.py`): merchants can split any SKU's supported non-negative closing balance into `damaged`, `salvageable` and `undamaged` whole units plus an optional single-line note. The server rejects any split that does not sum to `balance`, any split on a missing-opening or negative-balance SKU, booleans/negatives, or control/bidi characters.
- Sealed `inputs.salvage` inside immutable vault versions (`stockproof/store.py`, `stockproof/__main__.py`), added `salvage` deltas to `Vault.diff_versions`, restored `salvage` in `Vault.unpack_bundle` / `POST /api/import-bundle`, masked salvage notes in `redact_export`, appended `damaged`/`salvageable`/`undamaged` columns to both server and client stock schedule CSVs, and rendered the UI in Claim Pack (`#salvage-split`), Surveyor Review (`#surveyor-salvage`), and `printablePacket` (**Salvage and damage schedule (quantities only)**).
- All 149 project tests passed in 102.96s (138 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows in 26s.

## PRD 2.7 increment, 14 December 2026

- Added pure-engine **GSTR-2B purchase coverage check** (`stockproof/gstr2b.py`, added to `test_engine_does_not_import_web_or_storage`): parses UTF-8 CSV and GST-portal XLSX workbooks (`openpyxl` read-only mode with ZIP-bomb <= 24 MB uncompressed, <= 64 archive entries, path-traversal, <= 6 MB, <= 2,000 rows, duplicate-header and null-byte guards). Cross-checks in-period GSTR-2B invoices against uploaded purchase invoices by normalized invoice number and optional e-invoice `seller_gstin` without ever creating or altering stock quantities.
- Surfaced `gstr2b_missing_invoice` (severity `warning`) in `build_readiness_checklist` so non-stock B2B expenses in GSTR-2B do not falsely force `provisional` status, sealed `inputs.gstr2b` and its content-addressed blob in `Vault`, preserved GSTR-2B blobs across `_prune_blobs` / `integrity_check`, bundled `gstr2b/<name>` in `.zip` bundles and `SHA256SUMS.txt` with full tamper verification and `unpack_bundle` restore, masked `supplier_gstin`/supplier PII in `redact_export`, added CLI `python -m stockproof reconcile --gstr2b`, and wired `#gstr2b-panel` / `#gstr2b-coverage` in Claim Pack, `#surveyor-gstr2b` in Surveyor Review, and **GSTR-2B purchase coverage check** in `printablePacket`.
- Added synthetic fixture `stockproof/fixtures/gstr2b-sample.csv` and `tests/test_stockproof_gstr2b.py`. All 153 project tests passed in 482.39s (142 StockProof + 11 Countercheck), Ruff passed (0 errors), `node --check` passed on all 4 JS files, `scripts/check_stockproof.py` passed, and `scripts/verify_stockproof_browser.py` passed all 5 browser flows in 50s (including GSTR-2B upload and coverage table verification).

## PRD 2.8 increment, 17 December 2026

- Added pure-engine multi-provider Vision + Text LLM pipeline (`stockproof/llm_vision.py`, verified by `test_engine_does_not_import_web_or_storage`) with live `/models` probing (`POST /api/llm/probe`, `GET /api/llm/status`, CLI `llm-probe`), 5-tier fallback cascade (Primary Vision LLM -> Secondary Vision LLM -> Text LLM + two-pass OCR -> Secondary provider Vision/Text -> deterministic local two-pass RapidOCR + ZBar QR), API-key scrubbing (`_scrub_secret`), 15-char Indian GSTIN camera-moire normalization (`normalize_gstin`), and SQLite `scan_extractions` persistence (`POST/GET /api/scans`, protected in `_prune_blobs` and `integrity_check`).
- Added native Android Camera2 document scanner (`CameraScanActivity.java` in `android/`, 48.5 KB APK `stockproof-debug.apk`) with hardware OIS/EIS stabilization, continuous AF + tap-to-focus + AF-lock shutter, torch toggle, Laplacian sharpness warning, contrast enhancement, 90-degree rotation, and live toolbar progress sync (`StockProofBridge.reportProgress`), paired with web `#op-progress` live progress card, elapsed timer, step log, one-tap `Retry save`/`Retry reconcile` actions, and `#toast-stack` notifications.
- Raised case capacity from 8 files / 18 MB to 50 files / 80 MB (`MAX_FILES = 50`, `MAX_BUNDLE_FILES = 50`, `MAX_BUNDLE_ENTRIES = 80`, `96 MB` uncompressed ZIP cap, `25` files per Stock Ledger batch), generated 10 distinct vendor invoices (`scripts/generate_scan_pack.py`), verified 7 physical phone-camera scans on OnePlus 9 (`LE2111`) at 23/23 exact line-item accuracy via `nvidia/nemotron-3.5-super-vl-120b-a12b`, and fixed horizontal multi-field OCR metadata splitting (`_split_metadata_segments`), multi-page continuation/GST-summary footers, and TallyPrime `Billed Qty` CSV aliases in `stockproof/documents.py` uncovered by `tests/test_stockproof_worst_case.py` (15 worst-case tests) and 5 live OnePlus 9 worst-case scenarios.

## PRD 2.9 increment, 17 December 2026

- Upgraded the StockProof Web Workspace (`stockproof/web/index.html`, `styles.css`, `app.js`, `dashboard.js`) and Native Android App (`android/src/com/stockproof/app/MainActivity.java`) into a multi-section production application shell aligned with the dark cobalt fintech design system:
  - Added sticky top section menu bar (`Overview`, `Claim pack`, `Saved vault`, `Stock ledger`, `Scans and AI`), contextual quick-command sub-bar (`Blank case`, `Sample data`, `Verify bundle`, `Audit vault`, `Test AI models`), responsive mobile bottom navigation bar (`#mobile-bottom-nav`), and native Android `Menu` sheet (`MainActivity.showAppMenuDialog`) with API 30+ `WindowInsets` system-bar padding and `scroll-padding-top`/`scroll-padding-bottom` clearance.
  - Added `Vault.get_scan_extraction` and `Vault.delete_scan_extraction` (`stockproof/store.py`) plus `GET /api/scans/{id}` and `DELETE /api/scans/{id}` (`stockproof/__main__.py`, pruning unreferenced blobs and logging `scan_deleted`), wired to the **Scans and AI extraction center** (`#ai-scans`) with stored scan search, full source/item/trace inspection and original download, one-click staging into Case Documents, deletion, and live `POST /api/llm/probe` model discovery table.
  - Added persisted **Workspace options and tools** modal (`#options-dialog`, `localStorage` `stockproof_prefs_v1`, synced across `New case` resets and `dashboard.js` ledger scans) controlling Vault auto-save, Vision/Text LLM toggle, auto-reconcile on upload, startup section view, compact table density, sub-toolbar visibility, Vault SHA-256 audit and SQLite backup download.
- Verified end to end: `test_scan_archive_detail_and_delete_endpoints_with_blob_gc` (7/7 LLM/scan tests + 15/15 worst-case tests), all 6 Playwright Chromium flows in `scripts/verify_stockproof_browser.py`, and all 12 physical on-device Android E2E suites in `scripts/verify_stockproof_android.py` on OnePlus 9 (`LE2111`, API 34) plus live NVIDIA NIM probe and restoration of user case `487ef2ab95b74bdf855a3c2710ff90bb` (`0px` overflow, zero logcat crashes).

## PRD 3.0 increment, 17 December 2026

- Added dedicated **Privacy, DPDP consent and PII redaction** section (`#privacy-dpdp`, `data-view="privacy"`, Mobile `DPDP` bottom tab, Native Android `Menu` `Section: Privacy and DPDP center` and `Emergency: Revoke all surveyor links`) and hardened DPDP Act 2023 / MeitY DPDP Rules 2025 backend across `stockproof/redact.py`, `stockproof/llm_vision.py`, `stockproof/store.py`, and `stockproof/__main__.py`:
  - Expanded `stockproof/redact.py` (`inspect_redaction` + `redact_pii`, pure engine module passing `test_engine_does_not_import_web_or_storage`) to cover 8 Indian identifier classes: 15-char GSTIN (standard + TDS/moire), PAN, 12-digit Aadhaar, 16-digit UIDAI VID / card numbers, IFSC, bank account numbers, UPI VPA, email, and Indian mobile (+91, split, Devanagari) plus STD landlines while keeping SKUs, invoice IDs, dates, and quantities intact.
  - Deepened `redact_export` and `open_share` (`stockproof/store.py`) to scrub all 15+ nested text/filename/title/catalog/checklist/review/excluded/GSTR-2B/comment fields on PII-masked surveyor shares while withholding raw binaries and `.zip` bundles (`HTTP 400`) and keeping `GET /verify/{seal}` strictly status-only.
  - Added server-enforced workspace `cloud_llm_extraction` purpose consent (`POST /api/privacy/llm-consent`, blocking external LLM calls in `POST /api/scans` when withdrawn) plus explicit zero-retention HTTP headers (`X-Data-Retention: none`, `X-No-Store: true`, `Cache-Control: no-store`) and `LLM_DATA_MINIMIZATION` telemetry in `stockproof/llm_vision.py`.
  - Added `GET /api/privacy/overview`, `POST /api/privacy/redact-preview`, `POST /api/privacy/withdraw-consent`, `POST /api/privacy/revoke-all-shares`, `POST /api/privacy/purge-scans`, and `POST /api/privacy/erase-all` (`confirm: "ERASE LOCAL VAULT"`, `PRAGMA secure_delete = ON` + `VACUUM` physical disk-byte erasure).
- Verified end to end: `tests/test_stockproof_dpdp.py` (4/4 passed including raw `.sqlite3` disk-byte erasure check), `tests/test_stockproof_surveyor.py` + `tests/test_stockproof_security.py` (50/50 passed), 6/6 Playwright Chromium flows (`scripts/verify_stockproof_browser.py`), and 12/12 on-device suites on OnePlus 9 (`LE2111`, API 34) with `0px` horizontal overflow and zero logcat crashes.

## PRD 3.1 increment, 18 December 2026

- Added pure-engine multilingual LLM copilot and inline workflow assistant (`stockproof/llm_assistant.py`, added to `test_engine_does_not_import_web_or_storage`) plus `GET /api/languages`, `POST /api/llm/chat`, and `POST /api/llm/assist` (`stockproof/__main__.py`):
  - Supports 13 Indian languages (`en-IN`, `hi-IN`, `bn-IN`, `te-IN`, `mr-IN`, `ta-IN`, `gu-IN`, `kn-IN`, `ml-IN`, `pa-IN`, `or-IN`, `as-IN`, and `ur-IN` with RTL `dir="rtl"`), deterministic localized offline grounded replies (`OFFLINE_TEMPLATES`), grounded UI action chips (`select_sku`, `open_review_tab`, `set_view`), and `assist_sku_suggestion` with numeric pack-size-conflict abstention (`500 g` vs `250 g`).
  - Applies DPDP `redact_pii` scrubbing to both the workspace context (`scrub_context_for_llm`) and merchant chat questions/history before external LLM calls, enforces server-side `cloud_llm_extraction` consent (`llm_consent_blocked`), sends `ZERO_RETENTION_HEADERS`, strips reasoning `<think>` blocks, sets `max_retries=0` / `timeout=14s`, and prioritizes `nvidia/nemotron-3.5-bolt-e4b` (`~392 ms` base latency, `1.9-3.0s` full vault summary latency on NVIDIA NIM) ahead of `minimaxai/minimax-m3.1-flash` and `z-ai/glm-5.3-flash`.
- Added client localization and hands-free voice controller (`stockproof/web/i18n.js`: `StockProofI18n` + `StockProofVoice`) and wired `#lang-select`, `#topbar-mic-btn`, `#topbar-chat-btn`, `#ai-voice-bar` (with `Ask by Mic`, `Read report (Speaker)`, `Stop audio`, `Open AI Chat`, and 5 localized zero-typing quick-fetch chips), `#ai-chat-dialog`, `#ai-explain-report-btn` / `#ai-report-brief`, `#ai-sku-brief` (`AI explain formula`), `AI suggest SKU` in Claim Pack and Stock Ledger review cards, `AI cover & stock brief` (`#d-cover-ai-brief`), and `#ai-summarize-scans-btn` / `#ai-scans-brief` across `index.html`, `styles.css`, `app.js`, and `dashboard.js`.
- Extended Native Android (`AndroidManifest.xml` with `RECORD_AUDIO` + speech/TTS `<queries>`, `StockProofBridge.java` `startVoiceInput`/`speakText`/`stopSpeaking`, and `MainActivity.java` `RecognizerIntent` + `android.speech.tts.TextToSpeech` + `AI Assistant (Voice and Chat)` + `Language (13 Indian languages)` menu items; `52.5 KB` signed `stockproof-debug.apk`).
- Verified end to end: `tests/test_stockproof_multilingual_chat.py` (4/4), `tests/test_stockproof_dpdp.py` (4/4), `tests/test_stockproof_eval.py` (10/10), `scripts/verify_stockproof_browser.py` (6/6 Playwright flows), `scripts/verify_stockproof_android.py` (12/12 on-device suites on OnePlus 9 `LE2111` API 34, visually inspected `15-mobile-hindi-ai-chat-copilot.png` and `11-native-app-menu.png`), and live NVIDIA NIM Hindi, Tamil, and Bengali chat probes on `http://127.0.0.1:8780`.

## PRD 3.2 increment, 18 December 2026

- Added pure-engine Hybrid Multilingual RAG and unified document/photo history (`stockproof/rag.py`, verified by `test_engine_does_not_import_web_or_storage`) plus content-addressed Vault aggregation (`Vault.all_history_records`, `Vault.document_history`, `Vault.get_history_blob` with `PRAGMA busy_timeout = 15000` and serialized lock reads in `stockproof/store.py`) and HTTP routes (`GET /api/history`, `GET /api/history/blob/{sha256}`, `GET /api/history/item/{sha256}`, `POST /api/rag/query`, and automatic RAG citations inside `POST /api/llm/chat` in `stockproof/__main__.py`):
  - Deduplicates historical documents and camera scan photos by SHA-256 across sealed `case_versions`, weekly `ledger_entries`, and `scan_extractions`, indexing document headers, line items, and OCR source spans while verifying active table provenance so orphan blobs are never exposed.
  - Combines Okapi BM25 lexical scoring (`k1=1.5, b=0.75`), character-trigram TF-IDF cosine similarity (handles misspelled/OCR-noisy SKUs and Indic tokens), 13-language cross-script Indian retail query expansion, exact invoice/SKU/date entity boosts, noise-floor abstention (`0` hallucinated citations on empty vault or unrelated queries), DPDP `redact_pii` scrubbing before external LLM calls, server-enforced `cloud_llm_extraction` consent, and deterministic 13-language offline synthesis.
- Added dedicated **History and RAG** workspace section (`#history-rag`, `data-view="history"`, localized across all 13 Indian languages in `i18n.js`) with 6-tile archive telemetry, hands-free Voice + Text Hybrid RAG Explorer (`#rag-query-form`, `#rag-mic-btn`, `#rag-answer-box`, `#rag-citations-grid`), Visual Photo Evidence Gallery (`#history-photo-gallery` streaming native `/api/history/blob/{sha256}` thumbnails under `img-src 'self' blob:` CSP with lightbox inspect and 1-tap `Add to case`), and Filterable Chronological Invoice & Document Timeline (`#history-timeline-list`).
- Redesigned Menu and Options inline with the dark-cobalt StockProof design system across Web/Mobile (`#options-dialog` cobalt gradient banner, 7-card `#menu-section-grid` quick switcher, toggle cards, single-row mobile top/subbar rails, clamped `.pill` and responsive grids for `0px` mobile overflow) and Native Android (`MainActivity.java` rounded dark-cobalt sheets for `StockProof menu` including `Section: History and RAG archive`, `Select language`, `Saved exports`, `Share/Delete`, and `StockProof server`; compiled and installed `56.5 KB` `android/build/stockproof-debug.apk`).
- Verified end to end: `tests/test_stockproof_history_rag.py` (4/4), full repository regression `187/187` pytest passed, `scripts/verify_stockproof_browser.py` (6/6 Playwright flows in `46s`), `scripts/verify_stockproof_android.py` (12/12 on-device suites on OnePlus 9 `LE2111` API 34 in `2m42s`, visually inspected `11-native-app-menu.png`, `09-mobile-options-dialog.png`, `16-mobile-history-photos-rag.png`, `07-native-exports-dialog.png`), and live NVIDIA NIM (`nvidia/nemotron-3.5-bolt-e4b`) English (`6.00s`), Hindi (`3.31s`), Tamil (`5.46s`), and Chat-RAG (`2.67s`) probes over the user's 22 archived documents (12 photos, 14 invoices, 191 RAG chunks) on `http://127.0.0.1:8780`.

## PRD 3.3 increment, 18 December 2026

- Replaced text `Mic` buttons with inline SVG microphone icons in 3 locations across `stockproof/web/index.html`: Claim Pack `#ai-voice-bar`, AI Chat `#ai-chat-dialog`, and History RAG `#rag-mic-btn`.
- Extended `stockproof/web/i18n.js` `UI_STRINGS` with `data-i18n` coverage across all remaining untranslated UI elements in all 12 non-English Indian language dictionaries for complete language switching.
- Promoted History to a dedicated 5th mobile bottom nav tab (`data-view="history"`) with calendar date-range pickers, auto-populated vendor dropdown, amount-range filter and clear-filters button. Updated CSS to 5-column grid.
- Added `#op-progress` hiding in non-claim views via CSS and JS in `setActiveView()`.
- Created `submission/judges-brief.md` with 7 verified Q&A sections for the finale presentation.
- Verified on OnePlus 9 via ADB and Chromium browser: 22 archived records visible in History tab, all filters functional, SVG mic icons correct, full i18n coverage confirmed.

## PRD 3.4 increment, 19 December 2026

- Fixed AI Chat Close button for Android WebView compatibility (`stockproof/web/index.html` replacing `<form method="dialog">` with JS click handler, `stockproof/web/app.js` adding `#chat-close-btn` event listener). Committed as `c24c908`.
- Added three-layer AI chat guardrails in `stockproof/llm_assistant.py` (committed as `d02c50f`):
  - Input filtering (`_check_chat_guardrails`): 15 compiled jailbreak regex patterns (`_JAILBREAK_PATTERNS`) covering prompt injection, role override (DAN/developer mode), system prompt extraction, Paytm/org secrets probing, and hacking/exploit requests. Sensitive keyword detection (`_SENSITIVE_KEYWORDS`) for Paytm, API keys, tokens, passwords, MNPI and confidential data with StockProof-context allowthrough. Off-topic blocking (`_OFFTOPIC_PATTERNS`) for creative writing, general knowledge, and crypto/trading.
  - Output sanitization (`_sanitize_llm_output`): strips NVAPI keys, `sk-` keys, `ghp_` tokens, JWTs, password/token assignments and Paytm internal references from LLM responses.
  - System prompt hardening: strict scope rule (only StockProof user data), jailbreak resistance clause, prohibition on discussing API keys/secrets/Paytm internals/system prompt/off-topic subjects.
  - History sanitization: blocked user turns in `clean_history` replaced with `[blocked input]`.
  - Blocked requests return `provider: "guardrail"`, `model: "StockProof-Safety-Filter"`, `blocked: True`.
- Verified via API: 8/8 attack vectors blocked (jailbreak, DAN mode, system prompt extraction, Paytm secrets, MNPI, hacking, creative writing, crypto trading), 3/3 legitimate queries passed (stock balance, filing claim, Hindi greeting). Mobile verification on OnePlus 9 (`LE2111`) via ADB confirmed AI Chat dialog opens, Close button works and queries answered correctly. All 187 existing pytest tests pass.

## Current boundaries

The prototype handles one location, calendar-day cutoff, whole quantities and the documented file columns. Arbitrary document layouts, mixed-script OCR, scanned handwriting, in-day loss timing, authentication and insurer integration need separate validation. The vault is single-user and unencrypted, its actor is a fixed local value, and its seal is an unkeyed hash that depends on the vault lookup. Report status describes the available evidence and does not speak to insurance coverage or claim amount.

The engineering source of truth is [PRD](00_PRD.md), [architecture](04_ARCHITECTURE.md), [contracts](05_CONTRACTS.md), [tasks](02_TASKS.md) and [handoff](03_HANDOFF.md). Final verification for this increment is recorded in the task ledger.
