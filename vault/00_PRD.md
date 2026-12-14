# StockProof product requirements document

| Field | Value |
| --- | --- |
| Version | 2.7 |
| Last updated | 14 December 2026, IST |
| Product | StockProof |
| Scope | Paytm Build for India AI Hackathon, Insurance theme |
| Decision owner | Ankit and the registered StockProof team |
| Status | Local three-stage prototype (stock ledger M3, cover check M4, claim pack with case vault M1, expiring read-only surveyor review and seal registry M5) plus synthetic M2 extraction harness verified locally. Updated pitch PDF, case study and demo MP4 regenerated and visually checked. Pilot assumptions, real-document evaluation, compliance rulings and hosted M6-M7 remain open. Current build evidence is in [context](01_CONTEXT.md). The product plan and system design are in [architecture](04_ARCHITECTURE.md). |
| Implementation | Local web application and synthetic demonstration |

## 1. Product thesis

### 1.1 Problem and customer

A small retailer preparing a stock-loss claim after a flood or fire may need to show which goods were physically present at the event date. Supplier invoices describe inbound stock, but the invoice alone does not account for units subsequently sold or returned. Purchase documents, handwritten tallies, POS exports, and return slips can describe the same item at different levels of packaging and under different names. The retailer and surveyor need a calculation they can trace without relying on an unexplained spreadsheet total.

The initial customer is an insured independent shop with packaged goods, one location, itemised movement records, and a usable opening count. The operational recipient is a surveyor or claims associate reviewing the evidence before assessment. An owner with only payment totals and undated photos still benefits from a gap list, but those records do not establish stock at the cutoff.

### 1.1a Product direction from version 0.4

StockProof grows from a one-time reconstruction tool into a claim-ready service with three stages on one evidence engine: a stock ledger used every week (M3), a cover check at purchase and renewal (M4), and the claim pack after an incident (M1). All three stages now run locally on synthetic data, sharing one evidence engine and SQLite vault. A merchant who keeps records flowing in before an incident has evidence that survives the incident, which is the weakness of a tool opened only afterwards. Compliance wording for merchant-facing cover checks and real-document pilot calibration remain open before live rollout.

### 1.2 Evidence and alternatives

SBI General lists stock records and sale/purchase records among commercial-claim materials. New India Assurance distinguishes partial stock loss from total loss. These sources support the need for records and the separation of evidence collection from policy adjudication. They supply no validated estimate of retailer time, frequency, or willingness to pay for StockProof. [SBI General claims documentation](https://www.sbigeneral.in/claim/commercial) · [New India policy features](https://www.newindia.co.in/assets/docs/know-more/fire/new-india-bharat-sookshma-udyam-suraksha-policy/Key%20Features%20Document%20%28KFD%29.pdf)

| Existing alternative | Documented capability | StockProof hypothesis |
| --- | --- | --- |
| Merchant ledger and spreadsheet | Flexible joins, calculations and manual inspection | Shop owners can assemble an equivalent evidence trail with less re-keying. |
| Encircle | Contents inventory, photo evidence, and schedules of loss | The shop can establish pre-incident movement from source records before cataloguing damage. |
| InsurDex ClaimDesk | Surveyor-facing claim workflows, document extraction, fire reporting and assessment | Produce a narrower merchant-side reconstruction that the surveyor can inspect or reject. |
| Recoverly public prototype | Household inventory from room images and receipts, including multilingual support | Resolve units and item names across purchased, sold and physically returned shop stock. |

Public product and repository search found close precedents. Whether the exact workflow exists inside a private insurer or Paytm product is open. Discovery compares it with current merchant tooling and surveyor intake before committing to integration. [Encircle](https://help.encircleapp.com/hc/en-us/articles/27106829417869-Creating-Contents-Reports) · [InsurDex](https://insurdex.in/) · [Recoverly](https://devpost.com/software/recoverly)

### 1.3 Outcomes and release tiers

| Tier | Intended outcome | Scope |
| --- | --- | --- |
| P0 hackathon | Reconstruct a supported quantity from independent sources and show how it was calculated | Local upload, English OCR, text PDFs, UTF-8 CSV/TXT, catalog matching, opening and cutoff, provisional report, source inspection, reversible SKU review, JSON and printable HTML export. |
| P0.4 case vault | Keep a case across sessions and let a reviewer confirm that an export is unchanged | Saved cases on the device, sealed and chained report versions, audit trail, export verification, case erasure. Built and verified. |
| P1 partner pilot | Compare preparation effort and evidence completeness with existing workflow | Partner-defined checklist, audited consent, secure sharing, bounded retention, field research and masked historical case evaluation. Adds measured extraction quality (M2), surveyor review links and a hosted seal registry (M5). |
| P2 commercial exploration | Extend to more locations and document formats following pilot evidence | Running stock ledger (M3), cover check against sum insured (M4), transaction and POS adapters, multiple stores, role-based access, recall evaluation for more scripts, insurer-approved export formats. |

The product owns reconstruction and evidence presentation. The insurer and surveyor own damage verification, coverage, salvage treatment, exclusions, valuation, admissibility, and payout. Items such as consignment and ownership ambiguity require reviewer classification in the pilot. The local demo represents one store and whole packaged units. It does not infer stock from payment totals, reconstruct cash-only sales, read arbitrary ledger handwriting, or submit a legal or insurance claim.

## 2. Users and scenarios

| User | Current job | Decision they need from StockProof |
| --- | --- | --- |
| Shop owner | Gather supplier bills and shop records after an incident | See which document lines support each quantity and which records are missing. |
| Bookkeeper or family helper | Correct names and units and reconcile the date range | Identify a likely catalog match and fix it with a traceable reason. |
| Surveyor or claim associate | Validate the reconstruction against primary evidence | Trace an amount back to an original source excerpt and distinguish an asserted subtotal from verified physical stock. |
| Paytm broking operations, P1 | Support insured merchants and follow up on incomplete evidence | Route an evidence pack through an approved insurer process and measure the reduction in back-and-forth. |

| ID | Story | Release condition |
| --- | --- | --- |
| US-01 | As an owner, I upload invoice, sales and return files with a physical opening count. | Every readable source gets a status. Failures name the file and recovery action. |
| US-02 | As a bookkeeper, I select the dates and inspect a reconstructed product total. | Rows after the cutoff are visible in an exclusion list and never change the balance. |
| US-03 | As a surveyor, I trace a claimed contributor to the document line. | Each contribution includes source file, document ID, issuer, page/line, raw excerpt, extraction method, and signed conversion. |
| US-04 | As a shop owner, I review an unfamiliar item label without losing the rest of the report. | The unexplained quantity is held. A catalog selection plus reason can regenerate the report and leave a trace. |
| US-05 | As a reviewer, I handle incomplete records safely. | An absent opening count produces net movement only. Negative balances, missing factors and duplicate conflicts remain visible. |
| US-06 | As a demo operator, I repeat the same file set on a clean browser. | The application generates the same arithmetic and reason codes, then exports the same evidence as machine-readable JSON. |
| US-07 | As a reviewer, I compare an extracted line with the actual source. | The selected image opens beside its excerpt and checksum. Downloading an original returns the exact reconciliation input bytes. |
| US-08 | As a bookkeeper, I correct or undo an automated product assignment. | A written review updates the selected SKU and keeps the original suggestion. Undo recomputes the report from the same inputs. |
| US-09 | As a surveyor, I open a readable copy of the report outside StockProof. | The standalone print-ready packet has balances, counted lines, review items, excluded rows and a source register. |

| US-10 | As an owner, I save a case and return to it another day. | The saved case reopens with the same documents, dates, catalog, review decisions and figures. |
| US-11 | As a surveyor, I check that an evidence file is the one the merchant saved. | Verification reports unchanged and on record, unchanged but unknown to this vault, or changed. |
| US-12 | As an owner, I remove a case and its documents from the device. | The case, its versions and any documents no other case uses are erased after one confirmation. |

### 2.1 Primary journey

1. The merchant opens the local workspace, sets the opening date and incident cutoff, and chooses a shop catalog.
2. The merchant uploads one or more documents, checks the assigned document types, and confirms complete movement coverage only if warranted.
3. StockProof reads CSV rows directly, extracts selectable PDF text where present, or runs OCR on a scanned page or image. It records the original text and source location.
4. StockProof matches rows to the catalog, checks amounts and unit factors, rejects conflicting document identities, and filters by movement date.
5. The merchant inspects each product. The UI shows opening, purchased, sold, returned, and supported balance in the product's base unit.
6. The merchant reviews held or AI-matched items. The reviewer inspects the original, selects a catalog SKU and gives a reason. The report is rebuilt from the same files. Undo reapplies the original assignment rules.
7. The merchant saves the case. The server recalculates the report and seals it as the next version. Each later change produces a new version that commits to the one before it.
8. The merchant exports the evidence as JSON or a printable packet. A surveyor can independently reproduce the signed additions and subtractions using the source references and excerpts, and can check the JSON export against the vault that sealed it.

### 2.2 Recovery journeys

- Wrong upload type. Change the document type, clear affected review choices, and rerun. If the file is a monetary credit note, obtain a physical-return record separately.
- Unreadable source. Retain valid files in the report and ask the merchant for a clearer scan, selectable PDF or CSV. A locked PDF requires a readable copy.
- Missing inventory snapshot. Show net movement and request a dated opening count. Presenting net movement as ending stock is a failure.
- Shared record IDs. Hold all different-byte variants with the same issuer, type and ID. The reviewer keeps the trusted file and reruns.
- Changed export. A file that fails verification is not evidence of the saved version. Export the version again from the vault.
- Stale result. Any input change invalidates export and sealing until reconciliation runs again. Manual decisions are scoped to their original source context.

## 3. Functional requirements

| ID | Requirement and business rule | Acceptance evidence |
| --- | --- | --- |
| SP-01 | Accept CSV, UTF-8 TXT, PDF, PNG and JPEG. Trade files must identify type, issuer and document ID. The form supports eight files, six MB each, 18 MB total. | Ingest all four bundled file types in one browser run. A malformed or unsupported upload shows a bounded error. |
| SP-02 | Parse CSV records with `document_id,issuer,date,item,quantity,unit` and optional catalog SKU and pack factor. Text extraction reads explicit metadata and item/quantity/unit rows. | One malformed row leaves a row-level issue, while independently valid rows are still reviewed and counted. |
| SP-03 | Use offline OCR for supported photos and scanned PDF pages. Capture the source box and the minimum confidence of recognized text spans on the row. Hold rows below 0.84 in the local build. Retry a local inference failure once at smaller dimensions, then hold the affected source if extraction still fails. | The supplied return PNG yields two cartons with a `12` factor. A low-confidence line supplies no counted amount. If the bounded retry fails, other valid records still reconcile. |
| SP-04 | Resolve source item names with explicit SKU, exact name or alias, then bounded character similarity. Preserve numeric size tokens in fuzzy matching. | `Cardamom Tee 250g` matches the 250 g tea. A competing 500 g size never receives that fuzzy match. |
| SP-05 | Uncertain catalog matches must abstain. A reviewer may confirm a SKU with a short written reason. Record the original item and evidence location. | The `JH-BDL` sale stays out until explicitly assigned. A confirmation changes only its correct SKU and keeps the note. |
| SP-06 | Normalize opening, purchase, sale and physical supplier return quantities to the base unit. A carton, box or case needs a source-specific integer multiplier. | `10 cartons x 12 packs` yields 120 packs. A return without a factor stays held even if another document supplies a factor for that SKU. |
| SP-07 | Apply an inclusive interval in merchant calendar dates. Accept an opening count only on the start date. Exclude all rows later than the cutoff. | The sample's 17 November sale is visible in exclusions and the 16 November balance stays at 60. |
| SP-08 | Detect byte duplicates, cross-type duplicate conflicts and different files sharing issuer, ID and type. Hold conflicting files rather than picking a preferred version. | Identical files count once. Different versions with the same identity count neither. |
| SP-09 | Compute supported balance as opening + purchases - sales - supplier returns. If starting stock is missing or disputed, publish net movement only. | Negative quantities and multiple opening rows are flagged. Missing values never become zero by default. |
| SP-10 | Show an evidence record for every signed contributor. Include extraction method, line and source checksum. Show applicable exclusions and unresolved evidence even when totals exist. | Totals can be reproduced from included row contributions. Each inline disclosure has a raw excerpt. |
| SP-11 | Label any unconfirmed coverage, unresolvable line or negative balance as provisional. An intentional time exclusion does not by itself make a report provisional. | Changing the coverage checkbox changes status after rerun even when all listed movement matches. |
| SP-12 | Export a versioned evidence JSON from the current reconciled inputs. The export may be provisional and records that fact. | A browser download opens as JSON and includes sources, review and exclusions. A stale report cannot be exported. |
| SP-13 | Provide reproducible demo and clean case flows. Ship generated invoice and return assets along with the sales and opening CSV fixtures. | Repeat the demo, reset the case and re-upload sample sources using the normal form. |
| SP-14 | Inspect original source from counted, held and date-excluded rows if a source hash is available. Preview images, show the captured line and checksum, and offer exact original bytes for download. | Open the bundled return image, see the matching excerpt, download it and compare the bytes. Disable source actions when the report is stale. |
| SP-15 | Allow reviewed SKU confirmation or replacement of an AI catalog suggestion. Allow undo for active reviews, including a review that now blocks a unit check. Replacement preserves source quantity and original suggestion and re-runs existing validation. | The confirmed estimate records the original model suggestion and reason. Undo restores the base assignment. Explicit or exact SKU matches and incompatible units remain protected by the validation path. |
| SP-16 | Export printable HTML for the current reconciliation. Include status, signed calculations, source excerpts, decisions, review and exclusions, and source checksums. Original binaries are downloaded separately. | Open the downloaded packet with the server unavailable, print or save via browser, verify the 60-pack total and source hash, and verify user text renders as inert content. Both export buttons disable when inputs are stale. |

| SP-17 | Save a case to a vault on the device. The server recalculates the report from the submitted inputs and stores it as an immutable numbered version. A report supplied by the client is ignored. Saving identical inputs returns the current version. Limits are 100 cases and 50 versions per case. | `test_http_save_open_verify_delete` and `verify_vault` save twice and get one version, then change coverage and get version 2. |
| SP-18 | Seal each version with SHA-256 over canonical JSON of case ID, version, seal time, previous seal, inputs and report. Integral floats are stored as integers so a browser round trip seals the same bytes. | `test_versions_chain_and_identical_inputs_do_not_add_a_version` and `test_seal_survives_a_javascript_number_round_trip`. |
| SP-19 | Verify a JSON export. Report three outcomes: unchanged and on record in this vault, unchanged but not on record, or changed after sealing. State that a seal does not show the source documents are genuine. | `test_verify_detects_edits_and_unknown_vaults`. `verify_vault` uploads a sealed export, an edited copy and a non-JSON file. |
| SP-20 | Reopen a saved case with its original document bytes, dates, catalog, coverage flag and review decisions, and show its version history. | `verify_vault` reloads the page, opens version 2, checks the 60-pack formula and downloads the byte-identical return image. |
| SP-21 | Record case creation, sealing and deletion in a hash-chained audit log that holds no document content. Delete a case with its versions and any stored documents no other case references. | `test_delete_erases_documents_unless_another_case_uses_them`, `test_case_delete_preserves_ledger_blobs_and_entry_delete_prunes` and `test_tampered_audit_chain_is_detected`. `verify_vault` deletes a case and the export is then reported as not on record. |
| SP-22 | Expose a pluggable `Extractor` interface, content-based document kind detection (`POST /api/detect-kind`), and a repeatable extraction evaluation harness reporting per-format precision, recall, held rate, adverse false-count rate and latency. | `test_extractor_interface_and_custom_extractor`, `test_content_based_kind_detection_and_http_route`, `test_engine_does_not_import_web_or_storage`, and `scripts/eval_stockproof.py` on 13 labelled synthetic cases (100% precision, 100% recall, 0 adverse false counts). |
| SP-23 | Maintain per-shop weekly stock ledgers on the device: register shops with validated catalog, add or remove dated documents, compute as-of stock position with week-gap detection and readiness score, and launch ledger documents directly into the Claim Pack. | `tests/test_stockproof_ledger.py` (unit + HTTP routes) and `verify_ledger` in `scripts/verify_stockproof_browser.py`. |
| SP-24 | Run a cover check against a shop's positive sum insured using documented invoice `unit_cost` traced to invoice ID, date and line. Never value a missing opening balance as ending stock, distinguish `adequate`, `partial`, `underinsured` and `unknown`, and display a broker-review non-advice notice. | `test_cover_check_documented_cost_and_adequacy_states`, `test_cover_check_does_not_treat_missing_opening_as_balance`, `test_http_shop_ledger_cover_check_and_origin_gate`, and `verify_ledger`. |
| SP-25 | Create expiring, revocable read-only surveyor review links pinned to a sealed version (`/share/{token}`), support per-line `accepted` and `queried` comments without exposing prose in the audit chain, scope original file downloads strictly to that pinned version, export surveyor review JSON, and expose a status-only seal registry lookup (`GET /verify/{seal}`). | `tests/test_stockproof_surveyor.py` (unit + HTTP routes + origin gate) and `verify_surveyor` in `scripts/verify_stockproof_browser.py`. |
| SP-26 | Remember reviewed shorthand-to-SKU aliases per shop (`GET/POST/DELETE /api/shops/{id}/aliases`) with conflict protection, applying them across future ledger positions, cover checks and claim-pack handoffs. Support historical sealed version JSON downloads, multi-page mixed selectable/scanned PDF extraction, adversarial input rejection and concurrent vault writes. | `tests/test_stockproof_stress.py`, `scripts/eval_stockproof.py` (16 cases including 2-page mixed PDF and Indian GST invoice layouts), `verify_ledger` and `verify_vault`. |
| SP-27 | Provide cryptographic vault integrity auditing (`Vault.integrity_check`, `GET /api/vault/health`, `python -m stockproof audit`) checking audit chains, every version seal chain and every blob SHA-256, plus an offline export verification CLI (`python -m stockproof verify`). Support Indian GST table layouts (leading serial numbers, `12/ctn`, `pack of 12`, currency-prefixed rates) and standalone surveyor print-ready packets including surveyor review notes. | `test_vault_integrity_check_detects_version_blob_and_audit_tampering`, `test_cli_verify_and_audit_subcommands`, `test_http_vault_health_and_indian_gst_invoice_cover_check`, `verify_vault` and `verify_surveyor`. |
| SP-28 | Record DPDP sharing consent (`consents` table, `GET/POST/DELETE /api/cases/{id}/consents`) when issuing surveyor links; withdrawing sharing consent atomically revokes all active surveyor links for that case. Support optional PII excerpt masking (`redact_pii`) on surveyor views and printable packets without altering sealed bytes, plus a broker portfolio readiness overview (`GET /api/broker/summary`). | `test_dpdp_consent_withdrawal_revokes_shares_and_pii_redaction`, `test_broker_portfolio_summary_and_origin_gate`, `verify_ledger` and `verify_surveyor`. |
| SP-29 | Compare any two immutable sealed versions of a case (`GET /api/cases/{id}/diff?from=A&to=B`) showing status, coverage, file, override and per-SKU balance deltas. Export self-contained offline evidence bundle ZIPs (`GET /api/cases/{id}/bundle` and `GET /api/shares/{token}/bundle`) containing `evidence.json`, byte-identical `originals/`, `SHA256SUMS.txt` and `surveyor-review.json`, verifiable offline via `python -m stockproof verify <bundle.zip>` and browser `POST /api/verify-bundle`. | `test_version_diff_and_evidence_bundle_zip_with_cli_verify`, `verify_vault` and `verify_surveyor`. |
| SP-30 | Capture exact OCR image dimensions (`image_size`) alongside `bounds` on OCR source lines and render pixel-aligned OCR highlight overlays inside both merchant and surveyor source inspection modals. Surface surveyor line-level queries and approvals back inside the merchant case view (`GET /api/cases/{id}` `comments`) and merchant print-ready packets, and export standalone inert-CSP print-ready Cover Check HTML summaries (`printableCoverCheck`). | `test_mixed_file_sample_and_trace`, `test_http_surveyor_shares_comments_and_verify_registry`, `verify_desktop`, `verify_ledger` and `verify_surveyor` (plus visually verified `.runtime/stockproof/source-dialog.png`). |
| SP-31 | Normalize documented Indian billing/POS/Tally CSV column aliases (`normalize_csv_headers`) in both `parse_csv` and `detect_document_kind` while rejecting ambiguous duplicate headers. Provide formula-injection-safe CSV stock schedule exports (`stockScheduleCsv`) in Claim Pack and Surveyor Review, plus an expandable hash-chained Audit Trail inspector with JSON export inside Saved Cases (`#case-audit-trail`). | `test_billing_pos_csv_header_aliases_and_conflict_rejection`, `test_eval_harness_passes_quality_gates` (18/18 synthetic cases), `verify_desktop`, `verify_vault` and `verify_surveyor`. |
| SP-32 | Verify and restore offline `.zip` evidence bundles into any StockProof workspace (`Vault.unpack_bundle`, `POST /api/import-bundle`, and **Open verified bundle in workspace**). Strictly reject tampered seals, missing/mismatched originals, oversized uncompressed archives (>26 MB), or ZIP path traversal entries (`..` or absolute paths), while preserving original files, catalog, dates, manual overrides and surveyor review comments on valid imports. | `test_version_diff_and_evidence_bundle_zip_with_cli_verify` (clean share bundle import, tampered ZIP 400, path traversal ZIP 400, foreign origin 403) and `verify_vault` (delete case, re-verify ZIP, click **Open verified bundle in workspace**, confirm Reconciled 60-pack balance). |
| SP-33 | Generate a deterministic, pure-engine **Surveyor readiness checklist** (`build_readiness_checklist` in `stockproof/reconcile.py`) classifying concrete blockers (`unreadable_source`, `duplicate_conflict`, `missing_opening`, `low_ocr`, `unmatched_sku`, `missing_pack_factor`, `negative_balance`, `coverage_unconfirmed`) or `ready`, displayed in `#readiness-checklist` and embedded in `printablePacket`. Refresh the captioned demo video (`output/stockproof-demo.mp4`) covering OCR highlight boxes, readiness checklist, vault audit trail, surveyor review and broker overview. | `test_readiness_checklist_summarizes_blockers_and_ready_state`, `verify_desktop` and `record_demo` (visually inspected 4 representative frames from `output/stockproof-demo.mp4`). |
| SP-34 | Normalize Devanagari numerals (`०-९` via `normalize_indic_digits`) in dates, quantities, pack factors and INR unit costs while preserving verbatim Devanagari text in source excerpts, and accept Indian FMCG wholesale unit abbreviations (`pkt`/`pkts`, `btl`/`btls`, `nos`/`no`, `ctns`, `bx`). Add interactive per-SKU evidence drill-down in Stock Ledger Position (`#d-pos-evidence`) plus formula-safe CSV exports for Stock Ledger Position and Broker Portfolio Overview (`brokerPortfolioCsv`). | `test_devanagari_numerals_and_indian_fmcg_abbreviations`, `test_eval_harness_passes_quality_gates` (20/20 synthetic cases at 100% precision/recall, 0 adverse errors) and `verify_ledger`. |
| SP-35 | Extend `stockproof/redact.py` to mask Indian GSTIN, bank IFSC and UPI VPA handles alongside email, PAN, 12-digit ID and Indian mobile tokens without touching stock quantities, SKU codes, document IDs or dates. Add an offline batch CLI subcommand `python -m stockproof reconcile` supporting auto-detected or `kind:path` inputs, `--save-title` sealing, `--out-bundle` ZIP export and deterministic 0/2/1 exit codes. | `test_dpdp_consent_withdrawal_revokes_shares_and_pii_redaction` and `test_cli_reconcile_subcommand_and_bundle_verify` (including `verify` on the CLI-exported bundle). |
| SP-36 | Support editing a registered shop's product catalog (`POST /api/shops/{id}` with `catalog` and `#d-shop-catalog` UI editor) while rejecting removal of any SKU still referenced by remembered aliases. Add Saved Cases search filtering (`#case-search`) by title, status, date or seal prefix, plus a one-click **Copy link** action on active surveyor review links. | `test_update_shop_catalog_and_alias_referential_integrity`, `verify_vault`, `verify_ledger` and `verify_surveyor`. |
| SP-37 | Normalize Devanagari digits inside catalog item matching (`catalog.normalized`) so Devanagari size tokens (`२५०` vs `५००`) resolve accurately while preserving the numeric size guard. Provide transactionally consistent, integrity-verified SQLite vault backups via `Vault.backup_to_file`, `GET /api/vault/backup` (with `X-StockProof-SHA256` and 403 origin gate), `python -m stockproof backup <dest>` CLI, and **Backup vault (.sqlite3)** in Saved Cases, plus a drag-and-drop upload zone (`#file-dropzone`) displaying content-based kind-detection explanations. | `test_devanagari_numerals_and_indian_fmcg_abbreviations`, `test_atomic_vault_backup_http_and_cli`, `verify_desktop` and `verify_vault`. |
| SP-38 | Accept unambiguous Indian Tally/GST date formats (`DD.MM.YYYY`, `DD-Mon-YYYY`, `DD Mon YYYY`, `DD Month YYYY` with Devanagari numeral normalization) in `parse_date`, extract `document_date` inside `detect_document_kind` / `POST /api/detect-kind`, and enable multi-file auto-dated batch uploads (up to 8 files per batch) in Stock Ledger (`dashboard.js`). | `test_tally_and_dot_dates_and_detect_kind_document_date` and `verify_ledger` (multi-file upload of `opening-count.csv` + `supplier-invoice.pdf` auto-dated to `2026-11-01` and `2026-11-03`). |
| SP-39 | Parse Indian GST invoice tables with optional 4-to-8-digit HSN/SAC columns and currency-prefixed retail-unit `Rate` columns (without requiring an empty pack-factor cell) while ignoring trailing GST % and amount columns. Auto-populate blank Claim Pack `Opening date` and `Cutoff date` from content-detected `document_date` and provide one-click **Import catalog CSV** and **Download catalog CSV** in the Claim Pack workspace. | `test_gst_hsn_table_and_retail_rate_column`, `test_eval_harness_passes_quality_gates` (21/21 synthetic cases at 100% precision/recall, 0 adverse errors) and `verify_desktop` (auto-dated New case upload + catalog CSV export/import). |
| SP-40 | Guard Stock Ledger uploads (`Vault.add_document`, `POST /api/shops/{id}/documents`, `dashboard.js`) against duplicate files: identical bytes with the same kind return the existing entry with `duplicate: true` (skipped cleanly in batch uploads), while identical bytes under a conflicting kind are rejected with 400. Extend whole packaged-goods catalog base units to include `pouch`, `jar`, `tin`, `tube` and `sachet` (and fix singular `box` matching in `UNIT_PATTERN`), render the **Surveyor readiness checklist** (`#surveyor-checklist`) on `/share/{token}`, and align the pitch PDF and case study to 21 labelled cases. | `test_ledger_idempotent_duplicate_guard_and_extended_packaged_units`, `verify_ledger` (duplicate skip notice), `verify_surveyor` (`#surveyor-checklist`), and visually verified 1-page `output/pdf/stockproof-one-page-pitch.pdf`. |
| SP-41 | Export formula-injection-safe row-by-row **Evidence lines CSV** (`evidenceLinesCsv` in `packet.js`, wired in Claim Pack and Surveyor Review while respecting `redact_pii`) and **Export cover CSV** (`coverCheckCsv` in `packet.js` / `dashboard.js` with invoice cost source traces). Extend offline CLI `python -m stockproof reconcile` with `--overrides PATH` (replaying saved manual SKU decisions) and `--out-csv PATH` (writing RFC-4180 formula-safe stock schedule CSV). | `test_cli_reconcile_subcommand_and_bundle_verify` (`--overrides` + `--out-csv` + formula escaping), `verify_desktop`, `verify_ledger` and `verify_surveyor`. |
| SP-42 | Harden `Vault._documented_unit_costs` to reject conflicting duplicate invoice copies (distinct file hashes sharing issuer and document ID) so a held duplicate never leaks a `unit_cost` into Cover Check. Include formula-safe `stock-schedule.csv` (with its SHA-256 in `SHA256SUMS.txt`) inside every `.zip` evidence bundle, and surface the deterministic **Surveyor readiness checklist** inside Stock Ledger Position (`#d-pos-checklist`). | `test_cover_check_excludes_conflicting_duplicate_invoice_unit_costs`, `test_version_diff_and_evidence_bundle_zip_with_cli_verify`, `verify_vault` and `verify_ledger`. |
| SP-43 | Extraction cascade stage 1 (`stockproof/readers.py`, engine module): run a second OCR pass on a geometry-preserving enhanced image (CLAHE plus median filter) and hold any line whose two reads disagree on digits (`ocr_disagreement` checklist code). Record a per-line `reader` trace. Normalise OCR text with NFKC before header matching (fixes fullwidth `：` dropping the date). Decode GST e-invoice QR codes (ZBar first, then OpenCV variants) on images and PDF page 1, cross-check `DocNo`, `DocDt` and `ItemCnt` against the page, verify RS256 only with a user-supplied IRP key (`STOCKPROOF_IRP_PUBLIC_KEY`), and hold every row on mismatch or failed signature (`einvoice_mismatch`). Never claim a verified signature without a key. | `test_two_pass_ocr_agreement_and_einvoice_qr_states`, `test_eval_harness_passes_quality_gates` (25/25 cases), `verify_desktop` and `verify_surveyor` (reader trace in both source dialogs). |
| SP-44 | Full-stack security audit and hardening: server-side `redact_export` on `redact_pii` surveyor links (masking evidence, review, excluded, issuer, document ID, review notes, overrides and e-invoice fields while withholding raw originals and ZIP bundles); quadratic ReDoS fixes (`TABLE_HEADER`, `parse_text`) and 500-char line cap; bounded 64-connection server cap and `WORKERS` semaphore coverage on heavy GET/OCR/bundle routes; RFC 5987 UTF-8 `Content-Disposition` and bidi/control filename rejection; strict ZIP bundle validation (32-entry cap, duplicate-entry rejection, sanitised `unverified` imported comments, unregistered-bundle warning); expanded `redact_pii` (case-insensitive PAN/GSTIN/IFSC, split phones, bank A/c, Devanagari digits); CSV formula escaping for leading whitespace, full-width symbols and non-numeric strings; `Referrer-Policy`/`X-Frame-Options`/COOP/CORP headers; CLI bounded pre-read checks and atomic temp-file writes; and bounded content-addressed OCR/QR line caching (`STOCKPROOF_OCR_CACHE`) for fast repeat review/save reruns. | `tests/test_stockproof_readers.py` (25 edge-case tests), `tests/test_stockproof_security.py` (43 regression tests), `test_dpdp_consent_withdrawal_revokes_shares_and_pii_redaction`, and `scripts/verify_stockproof_browser.py` (148/148 total tests pass). |
| SP-45 | Salvage and damage schedule (quantities only, no payout calculation): allow merchants to record per-SKU `damaged`, `salvageable` and `undamaged` counts plus an optional single-line note in `reconcile(..., salvage=...)`. Enforce `damaged + salvageable + undamaged == balance` strictly on supported non-negative balances (rejecting inconsistent sums, booleans, negatives, missing-opening SKUs, or bidi/control characters). Seal splits inside `inputs.salvage`, track deltas in `diff_versions`, round-trip through `.zip` bundles, mask salvage notes in `redact_export`, include `damaged`/`salvageable`/`undamaged` columns in stock schedule CSVs, and render the schedule in Claim Pack (`#salvage-split`), Surveyor Review (`#surveyor-salvage`) and `printablePacket`. | `test_salvage_and_damage_split_validation_sealing_and_redaction` and `verify_desktop` (splitting `TEA-250` 60 packs into 35/15/10, verified in JSON, CSV and printable HTML packet). |
| SP-46 | GSTR-2B purchase coverage check (`stockproof/gstr2b.py`, pure engine module): accept an optional merchant GSTR-2B purchase register (CSV or XLSX via `openpyxl`, up to 6 MB / 2,000 rows / 24 MB uncompressed with ZIP bomb and path-traversal guards) in `reconcile`, `POST /api/reconcile`, `POST /api/cases`, and CLI `reconcile --gstr2b`. Cross-check in-period GSTR-2B invoices against uploaded purchase invoices by normalized invoice number and optional e-invoice GSTIN without ever creating or altering stock quantities. Surface `gstr2b_missing_invoice` warnings in `checklist` when GSTR-2B lists in-period invoices absent from uploads, seal `inputs.gstr2b` in the vault, include `gstr2b/<file>` in `.zip` bundles and restore flows, mask supplier GSTIN/PII in `redact_export`, and render the coverage summary in Claim Pack (`#gstr2b-coverage`), Surveyor Review (`#surveyor-gstr2b`) and `printablePacket`. | `tests/test_stockproof_gstr2b.py` (CSV, GST-portal XLSX, vault sealing/diff/bundle/restore, PII redaction, CLI `--gstr2b`, and adversarial ZIP/size/header checks), `test_engine_does_not_import_web_or_storage`, and `verify_desktop`. |

### 3.1 Core build standard

1. Source bytes and raw text remain distinct from parsed fields and derived amounts. Data from a parser can become evidence only after validation.
2. Every P0 numeric claim must have a source link or a clearly identified user decision. The arithmetic is deterministic integer arithmetic and always uses the same sign conventions.
3. A report formed from incomplete inputs stays visibly provisional. Reviewers can distinguish OCR uncertainty, item ambiguity, format error, date exclusion and absent opening counts.
4. A task reaches verified only after an automated check exercises its real caller. A browser demo, an exported artifact or a failed-case regression must be traceable from the task entry.
5. Update the PRD, context, tasks and handoff with any change to behavior, scope, or verification. A new proposal is labelled as such until implemented and checked.

### 3.2 Verification levels

| Level | Definition |
| --- | --- |
| Unit | Focused input and expected output are tested in isolation. |
| Wired | The real HTTP/browser workflow calls the component and returns the expected state. |
| Verified | Unit and real-caller evidence include adverse inputs, and the handoff records the exact result. |

## 4. Data and reconciliation model

| Entity | Fields and invariant |
| --- | --- |
| Case window | `start` and `end` calendar dates, inclusive. Start is at the beginning of the opening day. Prototype range is at most 365 days apart. |
| Catalog product | Stable `sku`, display `name`, one `base_unit`, zero or more aliases. Supported whole packaged base units are pack, bottle, bag, piece, pouch, jar, tin, tube and sachet. |
| Document | Selected `kind`, filename, content SHA-256, issuer, reference, extraction status and rows. SHA-256 identifies bytes and never establishes authenticity. |
| Source line | One-based page and line, raw extracted content, extraction method, optional OCR confidence and box in resized-image coordinates. PDF text lines are extraction order references. |
| Parsed movement | Product string, date, source quantity, unit, optional factor, optional source SKU. A supplier return is a physical outward movement. |
| Counted contribution | Stable row ID, signed integer amount in catalog units, normalized unit, factor, match method, optional similarity, optional original AI suggestion and review note, and full source-line record. |
| Review item | Explicit reason, source where available, optional SKU candidates and permitted resolution. A flagged line never invents a contribution. |
| Exclusion | Out-of-window row with original amount and source. Time-policy exclusions, parse failures and duplicates are distinguishable. |
| Report | Schema `version`, calendar span, coverage attestation, status, document summaries, SKUs and evidence, review list, and excluded rows. |
| Saved case | Opaque 32-character ID, title of up to 120 characters, created and updated times in UTC. |
| Sealed version | Case ID, number from 1, seal time, actor, inputs described by content hash, report, seal and previous seal. Immutable once written. |
| Audit entry | Sequence, case ID, time, actor, action, content-free detail, previous hash and entry hash. |

### 4.1 Calculation and identity rules

- Opening and purchases add. Sales and physically returned supplier stock subtract. The table displays held amounts separately from signed counted amounts.
- If a SKU begins with no stock, supply an explicit zero and opening date. One authoritative opening row per SKU is required for a supported balance.
- `{carton, case, box}` requires a factor on that row. `{unit}` or the catalog base unit uses factor 1. A non-base unit without an approved source-specific conversion is held.
- Row identifiers combine the source hash, page and line. Manual SKU decisions are replayed against the same case inputs for unmatched rows and AI-suggested matches. A stale decision, explicit source SKU match or exact catalog name or alias match is rejected. Undo recalculates with that decision omitted.
- Names with multiple exact alias matches require review. Fuzzy matching protects sizes and uses an absolute score and a separation margin. A match score expresses string similarity, not statistical calibration or confidence in a claim.
- A same-byte copy is a duplicate, including when filenames differ. If identical bytes are assigned different document types, all affected copies are held. If issuer, ID and type collide with different bytes, the document is held until the user selects a single source.
- The cutoff is a whole merchant date. A midday incident would require a transaction-time source and a design extension. The user must choose dates that suit the source granularity.
- Purchased does not automatically prove receipt at the shop. Upload documents representing movements and make the coverage attestation only when the source representativeness is defensible.

### 4.2 API definition

| Method | Path | Scope |
| --- | --- | --- |
| GET | `/` | Local workspace. |
| GET | `/api/demo` | Demo date range, catalog CSV and fixture links. |
| GET | `/samples/{filename}` | Four allowlisted demo sources. |
| POST | `/api/reconcile` | JSON with base64 source files, dates, catalog, coverage flag and manual matches. Returns the report or a structured `error`. |
| GET | `/api/cases` | Saved cases with latest version number, seal, status and dates. |
| POST | `/api/cases` | Reconcile request plus `title` and optional `case_id`. Recalculates, seals and returns the saved version. |
| GET | `/api/cases/{id}` | Latest sealed version, original files, version history and audit entries. |
| GET | `/api/cases/{id}/versions/{n}` | One sealed version as an evidence export. |
| GET | `/api/cases/{id}/diff` | Compare two sealed versions (`from`, `to`), returning status, file, override and per-SKU balance deltas. |
| GET | `/api/cases/{id}/bundle` | Download a self-contained ZIP bundle (`evidence.json`, `originals/`, `SHA256SUMS.txt`, `README-VERIFY.txt`). |
| DELETE | `/api/cases/{id}` | Erase the case, its versions and unshared documents. |
| POST | `/api/verify` | A sealed evidence export. Returns `intact`, `registered` and a plain verdict. |
| POST | `/api/verify-bundle` | Base64 `.zip` evidence bundle. Verifies `evidence.json` seal and every file in `originals/` against its sealed SHA-256 hash. |
| POST | `/api/import-bundle` | Base64 `.zip` evidence bundle. Verifies integrity first, then unpacks inputs, files, overrides and surveyor comments for workspace restore. |
| GET | `/verify/{seal}` | Status-only seal registry lookup returning `registered`, `version`, `sealed_at` and `status` with no document content. |
| GET | `/api/vault/health` | Full vault integrity report checking audit chain, every version seal chain and stored blob SHA-256 checksums. |
| GET | `/api/vault/backup` | Atomic, integrity-verified `.sqlite3` vault backup download with `X-StockProof-SHA256` header behind the loopback origin gate. |
| GET/POST/DELETE | `/api/cases/{id}/shares` | List, create (with DPDP consent and optional `redact_pii`) or revoke (`/{token}`) expiring read-only surveyor review links. |
| GET/POST/DELETE | `/api/cases/{id}/consents` | List, record, or withdraw (`/{consent_id}`) DPDP purpose consents; withdrawing sharing consent revokes active shares. |
| GET | `/api/broker/summary` | Portfolio-wide shop readiness, documented stock value, sum insured and underinsurance counts for broker operations. |
| GET | `/share/{token}` | Standalone read-only surveyor review page displaying balances, evidence, seal status and per-line review notes. |
| GET/POST | `/api/shares/{token}` | Load pinned sealed version and comments, download scoped original file (`/files/{hash}`), or add per-line comment (`/comments`). |
| POST | `/api/detect-kind` | Inspect document content (and filename fallback) to suggest `opening`, `invoice`, `sale` or `return`. |
| GET | `/api/ledger-demo` | Synthetic 3-week shop ledger catalog, file URLs, document dates and policy defaults. |
| GET/POST | `/api/shops` | List shops or register a shop with validated catalog and optional policy metadata. |
| GET/POST/DELETE | `/api/shops/{id}` | Inspect shop and weekly coverage, update policy/sum insured, or erase shop and unreferenced blobs. |
| GET/POST/DELETE | `/api/shops/{id}/documents` | List, add, or delete (`/{entry_id}`) dated documents in a shop's stock ledger. |
| GET/POST/DELETE | `/api/shops/{id}/aliases` | List, remember (`alias`, `sku`, `note`), or remove (`/{alias_id}`) per-shop shorthand aliases reused across ledger runs. |
| GET | `/api/shops/{id}/position` | Reconstruct shop stock as of `as_of`, returning balances, week gaps and readiness score. |
| GET | `/api/shops/{id}/cover-check` | Compare documented stock value at invoice cost against sum insured with cost-source traces and broker-review notice. |
| GET | `/api/shops/{id}/claim-inputs` | Export a shop's ledger files, catalog and date span for direct opening in the Claim Pack workspace. |

`400` means the request needs correction, `403` means the client is not the local workspace, `429` means the local worker limit is occupied, `404` means an unknown page, case or version, and `503` means the vault file could not be used. Individual file parsing failures generally produce a provisional `200` report so valid documents remain available. Totals are unsigned in the breakdown, signed in each contribution, and may be null for a missing opening or closing stock.

## 5. Experience and accessibility

| Surface | Essential states and interactions |
| --- | --- |
| Case documents | Empty/new case, sample loaded, files staging, per-file type, removal, editable catalog, date validation, coverage attestation, busy. |
| Reconciliation | Before run, working, error or retry, provisional or reconciled, stock table, review queue and cutoff exclusions. |
| Evidence viewer | No selection, product selected, formula, row summaries, raw source details, OCR and catalog match explanation. Source inspection has a keyboard-dismissable pop-up, an image preview when supported, and an original download. |
| Review | Held source lines have no contribution. Select a known product and give a reason for a held or AI-suggested match. A full run applies the change. Undo triggers another run. |
| Saved cases | Empty list, saved list with dates, version count, status and latest seal. Open restores the workspace and shows version history. Delete asks for confirmation. A file check reports one of three verdicts in text. |
| Export | JSON and print-ready HTML are available after a successful current report. A saved version's export carries its seal, and the packet prints the seal or says it is an unsealed working copy. Both mark provisional status and include captured source text. The HTML is self-contained and inert. |

Use keyboard-accessible buttons and native disclosures, labelled file/type/date/review inputs, visible focus, and textual status. The layout stacks on small screens and any overflow stays inside the stock table. Avoid relying on colour alone for identity, status or sign. The prototype is English-first. CSV/TXT preserve UTF-8 item names, including aliases in other scripts, while bundled OCR coverage is limited to the installed model. Localise only after measuring field use and OCR error by language and script.

## 6. Security, privacy and insurance boundaries

- P0 is a single-user, loopback-only prototype. It holds source documents in browser memory and processes them in Python memory. No external AI API or storage is part of the request path. Nothing is stored unless the user saves a case. A saved case is kept in an unencrypted SQLite file on the same device until the user deletes it.
- A seal shows that an export is unchanged since it was saved and that the issuing vault has a record of it. It is an unkeyed hash, so the vault lookup is the control against a re-sealed forgery. It does not show that a source document is genuine.
- A local application is not a sharing or authorisation system. A partner deployment requires authentication, tenant boundaries, encryption, a tested deletion/retention plan, and access logs.
- Source text can contain names, GST and bank references. The prototype ships with synthetic files. P1 requires agreed field minimisation, notices and applicable consent, and access and deletion responsibility with the insurer or broker.
- The browser treats uploaded text as content. The local server validates upload names, formats, byte limits, page/image bounds and origin. Production requires isolated document parsing, malicious-file testing and operational monitoring.
- The system can show a report and source excerpt. It cannot prove authenticity, stock ownership, physical damage, coverage or claim amount. Keep the original policies and documents and use the insurer's established intake route.
- Paytm Insurance Broking's direct broking licence is a distribution rationale. Pilot design needs a sponsoring broker, insurer and surveyor workflow owner. [Paytm licence renewal](https://paytm.com/document/ir/stock-exchange-submissions/fy2025-26/feb/Disclosure_Reg_30_LODR_10_Feb_2026.pdf#page=1) · [MeitY DPDP Rules](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025686cadad39.pdf)

## 7. Exceptions and operational limits

| Trigger | Expected behavior | Recovery |
| --- | --- | --- |
| File type unsupported, oversized or invalid encoding | Reject upload with a file error. | Use a supported file and retry. |
| Image too large, unreadable page, weak OCR, or password-protected PDF | Hold the affected document or rows; retain other source evidence. | Crop, export a clear copy, or convert to CSV. |
| Ambiguous SKU or package-size mismatch | Hold line and show source and alternatives. | Choose a SKU with rationale or correct source catalog. |
| Zero sale, fractional pack, unknown unit, or blank pack factor | Hold the line with the original token. | Correct from documentary evidence. No inferred quantities. |
| Financial credit / discount only | No physical stock effect. | Obtain a supplier return or goods dispatch record. |
| Date missing / ambiguous or cutoff before opening | Named error and no unsupported movement. | Edit case dates or fix document metadata. README documents accepted date formats. |
| Conflicting copies | Hold different content under the same identity or bytes under different types. | Remove duplicate/conflicting source and rerun. |
| Sale exceeds source stock | Show the arithmetic, mark provisional, and ask for missing movement evidence. | Check cutoffs, opening, duplicates and receipts. |
| Browser reload or new case | No retained unsaved case session. | Save the case before resetting, or export the current evidence, and keep original documents independently. |
| Vault full, vault file unusable or case not found | Named error. No partial version is written. | Delete a case that is no longer needed, check the device storage, or start a new case. |
| Evidence file fails verification | State whether it changed or is simply unknown to this vault. | Export the version again from the vault that sealed it. |
| Request overlap, disconnected browser or abandoned case | Local concurrency cap, no partial exports, independent requests. | Retry the same inputs. Audit exports before use. |

## 8. Success measures and first pilot

### 8.1 Prototype gates

| Gate | Target | Measurement |
| --- | --- | --- |
| Numeric correctness | Every accepted demo movement sign and factor matches the pre-registered labels. | Golden fixture assertions and browser-visible 60-pack tea stock. |
| Evidence coverage | All counted rows carry source coordinates or CSV line references. | Verify response JSON and click sample evidence disclosures. |
| Abstention | Ambiguous or low-confidence inputs never silently contribute. | Test unsupported name, unreadable source, wrong factor and duplicate conflicts. |
| Repeatability | Identical validated inputs produce the same result. | Run the same payload twice, including a manual match. |

### 8.2 45-day partner pilot proposal

- Segment and venue. Insured kiranas and small packaged-goods stores enrolled through one broker/insurer cohort in one region. Start with masked historical files. Recruit approximately 30 comparable case packs and at least two surveyors. Validate feasibility before setting a live-case target.
- Baseline. Time from first available packet to a surveyor-reviewable stock evidence pack under the existing workflow. Compare manual and StockProof-assisted flows on matched packets, using a crossover or balanced assignment to reduce case difficulty bias. Observers record time, including corrections and unresolved evidence. The baseline is unknown.
- Primary metric. Median minutes to produce a surveyor-reviewable packet. Continue if assisted cases reach the agreed quality bar and median time is at least **50% lower** than the manual baseline.
- Quality guardrail. Every counted row in sampled outputs has a valid source. Pause on an unsupported quantity represented as established stock. Track SKU matching precision, abstention by document type, and requests for correction as diagnostics. Surveyors review against a checklist blind to the original workflow where practical.
- Timing. Week 1 agree evidence standard and label schema. Weeks 2 and 3 run historical packets. Weeks 4 through 6 review errors, repeat hard cases, and publish a go/pivot/stop decision.
- People and budget. One engineer, one product/merchant ops lead, two part-time surveyors, insurer claims owner and privacy reviewer. Planning cap of ₹2 lakh, including onboarding, labelling and evaluation. No committed partner or budget is assumed.

### 8.3 Market and capture model

Paytm reported 1.64 crore merchant subscriptions including devices for September 2026. This is a distribution anchor rather than a count of eligible insured retailers. For initial planning, suppose 5% of those subscriptions represent packaged-goods shop candidates and 10% of that subgroup has both appropriate coverage and usable records. The illustrative serviceable cohort is 82,000 subscriptions before deduplication. Reaching 2% to 5% in 12 to 24 months implies roughly 1,640 to 4,100 eligible subscriptions onboarded. Validate merchant/location deduplication, insured stock exposure and event frequency with actual partner data. [Paytm Q2 FY27 operating metrics](https://paytm.com/document/ir/financial-results/fy2026-27/Earnings-Presentation_Q2-FY-2027_INR_Paytm.pdf#page=18)

Begin as a broker service offered alongside eligible shop cover. Commercial impact depends on reduced surveyor rework, reduced missing-document follow-up, and take-up of renewal/service features. Do not extrapolate value using assumed claim frequency alone. The first pilot records time saved by role and per-case processing cost so an insurer can assess a service fee or bundled option after quality is proven.

## 9. Technical quality and rollout

| Area | P0 standard | Before P1 |
| --- | --- | --- |
| Deployment | Python loopback server, local OCR and CPU catalog inference. | Approved hosting, access policy, isolated workers, incident recovery and third-party review. |
| Reproducibility | Stable signed total and trace for a given document set. Immutable sealed versions with seal time. The actor is a fixed local value. | Named review actors, hosted seal registry and source access controls. |
| Performance | Local prototype favors reliable extraction and report throughput for one user. Establish actual cold and warm timing during verification. | Set measured per-page and per-case p95 targets from representative retailer files and hardware. |
| Storage | Memory-only processing until the user saves. Saved cases sit in a local SQLite file with secure delete. User-triggered JSON, HTML and individual original downloads. | Encryption, regional storage approval, retention and deletion policy, signed export where appropriate. |
| Audit | Structured commercial evidence, readable raw excerpt, review reason and source reference. | Independent adjudication of source authenticity, OCR errors and missing-document rates. |
| Monitoring | Tests for normal and adverse file inputs. | Case-level diagnostics without full document logging, bounded timeouts, failure and rollback procedures. |

Roll out first as a synthetic hackathon demo, then a retrospective validation on redacted cases, then a constrained live pilot. Rollback at P0 is a new case or previous source version. Rollback at P1 is disabling evidence generation and restoring manual intake. Policy adjudication and claim funding remain in the existing channel.

## 10. Risks, assumptions and open decisions

| Risk or assumption | Trigger | Owner and response |
| --- | --- | --- |
| Merchant records are too sparse | Most sampled shops have neither usable opening counts nor SKU-level sales | Product and merchant ops test supplier confirmation or sell-through reconstruction. Narrow the target to POS-equipped insured stores if needed. |
| Duplicate records or OCR can overstate stock | Document collisions or high-confidence misreads | Engineering freezes affected output, records a regression and lowers automatic coverage until independently rechecked. |
| Insurer already performs the same merchant-side service | Claims partner demos a similar evidence reconstruction step | Product compares prep time and error rates, then pivots to the remaining document-intake bottleneck or stops. |
| Surveyors reject outputs as evidence | Reviewers decline the packet or require a different source chain | Claims owner agrees a minimum packet standard and reruns masked examples before a live pilot. |
| Merchant shares sensitive evidence unintentionally | Export includes identifiers or is sent to the wrong person | Privacy owner sets consent screens, redaction and export controls for pilot. Sample-only local demo limits exposure. |
| Assisted process ignores returned or consigned goods | Surveyor sees movement claims based only on monetary credits | Keep physical-return requirements and add ownership and location distinctions when source data supports them. |

Open before pilot selection: who supplies representative records, which policy and insurer cohort is in scope, whether cases need same-day timestamps, whether store ownership transfers and stock adjustments are material, which languages and scripts dominate, what merchant identity fields are allowed, and how much documentation work the surveyor performs today. Owners are the product lead, insurer claims owner and privacy reviewer. Resolve in the first pilot week. The decision record must show the accepted source assumptions rather than treating absence of evidence as permission to infer them.

## 11. Change log and maintenance

| Version | Change | Evidence |
| --- | --- | --- |
| 0.1 | Set StockProof's one-store reconstruction scope, validation rules, demo, pilot metrics and explicit open dependencies. | [Live project context](01_CONTEXT.md), [task status](02_TASKS.md), [handoff](03_HANDOFF.md). |
| 0.2 | Verified the actual OCR, PDF and CSV path, source-linked 60-pack balance, cutoff exclusions, reviewer correction, export and browser layout. Captured scope limits for the next iteration. | Project test suite, desktop/mobile Playwright run, [verified task evidence](02_TASKS.md). |
| 0.3 | Added original source inspection, reversible review of AI suggestions, a print-ready stock evidence packet and bounded OCR recovery. | Requirements SP-03 and SP-14 to SP-16, and [verification tasks](02_TASKS.md). |

| 0.4 | Set the three-stage product direction. Added the case vault: saved cases, sealed and chained versions, export verification, audit chain and case erasure. Added the architecture document and roadmap M1 to M7. | Requirements SP-17 to SP-21, [architecture](04_ARCHITECTURE.md), and tasks SP-T11 to SP-T13 in the [task ledger](02_TASKS.md). |
| 0.5 | Completed and verified local Stock Ledger (M3), Cover Check at documented invoice cost (M4), and synthetic M2 extraction harness, Extractor interface, content-based kind detection and engine import boundary. Connected ledger handoff to Claim Pack and removed external font requests for strict offline operation. | Requirements SP-22 to SP-24, `tests/test_stockproof_ledger.py`, `tests/test_stockproof_eval.py`, `scripts/eval_stockproof.py`, and `verify_ledger` in `scripts/verify_stockproof_browser.py`. |
| 0.6 | Built local Surveyor Review and Seal Registry (M5): expiring/revocable read-only links (`/share/{token}`), per-line accept/query comments, version-scoped original downloads and status-only `GET /verify/{seal}`. Updated pitch, case study and captioned demo MP4 and visually inspected rendered artifacts. | Requirement SP-25, `tests/test_stockproof_surveyor.py`, `verify_surveyor`, `output/pdf/stockproof-one-page-pitch.pdf` and `output/stockproof-demo.mp4`. |
| 0.7 | Added per-shop remembered alias memory (`shop_aliases`), historical version JSON downloads, surveyor review record JSON export, multi-page mixed selectable/scanned PDF pagination handling, and adversarial security + 8-thread concurrent vault stress tests. | Requirement SP-26, `tests/test_stockproof_stress.py`, 14-case `scripts/eval_stockproof.py`, and updated Playwright flows. |
| 0.8 | Added full cryptographic vault integrity check (`GET /api/vault/health` + `#vault-health` badge), offline CLI subcommands (`python -m stockproof verify` and `audit`), Indian GST invoice layout/currency-rate parsing (16-case eval harness), and standalone surveyor print-ready packets with embedded surveyor review notes. | Requirement SP-27, `tests/test_stockproof_stress.py`, 16-case `scripts/eval_stockproof.py`, `verify_vault` and `verify_surveyor`. |
| 0.9 | Added DPDP consent ledger (`consents`) with atomic cascade revocation of active surveyor shares on consent withdrawal, optional PII excerpt masking (`stockproof/redact.py`) preserving sealed integrity, and a Broker portfolio readiness view (`GET /api/broker/summary`). | Requirement SP-28, `test_dpdp_consent_withdrawal_revokes_shares_and_pii_redaction`, `test_broker_portfolio_summary_and_origin_gate`, `verify_ledger` and `verify_surveyor`. |
| 1.0 | Added sealed version diff (`GET /api/cases/{id}/diff` and UI comparison table), self-contained ZIP evidence bundles (`GET /api/cases/{id}/bundle` and `GET /api/shares/{token}/bundle`), and offline ZIP bundle verification in `python -m stockproof verify <bundle.zip>`. | Requirement SP-29, `test_version_diff_and_evidence_bundle_zip_with_cli_verify`, `verify_vault` and `verify_surveyor`. |
| 1.1 | Added OCR `image_size` pixel-aligned highlight boxes in merchant and surveyor source modals, surfaced surveyor line-level comments inside merchant case views, and added standalone print-ready Cover Check HTML reports. | Requirement SP-30, `test_mixed_file_sample_and_trace`, `verify_desktop`, `verify_ledger` and `verify_surveyor`. |
| 1.2 | Added Indian billing/POS/Tally CSV header alias normalization, formula-injection-safe CSV stock schedule exports, and an interactive hash-chained Audit Trail inspector with JSON export. | Requirement SP-31, `test_billing_pos_csv_header_aliases_and_conflict_rejection`, 18-case eval harness, `verify_vault` and `verify_surveyor`. |
| 1.3 | Added verified offline `.zip` bundle workspace restoration (`POST /api/import-bundle`) with ZIP path-traversal protection and refreshed submission pitch artifacts. | Requirement SP-32, `test_version_diff_and_evidence_bundle_zip_with_cli_verify`, `verify_vault` and visually verified pitch PDF. |
| 1.4 | Added pure-engine Surveyor readiness checklist (`build_readiness_checklist`) in UI and print packets, and regenerated the captioned demo MP4. | Requirement SP-33, `test_readiness_checklist_summarizes_blockers_and_ready_state`, `verify_desktop` and visually inspected demo frames. |
| 1.5 | Added Devanagari numeral normalization and Indian FMCG wholesale unit abbreviations (20-case eval harness), Stock Ledger per-SKU evidence drill-down, and position/broker CSV exports. | Requirement SP-34, `test_devanagari_numerals_and_indian_fmcg_abbreviations`, 20-case eval harness and `verify_ledger`. |
| 1.6 | Extended `stockproof/redact.py` to mask GSTIN, bank IFSC and UPI VPA handles, and added offline batch CLI `python -m stockproof reconcile`. | Requirement SP-35, `test_dpdp_consent_withdrawal_revokes_shares_and_pii_redaction` and `test_cli_reconcile_subcommand_and_bundle_verify`. |
| 1.7 | Added editable shop catalog with alias referential integrity guard, Saved Cases search filter, and one-click surveyor link copy. | Requirement SP-36, `test_update_shop_catalog_and_alias_referential_integrity`, `verify_vault`, `verify_ledger` and `verify_surveyor`. |
| 1.8 | Fixed Devanagari size-token normalization in catalog matching, added atomic integrity-verified SQLite vault backups (HTTP + CLI + UI), and added drag-and-drop uploads with content-detection traces. | Requirement SP-37, `test_atomic_vault_backup_http_and_cli`, `verify_desktop` and `verify_vault`. |
| 1.9 | Added Indian Tally/GST date formats, content-based `document_date` extraction in `POST /api/detect-kind`, and multi-file auto-dated Stock Ledger batch uploads. | Requirement SP-38, `test_tally_and_dot_dates_and_detect_kind_document_date` and `verify_ledger`. |
| 2.0 | Added Indian GST HSN/SAC column and currency-rate retail-row parsing (21-case eval harness), Claim Pack auto-date filling from detected document dates, and one-click Catalog CSV import/export. | Requirement SP-39, `test_gst_hsn_table_and_retail_rate_column`, 21-case `scripts/eval_stockproof.py` and `verify_desktop`. |
| 2.1 | Added idempotent Stock Ledger duplicate-file protection (rejecting cross-type byte collisions), extended whole packaged-goods base units (`pouch`, `jar`, `tin`, `tube`, `sachet`) plus singular `box` regex fix, rendered the Surveyor readiness checklist on `/share/{token}`, and synced the one-page pitch PDF and panel case study to 21 labelled cases. | Requirement SP-40, `test_ledger_idempotent_duplicate_guard_and_extended_packaged_units`, `verify_ledger`, `verify_surveyor` and visually inspected `output/pdf/stockproof-one-page-pitch.pdf`. |
| 2.2 | Added formula-safe row-by-row Evidence lines CSV (`evidenceLinesCsv`, respecting `redact_pii` on surveyor shares), Cover Check valuation CSV (`coverCheckCsv`), and CLI `--overrides` / `--out-csv` flags on `python -m stockproof reconcile`. | Requirement SP-41, `test_cli_reconcile_subcommand_and_bundle_verify`, `verify_desktop`, `verify_ledger` and `verify_surveyor`. |
| 2.3 | Hardened Cover Check unit-cost lookup to exclude conflicting duplicate invoice copies, bundled formula-safe `stock-schedule.csv` inside every `.zip` evidence bundle, and surfaced the Surveyor readiness checklist in Stock Ledger Position. | Requirement SP-42, `test_cover_check_excludes_conflicting_duplicate_invoice_unit_costs`, `test_version_diff_and_evidence_bundle_zip_with_cli_verify`, `verify_vault` and `verify_ledger`. |
| 2.4 | Started the extraction cascade: two-pass OCR agreement with hold-on-disagreement, NFKC header normalisation, GST e-invoice QR decode and page cross-check with optional RS256 verification, reader trace in UI, packet and evidence-lines CSV, and 4 new hard eval cases (25 total). Heavy tiers (layout VLM, Indic OCR, Qwen3-VL fallback, local LLM field mapper) remain proposed pending GPU, hosting-policy and model-download decisions. | Requirement SP-43, `test_two_pass_ocr_agreement_and_einvoice_qr_states`, 25-case `scripts/eval_stockproof.py`, `verify_desktop` and `verify_surveyor`. |
| 2.5 | Completed full-stack security audit and hardening (H1-H3, M1-M5, L1-L9): server-side `redact_export` with raw file/bundle withholding on masked shares, ReDoS fixes + 500-char line cap, 64-connection and heavy-route worker caps, RFC 5987 filenames + bidi rejection, strict ZIP validation + sanitised unverified imported comments, expanded PII redaction, hardened CSV escaping, security headers, bounded/atomic CLI file I/O, and content-addressed OCR/QR caching. | Requirement SP-44, `tests/test_stockproof_readers.py`, `tests/test_stockproof_security.py`, 148/148 pytest passed and `scripts/verify_stockproof_browser.py`. |
| 2.6 | Added quantity-only Salvage and damage schedule (`validate_salvage`, sealed `inputs.salvage`, version diff, bundle round-trip, PII redaction, CSV columns, Claim Pack `#salvage-split`, Surveyor Review `#surveyor-salvage`, and print-ready packet section). | Requirement SP-45, `test_salvage_and_damage_split_validation_sealing_and_redaction`, 149/149 pytest passed and `scripts/verify_stockproof_browser.py`. |
| 2.7 | Added GSTR-2B purchase coverage check (`stockproof/gstr2b.py`, CSV/XLSX parser with ZIP-bomb/path-traversal guards, `gstr2b_missing_invoice` checklist warning, sealed `inputs.gstr2b`, bundle/restore, PII redaction, CLI `--gstr2b`, and Claim Pack / Surveyor / print-ready packet tables). | Requirement SP-46, `tests/test_stockproof_gstr2b.py`, 153/153 pytest passed and `scripts/verify_stockproof_browser.py`. |

When requirements change, increment this version and amend the affected IDs and acceptance criteria. Record new evidence, changed assumptions and any gaps in the same change as the code or materials. Daily or recurring monitoring is not required to keep this document current during active development. Activity state is tracked in the handoff and task files.
