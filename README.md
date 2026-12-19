# StockProof

StockProof creates a traceable stock reconciliation for a small shop preparing evidence after an incident. It reads purchase invoices, sales records, supplier return slips and an opening count. The application links every counted movement to its source and keeps unresolved records in review.

## Screenshots (Android - OnePlus 9)

| Home | Claim Pack | Saved Vault | History & RAG | Menu |
|------|------------|-------------|---------------|------|
| ![Home](screenshots/01-overview.png) | ![Claim](screenshots/02-claim-pack.png) | ![Vault](screenshots/03-saved-vault.png) | ![History](screenshots/04-history.png) | ![Menu](screenshots/05-menu.png) |

## Run StockProof

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-stockproof.txt
.\.venv\Scripts\python.exe -m stockproof
```

Open [StockProof](http://127.0.0.1:8780/). Use **Load sample case** for the synthetic mixed-document example, or **New case** for your own test files. No API key or hosted model is required. Installation needs internet access for the Python packages and their bundled OCR models.

### Supported document inputs

- CSV records use `document_id,issuer,date,item,quantity,unit` (plus documented Indian billing/POS/Tally header aliases such as `invoice_no`/`bill_no`/`voucher_no`, `supplier`/`party_name`/`store`, `bill_date`/`txn_date`, `product_name`/`particulars`, `qty`, `uom`, `pack_size`, `rate`). Optional columns are `sku`, `units_per_pack`, `movement` and `unit_cost` (INR cost per retail base unit on purchase invoices for cover check valuation). A return CSV row needs `movement=supplier_return`. Each file represents one issuer and document ID. Sales rows in a file may span several dates.
- TXT, selectable PDF, and readable English scans or photos use document ID, issuer and date labels followed by an item, quantity and unit table. Columns can be pipe-delimited, tab-separated or aligned with whitespace. A carton, case or box row needs the retail units per pack. A return slip must identify a physical supplier return.
- The catalog uses `sku,name,base_unit,aliases`. The alias separator is `|`. Whole packaged base units are `pack`, `bottle`, `bag`, `piece`, `pouch`, `jar`, `tin`, `tube`, and `sachet`. Dates accept `YYYY-MM-DD`, Indian `DD/MM/YYYY` / `DD-MM-YYYY` / `DD.MM.YYYY`, and Tally `DD-Mon-YYYY` / `DD Month YYYY` (including Devanagari digits). The cutoff includes the full date.
- An opening count on the start date is necessary for a supported closing balance. Without it the report shows net movement. The application supports one store and does not calculate an insured loss or payout.

The sample's tea balance is 60 packs. The supplier invoice adds 120, the sales export deducts 36, and OCR of the return slip deducts 24. The later sale stays in the **Outside period** list. The unfamiliar `JH-BDL` label stays in review until a mapping and reason are supplied.

### Review and share evidence

- Expand a counted or held row and choose **Inspect source** to see its excerpt and file checksum. PNG and JPEG sources can be previewed there, and **Download original** saves the exact file used in the report.
- Use **Review AI match** to confirm or change a suggested product with a written reason. **Undo review** recalculates the case from the original matching rules.
- **Export evidence** saves JSON. **Export CSV** saves a spreadsheet-safe stock schedule and **Evidence lines CSV** exports every counted source line with document ID, excerpt and SHA-256 (with formula-injection protection). **Print-ready packet** downloads a standalone HTML report with balances, original excerpts, review items, cutoff exclusions, and a source checksum register. Open the HTML in a browser to print or save as PDF. Keep the original files with the packet.

### Save, reopen and verify a case

- Give the case a title and choose **Save sealed version** after reconciling. StockProof recalculates the report and stores it with the original documents in a SQLite vault at `.runtime/stockproof.sqlite3`. Use `--database PATH` to choose another file.
- Each save with changed inputs adds a numbered version whose SHA-256 seal covers the inputs, the report and the previous seal. Saving unchanged inputs adds nothing.
- **Saved cases** lists every case. **Open** restores documents, dates, catalog and review decisions and shows the version history. **Delete** erases the case, its versions and any stored documents no other case uses.
- **Export evidence** for a saved version includes its seal. **Check an exported evidence file** reports whether a JSON export is unchanged and on record, unchanged but unknown to this vault, or changed. A seal does not show that a source document is genuine. The vault file is not encrypted, so use synthetic data only.
- From an open saved case, use **Create surveyor link** to issue an expiring, revocable read-only review page (`/share/{token}`) pinned to that sealed version. The surveyor page checks `GET /verify/{seal}` (status-only registry lookup), offers version-scoped original downloads, records per-line **Accept** or **Query** notes, and exports both review JSON and a print-ready HTML packet including those notes.
- Offline CLI tools: run `.\.venv\Scripts\python.exe -m stockproof reconcile --catalog cat.csv --start 2026-11-01 --end 2026-11-16 --file opening:open.csv --file inv.pdf [--overrides overrides.json] [--attested] [--save-title "Case"] [--out-bundle out.zip] [--out-csv schedule.csv]` for scriptable batch reconciliation (exit 0 reconciled, 2 provisional, 1 error), `.\.venv\Scripts\python.exe -m stockproof verify path\to\export.json` (or `bundle.zip`, checking every file inside `originals/` against its sealed SHA-256), `.\.venv\Scripts\python.exe -m stockproof audit` to verify every version seal chain, blob checksum and audit chain, or `.\.venv\Scripts\python.exe -m stockproof backup path\to\backup.sqlite3` to write an atomic, integrity-verified SQLite snapshot. From **Saved cases**, compare consecutive sealed versions (**Compare v1 to v2**), download a verified **Backup vault (.sqlite3)** snapshot, or download a self-contained **Bundle (.zip)** with `evidence.json`, originals and `SHA256SUMS.txt`.

### Stock ledger and cover check

- Open the **Stock ledger** section to register a shop (or choose **Load demo shop** for the 3-week synthetic Verma General Store ledger), upload dated weekly documents, remember recurring shorthand item aliases once per shop, and inspect **Position** as of any date with week-gap detection and record readiness.
- Choose **Cover check** to compare supported stock valued at documented invoice `unit_cost` (traced to invoice ID, date and line) against the shop's sum insured, **Broker overview** to inspect claim-readiness and underinsurance across all registered shops, or **Open in claim pack** to load a shop's ledger files directly into the Claim Pack reconciliation workspace.

### Verify and regenerate

```powershell
.\.venv\Scripts\python.exe -m pip install pytest ruff playwright
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check stockproof tests scripts
.\.venv\Scripts\python.exe scripts\check_stockproof.py
.\.venv\Scripts\python.exe scripts\eval_stockproof.py
node --check stockproof/web/app.js; node --check stockproof/web/packet.js; node --check stockproof/web/dashboard.js; node --check stockproof/web/surveyor.js
```

Chromium and FFmpeg are needed to rebuild the presentation materials. The script `scripts/verify_stockproof_browser.py` runs the browser checks and accepts `--artifacts` to render the pitch PDF and record the captioned MP4. Set `PLAYWRIGHT_BROWSERS_PATH` if Chromium is installed in a custom location.

### Project and submission files

- [Living product requirements](vault/00_PRD.md), [product and system architecture](vault/04_ARCHITECTURE.md), [engineering context](vault/01_CONTEXT.md), [verification tasks](vault/02_TASKS.md), and [current handoff](vault/03_HANDOFF.md)
- [StockProof startup protocol adapted from Continuum](vault/STOCKPROOF_STARTUP.md)
- [Hackathon rules and dates](submission/event-brief.md), [editable pitch](submission/stockproof-pitch.html), and [panel case study](submission/stockproof-case-study.md)
- [One-page pitch PDF](output/pdf/stockproof-one-page-pitch.pdf) and [captioned demo](output/stockproof-demo.mp4)

## Countercheck reference prototype

Countercheck helps a cashier triage a UPI payment exception while a customer is still at the counter. Type what happened in English, Hindi, or Hinglish. A local text classifier identifies the issue, then the merchant ledger supplies the payment status. The cashier can record the result or queue it for review.

### Run Countercheck

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open [Countercheck](http://127.0.0.1:8765). The app runs on loopback and works offline after installing dependencies. Use `python app.py --port 8766 --database .runtime/alternate.sqlite3` for a separate demo session. The ledger and customer examples are synthetic. Use the sample data only.

| Demo case | Expected result |
| --- | --- |
| Silent Soundbox | Confirms a received payment using an exact reference. A second entry has the same amount. |
| Debited, pending | Reads a Hindi report and queues a pending ledger entry. |
| Possible duplicate | Shows two successful entries and queues them for review against the bill. |
| Ambiguous match | Shows the same-amount candidates and asks for the original reference. |

## How it works

1. A character and word TF-IDF classifier with logistic regression assigns the report to a supported issue. It learns from 85 labeled examples. Unsupported or low-margin reports go to manual review.
2. A deterministic extractor reads an amount, local time, and explicitly labeled 12-digit UPI references. Amount and time can suggest candidates. Confirming receipt requires an exact reference and a successful merchant ledger entry without conflicting supplied details.
3. SQLite stores the case ID, amount, issue, outcome, and review state. Repeating the same report is idempotent. Free text and UPI references are transient. The local queue is reviewable from the app.

The demo tests one merchant ledger, typed input, and four supported issue classes. A production pilot would need authorized transaction access, a labeled consented evaluation set, multilingual quality checks, and support integration. The prototype does not process payments, publish data, or open external disputes.

### Verify Countercheck

```powershell
python -m unittest discover -s tests -v
```

The tests cover the live demo data, held-out synthetic phrases, Indic numerals, conflicting evidence, candidate-only matches, idempotent storage, and behavior when language classification abstains.

### Archived Countercheck materials

- [Registration, deadlines and rules](submission/event-brief.md)
- [Editable one-page pitch](submission/pitch.html)
- [Case study and demo walkthrough](submission/case-study.md)

The five requested GitHub checkouts are in `references/`, outside the prototype's dependencies. Project-local Codex skills are in `.agents/skills`, and the selected Claude Code subagents are in `.claude/agents`.
