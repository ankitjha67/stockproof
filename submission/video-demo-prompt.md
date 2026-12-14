# StockProof video demo prompt

Use this prompt with an LLM-powered video creation tool (Veo, Sora, Runway, or similar) or as a script for screen recording with voiceover.

---

## Prompt

Create a 60-second product demo video for StockProof, a stock reconstruction tool built for the Paytm Build for India AI Hackathon (Insurance theme). The app runs locally in a browser at 127.0.0.1:8780 with a dark-first design (deep navy background #0A0E1A, blue gradient hero, card-based layout, Inter font).

### Scene 1: Problem statement (0-10s)
Show a small Indian kirana shop after a flood. Text overlay: "After a flood, the surveyor asks: what stock was here?" Cut to a messy stack of invoices, sales slips and return receipts on a desk. Text: "Rebuilding stock from paper takes days. The result is an untraceable spreadsheet."

### Scene 2: StockProof hero (10-15s)
Show the StockProof web app landing screen. The dark gradient hero reads "Stock reconciliation" with the tagline "Rebuild stock as of a selected date from purchase, sales and supplier return records." Highlight the "Load sample case" button being clicked.

### Scene 3: Document upload and AI processing (15-25s)
Show 4 files being uploaded: opening-count.csv, supplier-invoice.pdf, sales-register.csv, supplier-return.png. The app reads each file: highlight the OCR bounding boxes appearing on the scanned return slip image, showing AI reading handwritten text. Show the content-based kind detection auto-selecting document types and dates. Text overlay: "On-device AI reads photos, PDFs and CSVs. Uncertain lines abstain for human review."

### Scene 4: Reconciliation results (25-35s)
Show the quantity evidence panel: Tea 250g with balance 60 packs. Zoom into the evidence equation: Opening 0 + Invoice 120 - Sale 36 - Return 24 = 60 supported packs. Show the readiness checklist going from blocker to "Ready". Show the "Show your work" formula disclosure expanding. Text: "Every quantity traced to its source. No black-box totals."

### Scene 5: Stock Ledger and Cover Check (35-45s)
Switch to the Stock Ledger tab showing "Verma General Store" with weekly document uploads, position view with per-SKU evidence drill-down. Click "Cover check" tab showing sum insured vs stock value with adequacy status. Show the GSTR-2B coverage panel flagging an unuploaded invoice. Text: "Weekly ledger builds evidence before an incident. Cover check catches underinsurance early."

### Scene 6: Sealed vault and surveyor review (45-55s)
Click "Save sealed version". Show the saved cases panel with version history and hash-chained audit trail. Click "Share with surveyor" to generate an expiring review link. Show the surveyor view with accept/query controls, source inspection modal with OCR highlights, and the printable evidence packet. Show "Download verified ZIP bundle". Text: "Sealed, versioned, verifiable. The surveyor reviews without touching the merchant's data."

### Scene 7: Closing (55-60s)
StockProof logo on dark background. Text: "StockProof - Claim-ready from day one. 153 tests. 25 labelled cases. 100% precision. Zero adverse errors." Below: "Built for Paytm Build for India AI Hackathon / Insurance theme" and the GitHub link github.com/ankitjha67/stockproof.

---

## Technical details for accuracy

- App URL: http://127.0.0.1:8780
- Design: dark navy (#0A0E1A), gradient hero (#1A237E to #0D47A1), card surfaces (#161B2E), accent blue (#42A5F5)
- Sample data: "Synthetic shop flood example" with Tea 250g (60 packs), Broom (8 pieces), Second product (43 packs)
- Stock Ledger demo shop: "Verma General Store", policy PIB-2026-VGS-001, sum insured 2,50,000 INR
- Key stats: 153 pytest tests, 25 eval cases, 100% precision, 100% recall, 0 adverse false counts
- Three stages: Stock Ledger (M3), Cover Check (M4), Claim Pack (M1)
- Features to show: OCR bounding boxes, content-based kind detection, GSTR-2B cross-check, e-invoice QR verification, sealed vault with hash-chained audit trail, expiring surveyor links, ZIP evidence bundles, DPDP consent with PII masking, CSV exports, offline CLI

## For screen recording

If recording the actual app instead of generating video:

1. Start the server: `python -m stockproof --port 8780`
2. Open http://127.0.0.1:8780 in a browser
3. Click "Load sample case" to populate the demo
4. Walk through: documents panel, evidence panel (expand formulas), source inspection (click a file to see OCR highlights), review a suggestion, run cover check
5. Save a sealed version, open the vault audit trail, share with surveyor
6. Switch to Stock Ledger tab, load demo shop, show position and cover check
7. Record with OBS or similar at 1920x1080, 30fps
8. Add voiceover matching the scene descriptions above
9. Export as H.264 MP4, under 2 minutes
