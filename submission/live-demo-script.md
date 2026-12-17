# StockProof 3-minute live demo script

For the in-person finale panel at Paytm Build for India AI Hackathon, Gurugram, 18-19 December 2026.

## Pre-demo checklist (do before you go on stage)

1. Run `.\scripts\start_finale_demo.ps1` - confirms OCR, API keys, ADB, and starts the server
2. Open `http://127.0.0.1:8780` in Chrome on the laptop
3. Connect OnePlus 9 via USB, confirm ADB reverse is bound
4. Open StockProof on the phone browser at `http://localhost:8780`
5. Keep the phone unlocked, camera permissions granted
6. Have the finale deck (`submission/finale-deck.html`) ready in another tab

## If venue Wi-Fi drops

The demo still works. The offline RapidOCR + ZBar QR safety net handles extraction without any internet. The server runs locally. ADB reverse uses USB, not Wi-Fi. Say: "This runs entirely on the laptop and phone over USB - no cloud dependency."

---

## The script (3 minutes)

### 0:00-0:20 - Hook (20 seconds)

> "After a flood, the surveyor walks into a kirana shop and asks: what stock was here? Today the merchant spends days rebuilding that answer from a pile of invoices, POS exports and photographed return slips. The result is a spreadsheet the surveyor cannot trace. StockProof changes that."

### 0:20-0:50 - Load and reconcile (30 seconds)

**On the laptop browser:**

1. Click **Load sample case** (the synthetic flood example populates)
2. Point at the documents panel: "Four documents uploaded: opening count CSV, invoice PDF, POS sales CSV, and a photographed return slip"
3. Click on **Cardamom Tea 250g** in the evidence panel
4. Point at the equation: "Opening 0, plus 120 from the invoice, minus 36 sold, minus 24 returned. 60 supported packs. Every number links back to the source document and line."
5. Click **Show your work** to expand the formula disclosure

> "AI reads the documents. Fixed rules do the arithmetic. No black box."

### 0:50-1:20 - Source inspection and OCR (30 seconds)

1. Click **Inspect source** on the return slip
2. Point at the OCR bounding-box highlights on the photographed slip
3. Show the SHA-256 checksum of the original file

> "On-device OCR reads the handwritten return slip. These blue boxes show exactly which pixels the AI read. The checksum proves the original was not modified."

4. Close the modal, point at the **Needs review** item (JH-BDL)
5. Quickly confirm it as Small Coconut Broom

> "Low-confidence matches go to human review. The merchant decides, not the AI."

### 1:20-1:50 - Vault and surveyor (30 seconds)

1. Click **Save sealed version**
2. Show the **Vault intact** badge and audit trail entries
3. Click **Share with surveyor** - consent dialog appears
4. Accept consent, copy the link
5. Open the surveyor link in a new tab
6. Show: seal verified badge, source inspection, accept/query controls

> "Every version is SHA-256 sealed into an append-only chain. The surveyor opens an expiring read-only link, verifies the seal, and inspects every original. No trust required - just math."

### 1:50-2:20 - Phone scanner (30 seconds)

**Pick up the phone:**

1. Open the StockProof app, tap the camera icon
2. Point the camera at a printed invoice on the table (have one ready)
3. Take the scan - show the OIS stabilization and sharpness check
4. Show the live progress bar as the scan processes
5. Show the extracted fields appearing

> "The merchant scans from their phone. Camera2 with stabilization, sharpness check, contrast enhance. If Wi-Fi drops, offline OCR still works. We tested this on a OnePlus 9 with 7 physical scans - 23 out of 23 line items extracted correctly."

### 2:20-2:50 - Stock Ledger and Cover Check (30 seconds)

**Back on the laptop:**

1. Scroll to **Stock Ledger** tab, load demo shop (Verma General Store)
2. Show weekly position view with per-SKU drill-down
3. Click **Cover Check** - show sum insured vs stock value
4. Point at the adequacy status (Underinsured at 35,000)
5. Show the GSTR-2B coverage panel

> "This is the key insight: stock evidence should not start after the fire. The merchant uploads documents weekly, sees their stock position, and catches underinsurance at renewal - not after the claim."

### 2:50-3:00 - Close (10 seconds)

> "StockProof: three stages, one local engine, 174 tests, 100% precision, zero adverse errors. Scan from your phone, reconcile locally, share with your surveyor. Claim-ready from day one."

---

## Emergency fallbacks

| Problem | Fix |
| --- | --- |
| Server won't start | `python -m stockproof --port 8780` manually |
| Phone can't connect | Use USB tethering: `adb reverse tcp:8780 tcp:8780` |
| Wi-Fi drops during scan | Offline RapidOCR kicks in automatically - mention it |
| OCR fails on live scan | Switch to the pre-loaded sample case, say "let me show the pre-verified case" |
| Projector resolution issue | Ctrl+= to zoom in Chrome |
| Surveyor link won't open | Open in incognito window |
| Timer running out | Skip the phone scan, jump to the close |
