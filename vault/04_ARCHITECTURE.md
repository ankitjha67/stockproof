# StockProof product and system architecture

| Field | Value |
| --- | --- |
| Version | 1.0 plan, written 10 December 2026 |
| Method | [Product Architect](https://github.com/ankitjha67/product-architect) phases 0 to F, condensed into one document |
| Built and verified today | Milestones M1 (case vault with version diff, searchable case list, atomic verified SQLite backup, ZIP bundles with `stock-schedule.csv` and cross-device verified restore, interactive audit trail viewer, Surveyor readiness checklist, Catalog CSV import/export, Evidence lines CSV and offline CLI reconcile/verify/audit/backup with `--overrides`/`--out-csv`), M2 synthetic harness (21-case evaluation set, Extractor interface, billing/POS/Tally CSV header adapter, Tally/GST date formats, GST HSN/SAC and retail rate table parsing, Devanagari numerals and size tokens, extended whole packaged-goods base units and FMCG unit abbreviations, drag-and-drop upload with content-based kind and date detection, multi-page mixed PDFs, OCR `image_size` highlight overlays), M3 (local stock ledger with editable shop catalog, multi-file auto-dated idempotent batch upload with duplicate guard, readiness checklist, per-SKU evidence drill-down and CSV export, remembered shop aliases, broker portfolio overview with CSV export), M4 (local cover check at documented invoice cost with duplicate-conflict exclusion, print-ready summary and CSV export) and M5 local surveyor review (expiring read-only links with one-click copy, readiness checklist, source inspection modal with OCR highlight, formula-safe schedule and evidence-lines CSV export, per-line accept/query feedback surfaced to merchants, DPDP consent revocation, GSTIN/IFSC/UPI/PII redaction, status-only seal registry). See [tasks](02_TASKS.md) SP-T11 to SP-T34 |
| Remaining planned work | Real-document M2 calibration and Devanagari OCR, compliance approval for M4 wording, hosted multi-tenant M6 hardening and M7 partner pilot |

Requirements live in the [PRD](00_PRD.md). Wire formats live in the [contracts](05_CONTRACTS.md). This document explains the product shape, the system design and the order of work.

## 1. Product upgrade in one page

StockProof 0.3 was a single-use tool: after a flood or fire, rebuild stock from papers. That is a rare event, so the merchant has no reason to open it before the loss, and after the loss many of the papers are already gone.

StockProof 1.0 becomes "claim-ready from day one". It has three stages that share one evidence engine.

| Stage | When the merchant uses it | What it does | Status |
| --- | --- | --- | --- |
| 1. Stock ledger | Every week, before any incident | Reads new invoices, sales exports and return slips. Keeps a running, source-linked stock position per product and shows gaps in the records. | Built locally, M3 |
| 2. Cover check | At policy purchase and renewal | Values supported stock at documented invoice cost and compares it with the sum insured. Flags likely underinsurance or partial valuation with a broker-review notice. | Built locally, M4 (compliance wording open) |
| 3. Claim pack | After an incident | Reconstructs stock at the cutoff date, holds uncertain lines for review, and exports a sealed packet a surveyor can verify. | Built, M1 |

The engine rule is unchanged and applies to all three stages: the model proposes, rules validate, arithmetic is deterministic, and anything uncertain is held for a person.

### 1.1 Why AI is the core

Remove the AI and the product stops working, because the inputs are photographs, scanned PDFs and shop shorthand.

| AI job | Today | Planned |
| --- | --- | --- |
| Read documents | Local OCR (RapidOCR on ONNX Runtime) with per-line confidence and abstention below 0.84 | Devanagari and mixed-script models, measured per script (M2) |
| Find rows in a layout | Rule-based table parser for three layouts | Layout-tolerant extractor behind one interface, with the same validation gate (M2) |
| Match item names to products | Character n-gram similarity with size guards and a separation margin | Learned matcher trained on reviewer decisions (M2) |
| Decide when not to answer | Fixed thresholds | Thresholds calibrated on a labelled set, reported per document type (M2) |
| Classify document type | Filename hint in the browser, corrected by the user | Content-based classifier (M2) |

## 2. Research gate

Verdict: **adjacent solutions only** (Product Architect verdict C). No product was found that does merchant-side stock reconstruction for small Indian shops. The job is done today by workarounds. This is a bounded search, not proof that nothing exists.

| ID | Finding | Source | Confidence |
| --- | --- | --- | --- |
| E1 | Chartered accountants sell the service of turning raw records into a surveyor-ready stock claim file. The workaround is paid human labour. | [TaxGuru, 25 December 2025](https://taxguru.in/corporate-law/stock-insurance-claim-damaged-inventory-building-surveyor-ready-claim-file.html) | Medium |
| E2 | A fire stock claim is described as an accounting reconstruction of opening stock, purchases and sales around the loss date. | [Fin in 2 Min, 14 August 2026](https://finin2min.com/articles/fire-insurance-stock-claim-inventory-records-gst-data-and-surveyor-reconciliation.html) | Medium |
| E3 | Shop fire claims need stock statements, invoices and answers to survey queries. | [CoverBiz, 11 November 2026](https://coverbiz.in/blog/shop-fire-insurance-claim-documents) | Medium |
| E4 | A consumer commission ruling turned on a stock register and an underinsurance deduction. Stock records decide money. | [CAclubindia, 15 March 2023](https://www.caclubindia.com/judiciary/stock-at-different-locations-but-maintained-one-stock-register-5245.asp) | Medium |
| E5 | Claims of ₹1,00,000 and above are stated to need a licensed surveyor. | [Insurance Institute of India IC-56](https://www.insuranceinstituteofindia.com/documents/d/guest/ic-56-eng-07-08-23) | Medium. Confirm the current threshold with compliance |
| E6 | Insurer-side document AI is an established market (ABBYY, Affinda, fileAI). It serves the insurer's intake, not the merchant. | Vendor pages found by search | Medium |
| E7 | Contents-inventory apps for claims exist abroad (Encircle, Scanlily, Recoverly). They catalogue damaged items, not pre-incident movement. | See [PRD](00_PRD.md) section 1.2 | Medium |

Limits of this search: sources E1 to E6 were taken from search result summaries on 10 December 2026 and were not read in full. No app-store, patent or insurer-internal search was run. No source measures how often small-shop claims fail on stock records, so that frequency remains unknown.

Why the niche may be empty: small-shop premiums are low, so nobody can afford a human to prepare each file. That is the argument for software with a distribution owner. It is also the main risk: low premiums mean low willingness to pay, so the value must show up as broker retention and claims cost, not as a merchant fee.

## 3. Users and core flows

| User | Stage | Goal |
| --- | --- | --- |
| Shop owner or family helper | 1, 2, 3 | Keep records flowing in with little effort and know the shop is covered |
| Bookkeeper | 1, 3 | Fix names and units once and have the fix remembered |
| Surveyor or claims associate | 3 | Check a packet quickly and trust that it has not changed |
| Broker operations at Paytm Insurance Broking | 2, 3 | See which merchants are underinsured or claim-ready |

Claim pack flow, as built: upload, reconcile, review held lines, save a sealed version, export, surveyor verifies the seal. Each save reruns the reconciliation on the server, so a browser can never store a report the engine did not compute.

## 4. System context

```mermaid
flowchart LR
  M[Merchant or bookkeeper] --> SP[StockProof]
  S[Surveyor or claims associate] --> SP
  B[Broker operations] --> SP
  SP -. planned M3 .-> PM[Paytm merchant sales data]
  SP -. planned M5 .-> INS[Insurer claims intake]
  SP -. planned M6 .-> ID[Paytm merchant login]
```

Today StockProof has no outbound connection. All three dotted links need a partner agreement and are not built.

## 5. Containers

### 5.1 Today, verified

```mermaid
flowchart TB
  UI[Browser workspace: index.html, app.js, packet.js] -->|JSON over loopback| API[Python HTTP server: stockproof/__main__.py]
  API --> DOC[documents.py: intake, OCR, row parsing]
  API --> CAT[catalog.py: item matching]
  API --> REC[reconcile.py: rules and signed arithmetic]
  API --> STO[store.py: case vault]
  DOC --> OCR[RapidOCR on ONNX Runtime, on device]
  STO --> DB[(SQLite file in .runtime)]
```

| Module | Responsibility | Must never do |
| --- | --- | --- |
| `documents.py` | Validate uploads, extract lines with page, line, confidence and bounds | Guess a date, quantity or unit |
| `catalog.py` | Propose a product for an item name, or abstain | Override an explicit SKU or exact alias |
| `reconcile.py` | Apply date, unit, duplicate and review rules, then add signed integers | Import from the web or storage layers |
| `store.py` | Seal versions, chain the audit log, verify exports, erase cases | Compute or alter stock figures |
| `__main__.py` | Routes, size limits, loopback and origin gate, worker cap | Hold business rules |

### 5.2 Target for the partner pilot, planned M6

```mermaid
flowchart TB
  WEB[Merchant web app and surveyor review page] --> GW[API service: auth, tenancy, rate limits]
  GW --> CORE[Evidence engine: same documents, catalog and reconcile modules]
  GW --> Q[Job queue]
  Q --> W[Isolated extraction workers, no network]
  CORE --> PG[(PostgreSQL: cases, versions, audit, consent)]
  W --> OBJ[(Encrypted object store: source documents)]
  GW --> REG[Seal registry: public verify endpoint]
  GW --> OBS[Metrics and alerts without document content]
```

The engine modules move unchanged. Only the edges change: SQLite becomes PostgreSQL, blobs move to object storage, and extraction moves to sandboxed workers.

## 6. Data model

```mermaid
erDiagram
  CASES ||--o{ VERSIONS : has
  CASES ||--o{ AUDIT : logs
  VERSIONS }o--o{ BLOBS : "references by hash"
  CASES { text id PK
          text title
          text created_at
          text updated_at }
  VERSIONS { text case_id FK
             int number
             text created_at
             text actor
             json inputs
             json report
             text seal
             text previous_seal }
  BLOBS { text hash PK
          int size
          blob data }
  AUDIT { int seq PK
          text case_id
          text at
          text actor
          text action
          json detail
          text previous_hash
          text entry_hash }
```

- A version is immutable. A change in inputs creates the next version. Identical inputs return the existing version.
- `seal` is SHA-256 over canonical JSON of schema, case ID, version number, seal time, previous seal, inputs and report. Each version therefore commits to the one before it.
- Source bytes are stored once per content hash and shared across versions and cases.
- Audit entries are hash-chained across the whole vault and hold no document content.
- Planned additions: `shops`, `policies` and `consents` (M4, M6), `ledger_entries` (M3), `review_comments` (M5).

### 6.1 What the seal does and does not prove

The seal shows that a file is unchanged since a version was saved, and that the issuing vault has a record of it. It is an unkeyed hash, so anyone who edits a file can compute a new matching seal. Only the lookup in the issuing vault catches that case, which is why the verify answer separates "intact" from "registered". The seal says nothing about whether the source documents are genuine. A hosted registry (M5) lets a surveyor check registration without access to the merchant's device.

## 7. Interfaces

All local M1, M2, M3, M4 and M5 HTTP routes are built, verified and specified in [contracts](05_CONTRACTS.md). Remaining unbuilt routes belong to hosted multi-tenant deployment (M6):

| Milestone | Route | Purpose |
| --- | --- | --- |
| M6 | `POST /auth/paytm/callback` | Merchant OAuth / SSO session issuance and shop tenant binding |
| M6 | `POST /api/jobs/extract` | Asynchronous sandboxed extraction worker queue submission |
| M6 | `GET /public/verify/{seal}` | Hosted cross-device status-only seal registry endpoint |

## 8. Quality attributes as testable scenarios

| Attribute | Scenario | Status |
| --- | --- | --- |
| Correctness | Given the bundled sources, tea reconciles to 60 packs and every counted row carries a source line | Verified |
| Abstention | A low-confidence OCR line or an ambiguous name contributes zero until a person reviews it | Verified |
| Integrity | Changing any figure in a sealed export makes verification report that the file changed | Verified |
| Idempotency | Saving the same inputs twice creates one version | Verified |
| Erasure | Deleting a case removes its versions and any documents no other case uses | Verified |
| Performance | Cold and warm reconcile time per page on a mid-range laptop | Synthetic baseline measured by `scripts/eval_stockproof.py` (25 cases, two-pass OCR plus QR scan; warm median: CSV 2.0 ms, TXT 1.7 ms, PDF text 238.0 ms, image OCR 2671.3 ms, scanned PDF 3672.8 ms). Two-pass OCR roughly doubles image latency; `STOCKPROOF_OCR_PASSES=1` restores a single pass. Set real-file targets in P1 |
| Extraction quality | Row-level precision, recall, held rate and adverse error count per document type | Synthetic harness verified (`scripts/eval_stockproof.py`, 25 cases: 100.0% precision, 100.0% recall, 0 adverse errors, 100.0% kind accuracy). Real partner files open |
| Availability | Target for the hosted pilot | Not set. Decide in M6 with the pilot owner |

### 8.1 Architecture rules to enforce in tests

| Rule | Check | Status |
| --- | --- | --- |
| Engine does not depend on web or storage | Import test: `test_engine_does_not_import_web_or_storage` verifies `reconcile.py`, `catalog.py`, `documents.py`, `redact.py`, `readers.py` import neither `store`, `sqlite3`, nor `http` | Verified |
| A saved report is always server-computed | `test_http_save_open_verify_delete` posts a forged report field and the vault ignores it | Verified |
| Every mutating or data-returning case route sits behind the loopback gate | Same test sends a foreign origin to list, delete and verify | Verified |
| No document content in the audit log | `test_delete_erases_documents_unless_another_case_uses_them` scans audit rows | Verified |

## 9. Security, privacy and regulatory route

| Area | Today | Before any real merchant data |
| --- | --- | --- |
| Access | Loopback only, single user, origin and host checked | Paytm merchant login, per-shop tenancy, surveyor links scoped to one case |
| Storage | SQLite file on the device, unencrypted, secure delete on | Encryption at rest, India-region storage, key management |
| Parsing | In-process with size, page and pixel limits | Sandboxed workers without network, malicious-file test set |
| Consent | Synthetic data only | Recorded consent per purpose, notice in the merchant's language, withdrawal path |
| Erasure | Delete removes case, versions and unshared documents | Retention schedule, erasure across backups, erasure receipts |
| AI data use | All inference on device, no third-party model | If a hosted model is ever used: explicit consent, processor contract, no training on merchant data |

Regulatory route, to be confirmed by Paytm compliance before the pilot:

- **Distribution and claims assistance** run through Paytm Insurance Broking under its IRDAI broking licence. StockProof prepares evidence. It does not assess loss.
- **Loss assessment** stays with the insurer and the licensed surveyor. The packet labels itself as evidence for review and carries no claim amount.
- **Cover check** (M4) must be worded as a prompt to review the sum insured with the broker. Whether it counts as advice needs a compliance ruling.
- **Personal data** in invoices and registers falls under the DPDP Act: consent, purpose limits, erasure and breach duties apply once real data is used.

## 10. Test and release strategy

| Level | What runs | Count today |
| --- | --- | --- |
| Unit | Parser, two-pass OCR agreement with content-addressed caching, GST e-invoice QR decode and RS256 check, ReDoS/filename/CSV/bundle/header/connection-cap security hardening, salvage and damage split validation, billing/POS CSV adapter, Tally/GST dates, GST HSN/SAC and retail rate tables, Devanagari numerals/size tokens, extended packaged base units and FMCG unit abbreviations, matcher, reconciliation, readiness checklist, vault, atomic backup, version diff, ZIP bundles, ledger with idempotent duplicate guard, shop catalog updates, cover check with conflicting-invoice exclusion, broker summary, surveyor review, DPDP consent, expanded GSTIN/IFSC/UPI/account/PII redaction, alias memory, multi-page PDF, CLI reconcile/verify/audit/backup, security and concurrency tests | 149 project tests pass |
| HTTP | Real server on an ephemeral port, including origin gate, case vault, diff, ZIP bundles, vault health, DPDP consents, shop ledger, alias memory, cover check, broker summary, surveyor shares, seal registry, kind detection and 404/400 paths | Included above |
| Browser | Playwright desktop (with auto-dated New case upload and Catalog CSV import/export), vault (with diff and ZIP bundle), ledger/broker/cover-check, surveyor review (with ZIP bundle, DPDP withdrawal and printable packet) and mobile flows on the real page | `scripts/verify_stockproof_browser.py` passes |
| Evaluation | Labelled synthetic extraction set (including GST HSN/SAC tables, Devanagari numerals, Indian FMCG abbreviations, billing/POS/Tally CSV aliases, 2-page mixed PDF and Indian GST invoice layouts) with precision, recall, held rate, kind accuracy and warm timing | `scripts/eval_stockproof.py` passes (21 cases) |
| Security | Path traversal, ReDoS/500-char lines, bidi/non-Latin-1 filenames, ZIP bombs/duplicate entries/forged comments, JWT alg confusion/recursion/weak keys, server-side PII redaction + raw withholding on masked shares, CSV formula prefixes, 64-connection/worker caps, bounded/atomic CLI I/O and 8-thread concurrent vault writes | Verified in `tests/test_stockproof_security.py`, `tests/test_stockproof_readers.py` and `tests/test_stockproof_stress.py`; expand for hosted M6 |

Release stages: synthetic demo (now), masked historical files with one broker cohort, then a limited live pilot. Each stage has a stop condition in the PRD.

## 11. Roadmap

| Milestone | Scope | Exit evidence | Depends on |
| --- | --- | --- | --- |
| M1 Case vault | Saved cases, sealed versions, audit chain, verification, erasure | Done. SP-T11 to SP-T13 verified | None |
| M2 Extraction quality | Labelled synthetic evaluation set, Extractor interface, content-based kind detection, per-format precision/held-rate/latency reporting | Synthetic harness done (SP-T15). Real partner documents and Devanagari OCR remain open | Partner sample documents for real-world calibration |
| M3 Stock ledger | Running position per shop, record-gap calendar, readiness score, direct Claim Pack handoff | Built locally and verified (SP-T16). Paytm POS ingestion remains partner-gated | M1, M2 |
| M4 Cover check | Documented invoice unit cost capture, stock value at cost with source trace, sum insured comparison | Built locally and verified (SP-T16). Compliance approval of merchant wording remains open | M3, compliance ruling |
| M5 Surveyor review | Expiring read-only links, per-line accept or query, version-scoped downloads, status-only seal registry | Built locally and verified (SP-T17). Hosted cross-device registry needs hosting decision | M1, hosting decision for remote access |
| M6 Platform hardening | Login, tenancy, PostgreSQL, object storage, sandboxed workers, consent ledger, monitoring | Security review passed | Hosting and identity partner |
| M7 Pilot | 45-day test defined in PRD section 8.2 | Go, pivot or stop decision | M2, M5, M6, sponsor |

For the hackathon on 19 December 2026, M1 is in the demo. M2 is the most valuable next step because it strengthens the AI claim with measured numbers.

## 12. Architecture decisions

| ID | Decision | Rejected options | Reverse if |
| --- | --- | --- | --- |
| ADR-1 | SQLite in the standard library for the local vault | PostgreSQL now: needs a service the demo laptop may not have. Files on disk: no transactions | More than one writer process is needed |
| ADR-2 | Unkeyed SHA-256 seal plus vault lookup | HMAC with a local key: the key sits beside the data, so it adds little. Digital signature: needs key custody that belongs in the hosted stage | A hosted registry exists. Then sign with a managed key |
| ADR-3 | Server recomputes the report on every save | Accept the browser's report: lets a modified client store false figures | Never |
| ADR-4 | Keep inference on device | Hosted vision model for extraction: better on odd layouts, but sends merchant papers to a third party before consent tooling exists | Consent, contract and measured accuracy gain are all in place |
| ADR-5 | Modular monolith through the pilot | Microservices: no team or load to justify them | A module needs independent scaling, most likely extraction |
| ADR-6 | No new runtime dependency for M1 | Web framework and ORM: more surface to secure for a loopback tool | M6, when auth and tenancy make a framework worth its cost |

## 13. Organisational risks

| Risk | Trigger | First move within 48 hours | Reverse condition |
| --- | --- | --- | --- |
| No broker or insurer sponsor | No named claims owner two weeks after the hackathon | Offer the masked historical test, which needs no live integration | A sponsor signs the pilot scope |
| Compliance treats the cover check as advice | Compliance review of M4 wording | Ship M4 as a broker-facing signal only, with no merchant-facing number | Written approval of merchant wording |
| Surveyors do not accept the packet | Two or more surveyors reject it in the historical test | Rebuild the packet around their checklist before any more features | Packet accepted on re-test |
| Real records are too thin | Most sampled shops lack an opening count or item-level sales | Narrow the target to shops with a billing app or Paytm point of sale | Record quality data shows otherwise |
| Team of three is stretched across demo and build | Demo polish slips in the last week | Freeze features after M1 and spend the time on the pitch and the labelled set | After 19 December |

## 14. Decision record

| Item | State on 10 December 2026 |
| --- | --- |
| Product | StockProof, claim-ready stock evidence for insured small shops |
| Theme | Insurance: insurance for the merchant's business |
| User | Owner of an insured packaged-goods shop, plus the surveyor who reviews the claim |
| Decisions | Three-stage product on one engine. Local vault with sealed versions. Inference stays on device. Modular monolith. |
| Built | Three local stages + surveyor review on one engine: Stock ledger (M3), Cover check at documented invoice cost (M4), Claim pack with sealed case vault (M1), local Surveyor review links and status-only seal registry (M5), plus synthetic M2 extraction harness and content-based kind detection |
| Open | Team member names in pitch (before 15 December), pilot sponsor, compliance ruling on merchant cover-check wording, real sample documents and Devanagari OCR calibration, hosted M6 deployment |
| Next | Register team names in `submission/stockproof-pitch.html`, complete personal Paytm submission steps in `submission/event-brief.md`, and prepare panel Q&A / real-document pilot intake |
