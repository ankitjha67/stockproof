# StockProof implementation contracts

## Input and output

The active application entry is `python -m stockproof`. It binds IPv4 loopback, defaults to port 8780 and supports `--port 0` for an ephemeral port. The URL is printed after binding. Offline CLI subcommands are `python -m stockproof reconcile --catalog PATH --start DATE --end DATE --file [kind:]PATH... [--overrides PATH] [--gstr2b PATH] [--attested] [--save-title TITLE] [--out-bundle PATH] [--out-csv PATH] [--database PATH] [--json]` (exit 0 reconciled, 2 provisional, 1 error), `python -m stockproof verify <export.json|bundle.zip> [--database PATH] [--json]` (exit 0 registered, 2 intact/unregistered, 1 tampered/error; for `.zip` bundles also checks every file in `originals/` and optional `gstr2b/` against its sealed SHA-256), `python -m stockproof audit [--database PATH] [--json]` (exit 0 intact, 1 failed), and `python -m stockproof backup <dest.sqlite3> [--database PATH] [--json]` (exit 0 verified backup written, 1 error).

`POST /api/reconcile` takes `files`, `start`, `end`, `catalog`, `coverage_attested`, optional `overrides`, optional `salvage` (`{sku: {damaged, salvageable, undamaged, note}}` where integer splits must add up to each SKU's supported non-negative closing balance), and optional `gstr2b` (`{name, content}` base64 UTF-8 CSV or XLSX purchase register up to 6 MB / 2,000 rows). Each file has `name`, selected `kind`, and base64 `content`. Dates are calendar dates (ISO, DD/MM/YYYY or DD-MM-YYYY, including Devanagari numerals `०-९` normalized via `normalize_indic_digits` while preserving raw source text). Units accept catalog base units and standard Indian FMCG abbreviations (`pkt`/`pkts`, `btl`/`btls`, `nos`/`no`, `ctn`/`ctns`, `bx`). The catalog is UTF-8 CSV text. The server validates the local `Host` and optional `Origin`, request size, up to eight source files, up to 250 manual matches, and up to 200 salvage splits.

`POST /api/detect-kind` takes `name`, base64 `content`, and optional `allow_ocr` (boolean, default `false`). It inspects CSV `movement`, `document_id` and `date` (supporting documented billing/POS/Tally header aliases via `normalize_csv_headers` while rejecting duplicate canonical headers), text/PDF titles and `Date:` headers (and OCR page 1 when `allow_ocr` is true), falling back to filename hints. It returns `{kind, method, detail, document_date}` where `method` is `content`, `filename`, or `unknown` and `document_date` is the latest valid ISO date found in content or `null`. CSV invoices may include an optional `unit_cost` (or `rate`/`unit_price`/`price`) column (positive INR cost per retail base unit) used by cover check valuation.

`kind` is `opening`, `invoice`, `sale`, or `return`. A counted opening is valid only on the start date. Sales and physically returned goods are outward movements. `overrides` is keyed by row ID `source SHA-256:page:line` and contains `sku` and `note`. It applies to an abstention or an AI catalog suggestion. The same request without the decision recalculates the original assignment. Decisions change the catalog assignment while source date, quantity and units stay attached to the original row.

The report schema version is `1`. `stock[*].balance` is an integer or `null` when a usable opening count is absent or conflicting. `stock[*].net` is signed movement without opening. `stock[*].evidence[*].contribution` is a signed integer. `stock[*].sales` and `stock[*].returns` are positive breakdown values. `checklist` lists deterministic, ordered surveyor-readiness actions (`{code, severity, count, title, detail}`) summarizing concrete blockers or `ready`. The document/row status must remain visible next to the stock calculation. Report status is `reconciled` or `provisional`.

Evidence may include an `ai_suggestion` object with `sku` and `similarity`, or `null`. The suggestion describes the original model output even if a review changes the effective `sku`. Review items created when a decision cannot pass quantity validation include the active `review_note`, allowing undo. The browser resolves original downloads against `documents` in upload order using filename and hash. Print-ready HTML is generated client-side by `packet.js` from the accepted report snapshot. It embeds excerpts and checksums. The original file action is a separate download.

## Case vault

`python -m stockproof --database PATH` selects the SQLite vault file. The default is `.runtime/stockproof.sqlite3` in the workspace. A server started without a vault answers case routes with `400` and a storage-disabled message.

`POST /api/cases` takes the reconcile request plus `title` (1 to 120 characters, no control characters) and optional `case_id` (32 lowercase hex characters). Any `report` field in the request is ignored. The response is `{"saved": export, "created": bool}`. `created` is `false` when inputs and report equal the latest version, in which case only the title may change.

An evidence export is the report object with one extra key, `seal`:

| Field | Meaning |
| --- | --- |
| `schema` | Seal schema, currently `1` |
| `case_id`, `title`, `version` | Case identity and version number from 1. The title is not part of the sealed bytes |
| `sealed_at`, `sealed_by` | UTC time to the second and the actor, `local-owner` in this build |
| `seal`, `previous_seal` | 64 lowercase hex characters. `previous_seal` is `null` for version 1 |
| `inputs` | `start`, `end`, `coverage_attested`, `catalog`, `overrides`, optional `salvage`, optional `gstr2b` (`name`, `hash`, `size`), and `files` as `name`, `kind`, `hash`, `size` in upload order |

`seal = SHA-256(canonical({schema, case_id, version, sealed_at, previous_seal, inputs, report}))` where `report` is the export without the `seal` key. Canonical JSON sorts keys, uses `,` and `:` separators, escapes non-ASCII, and writes a float with no fractional part as an integer.

`POST /api/verify` takes an export of up to 4 MB and returns `intact` (contents match the seal), `registered` (intact and this vault holds that case, version and seal), `verdict`, `case_id`, `version`, `seal` and `computed_seal`. A body without a well-formed seal block returns `400`. `POST /api/verify-bundle` takes `{content: base64_zip}` (up to 18 MB) and verifies both `evidence.json` and every original file inside `originals/` against its sealed SHA-256 hash (rejecting archives >26 MB uncompressed or containing `..` / absolute paths). `POST /api/import-bundle` takes `{content: base64_zip}`, runs `verify_bundle` first (returning `400` if tampered or invalid), and unpacks `title`, `start`, `end`, `coverage_attested`, `catalog`, `overrides`, base64 `files`, `verification` and optional `surveyor_comments` for direct restoration into the workspace.

`GET /api/cases/{id}` returns `latest` (an export), `files` (`name`, `kind`, base64 `content` in upload order), `history` (`version`, `sealed_at`, `seal`, `status`), `audit` (`seq`, `at`, `actor`, `action`, `detail`, `entry_hash`), `shares`, `consents`, and `comments` (surveyor line-level `review_comments` across shares with `version` and `share_label`; audit entries remain strictly content-free). Audit actions include `case_created`, `version_sealed`, `case_deleted`, `share_created`, `share_revoked`, `review_comment_added`, `consent_granted`, and `consent_withdrawn`. Every case route and `/api/verify` enforces the same local `Host` and `Origin` check as `/api/reconcile`.

## Stock ledger and cover check

The local vault also stores up to 10 shops (`shops`) and up to 500 ledger entries per shop (`ledger_entries`), sharing content-addressed source bytes in `blobs`. All shop routes enforce the same local `Host` and `Origin` gate.

- `GET /api/ledger-demo`: returns the synthetic 3-week shop catalog, weekly file links with document dates, `sum_insured`, `policy_number` and `as_of`.
- `GET /api/shops` / `POST /api/shops`: lists shops or creates one with `name` (1-120 chars), validated `catalog` CSV, optional non-negative integer `sum_insured` and optional `policy_number` (up to 64 chars).
- `GET /api/shops/{id}` / `POST /api/shops/{id}` / `DELETE /api/shops/{id}`: reads shop metadata, weekly coverage and document list; updates `sum_insured`, `policy_number`, and/or validated `catalog` CSV (refusing to drop any SKU still referenced by remembered `shop_aliases`); or deletes the shop, its ledger entries and unreferenced blobs.
- `GET /api/shops/{id}/documents` / `POST /api/shops/{id}/documents` / `DELETE /api/shops/{id}/documents/{entry_id}`: lists, adds (`name`, `kind`, base64 `content`, `date`), or deletes individual ledger documents. Re-uploading identical file bytes under the same `kind` is idempotent (`duplicate: true`, no second entry written); re-uploading identical bytes under a conflicting `kind` returns `400`.
- `GET /api/shops/{id}/aliases` / `POST /api/shops/{id}/aliases` / `DELETE /api/shops/{id}/aliases/{alias_id}`: lists, remembers (`alias`, `sku`, `note`), or deletes per-shop shorthand aliases (up to 200 per shop, rejecting conflicts with another SKU). Effective shop catalogs automatically merge remembered aliases across `position`, `cover-check` and `claim-inputs`.
- `GET /api/shops/{id}/position?as_of=YYYY-MM-DD&start=YYYY-MM-DD`: replays all ledger documents dated on or before `as_of` through `reconcile`, returning `stock`, `status`, `counted_rows`, `review`, `checklist`, `gaps` (ISO weeks with no documents before `as_of`), and `readiness` (`covered_weeks`, `total_weeks`, `score`).
- `GET /api/shops/{id}/cover-check?as_of=YYYY-MM-DD`: requires a positive `sum_insured`. Values each SKU with a supported non-negative `balance` using the latest documented invoice `unit_cost` on or before `as_of` (excluding any conflicting duplicate invoice copies sharing issuer and document ID across distinct file hashes), returning `stock_value`, `gap`, `adequacy` (`adequate`, `partial`, `underinsured`, or `unknown`), `valued_skus`, `unvalued_skus`, per-item `cost_source` trace (`document_id`, `file`, `date`, `line`, `unit_cost`), and a non-advice broker review `notice`.
- `GET /api/shops/{id}/claim-inputs?as_of=YYYY-MM-DD`: returns `name`, `catalog`, `start`, `end`, and base64 `files` up to `as_of` for loading directly into the Claim Pack workspace.
- `GET /api/broker/summary`: aggregates all registered shops' claim-readiness scores, gap weeks, documented stock values, sum insured and cover adequacy signals for broker operations.

## Surveyor review and seal registry (M5)

The vault stores expiring read-only review links (`shares`, up to 20 active per case, 1 to 720 hours expiry) and per-line surveyor decisions (`review_comments`, up to 200 per share).

- `GET /verify/{seal}`: validates a 64-char lowercase hex SHA-256 seal and returns status-only JSON `{registered, seal, version, sealed_at, status}` with zero case title or document content.
- `GET /api/vault/health`: runs `Vault.integrity_check()`, verifying the audit hash chain, every case version's seal and `previous_seal` chain, and every stored blob's SHA-256 checksum and referential existence.
- `GET /api/vault/backup`: creates an atomic SQLite snapshot via `sqlite3.Connection.backup()`, verifies it with `integrity_check()`, and streams the `.sqlite3` download with `X-StockProof-SHA256` behind the loopback/Origin gate.
- `GET /api/cases/{id}/diff?from=A&to=B`: compares two immutable sealed versions of a case, returning `directly_chained`, `status`, `coverage_attested`, `dates`, `files`, `overrides`, `stock_changes` (`delta_balance`) and `review_counts`.
- `GET /api/cases/{id}/bundle?version=N` and `GET /api/shares/{token}/bundle`: download a deterministic ZIP archive containing `evidence.json`, formula-safe `stock-schedule.csv`, byte-identical `originals/*`, `SHA256SUMS.txt`, `README-VERIFY.txt`, and (for shares) `surveyor-review.json`.
- `POST /api/cases/{id}/shares`: creates an expiring read-only link pinned to `version` (default latest) with `expires_hours` (default 72), optional `label` (up to 80 chars), `consent_confirmed` (default `true`; `false` returns `400`), and optional `redact_pii` (boolean, default `false`). Records an active `claim_evidence_share` DPDP consent (`dpdp-v1`) if none exists.
- `GET /api/cases/{id}/shares`: lists shares for a case with `state` (`active`, `expired`, `revoked`), `redact_pii`, `accepted_count` and `queried_count`.
- `DELETE /api/cases/{id}/shares/{token}`: revokes a share immediately.
- `GET/POST/DELETE /api/cases/{id}/consents`: lists, records (`purpose` in `claim_evidence_share`, `cover_check_signal`, `ledger_retention`), or withdraws (`/{consent_id}`) DPDP consent. Withdrawing `claim_evidence_share` consent atomically revokes all active surveyor shares on that case in the same transaction.
- `GET /share/{token}`: serves the read-only Surveyor Review workspace (`surveyor.html` + `surveyor.js` + `packet.js`), displaying seal status, **Surveyor readiness checklist** (`#surveyor-checklist`), balances, evidence, source inspection with OCR highlights, and per-line accept/query controls.
- `GET /api/shares/{token}`: returns `{share, export, redacted_excerpts, comments}` for an active share, or `404` if unknown, expired or revoked. When `share.redact_pii` is true, the server runs `redact_export` on `export` itself (masking evidence, review, excluded rows, issuers, document IDs, review notes, overrides and e-invoice fields, setting `export.redacted = true`) so no raw PII leaves the server, while `GET /verify/{seal}` still confirms the original sealed version.
- `GET /api/shares/{token}/files/{hash}`: streams original file bytes strictly if `hash` belongs to the pinned version's `inputs.files` (with RFC 5987 UTF-8 `Content-Disposition`), or returns `400` on PII-masked links because raw originals cannot be safely redacted.
- `GET /api/shares/{token}/bundle`: returns `400` on PII-masked links (since bundles carry unmasked originals).
- `POST /api/shares/{token}/comments`: records `{row_id, decision, reviewer, comment}` where `decision` is `accepted` or `queried` (comment of 4-400 chars required for `queried`) and `row_id` must exist in that pinned version's evidence, review items or `"report"`. Audit logs record only decision and hashed row ID, never comment prose.

## Validation invariants

- Never substitute a pack factor from another document. A source quantity must have a real unit compatible with the catalog.
- A model score can identify a candidate SKU. It cannot set the date, invent a quantity, decide coverage or determine a claim amount.
- A same-byte file is counted at most once. Conflicting copies and cross-type assignments are held.
- Every counted source has its hash, document ID, one-based page and line, method and raw snippet. `bounds` and `image_size`, if present, are pixel coordinates and canvas dimensions on the OCR input after orientation and resizing. OCR lines carry a `reader` trace (`RapidOCR two passes agree`, `RapidOCR two passes disagree`, `RapidOCR, second pass found no matching line`, `RapidOCR enhanced pass only` or `RapidOCR single pass`). A `disagree` line is always held.
- `documents[*].einvoice` is `null` or `{status, irn, doc_no, doc_date, seller_gstin, item_count, total_value, signature_checked, mismatches}` where `status` is `signature_verified`, `payload_matched` (no key supplied), `mismatch` or `signature_invalid`. The last two hold every row of that document. The IRP public key is read only from the file named by `STOCKPROOF_IRP_PUBLIC_KEY`. No government key ships with StockProof.
- Manual reasons and review status appear in the export. When a user's inputs change, the old report is not exportable.
- Unknown sources, currency credits and bad dates never silently become inventory movements.
- A stored report is always computed by the server from the stored inputs. A version is never updated after it is written.
- The audit log holds identifiers, times, version numbers, seals and status only. Deleting a case or shop removes only blobs referenced by neither remaining versions nor remaining ledger entries.
- Cover check never substitutes net movement for a missing opening balance and never fabricates a unit cost when invoice cost is absent.
- Engine modules (`documents.py`, `catalog.py`, `reconcile.py`, `redact.py`, `readers.py`, `gstr2b.py`) never import `store`, `sqlite3`, or `http`.
