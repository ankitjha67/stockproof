# StockProof - Judges presentation brief

## Hackathon
Paytm Build for India AI Hackathon - In-person Finale, Gurugram, Dec 18-19, 2026

## Team
Ankit Kumar

---

## 1. Opening hook (30 seconds)

> "When a shop floods, the owner loses stock - and then loses again trying to prove what was there. Insurance surveyors ask for evidence, but invoices use different names, units don't match, and records are scattered across paper, PDFs, and photos. StockProof turns that chaos into a traceable, sealed evidence pack - using AI, in the merchant's own language."

**Key stat to drop:** India has 63 million+ MSMEs. Most have no digital inventory. After a disaster, reconstruction is manual, error-prone, and takes weeks.

---

## 2. The three-stage story (2-3 minutes)

Present StockProof as three stages on ONE evidence engine - not three separate products:

### Stage 1 - Stock ledger (everyday use)
- Merchant registers shop, uploads weekly invoices and photos
- Camera scan with AI extraction (16 LLM providers with mutual fallback)
- Builds a running stock position over time
- **Why it matters:** Evidence exists BEFORE the incident, not scrambled after

### Stage 2 - Cover check (at purchase/renewal)
- Compares current stock value against sum insured
- Flags under-insurance gaps before a claim is needed
- **Why it matters:** Prevents claim rejection due to under-insurance

### Stage 3 - Claim pack (after incident)
- Upload all documents, set opening date and cutoff date
- AI reconciles stock: opening + purchased - sold - returned = supported balance
- Every number traces back to source document, page, line
- Sealed with SHA-256 chain, exportable as JSON/CSV/print packet
- **Why it matters:** Surveyor gets traceable evidence, not an unexplained spreadsheet

**Transition line:** "Let me show you this working."

---

## 3. Live demo flow (3-4 minutes)

### Demo script - what to show, in order:

1. **Open on phone** - Show the mobile app. Point out 13-language support.
2. **Switch language** - Change to Hindi. Show everything translates - headings, buttons, nav. Switch back.
3. **Load sample case** - Tap "Load sample case" (synthetic flood scenario).
4. **Show reconciliation** - Point to the stock balance table. Click a product to show quantity evidence with source tracing.
5. **Camera scan** - Scan a physical invoice (or photo). Show AI extraction with provider fallback ring.
6. **Voice query** - Tap the mic icon, ask in Hindi: "Cardamom Tea ka stock kitna hai?" Show it understands and responds.
7. **AI Chat** - Open AI Chat. Ask: "Which items have review warnings?" Show grounded response.
8. **RAG search** - Go to Invoice history. Search "all purchase invoices". Show photo gallery and timeline.
9. **Privacy** - Show DPDP section: data stays on device (127.0.0.1), explicit LLM consent, PII redaction.
10. **Seal and export** - Save sealed version. Show SHA-256 seal chain. Export evidence JSON.

### Demo tips:
- Keep the phone visible to judges throughout
- If AI providers are slow, the app falls back automatically - mention this as a feature
- If anything fails, say: "This is running live against real AI providers - the fallback ring handles failures gracefully"

---

## 4. Technical differentiators (1 minute)

Mention these naturally during demo, not as a separate list:

| Feature | What to say |
|---------|------------|
| 16-provider LLM ring | "We don't depend on one AI provider. If Gemini is down, it falls to GPT, Claude, Mistral, and 12 others - automatically." |
| 13 Indian languages | "A shopkeeper in Tamil Nadu uses this in Tamil. Everything - buttons, voice, AI responses." |
| Camera to evidence | "Point the phone camera at an invoice. AI extracts line items, matches to catalog, stores in SQLite." |
| Zero data leakage | "All data stays on the device. LLM calls use zero-retention headers. Merchant controls consent." |
| Sealed evidence chain | "Every saved version is SHA-256 chained. A surveyor can verify nothing was altered." |
| DPDP compliance | "Built for India's Digital Personal Data Protection Act. PII redaction, purpose consent, data erasure." |

---

## 5. Paytm fit (30 seconds)

> "Paytm Insurance already serves merchants. StockProof plugs into that relationship:
> - Merchant onboards through Paytm app
> - Weekly stock uploads happen alongside UPI transactions
> - Cover check runs at policy renewal
> - After an incident, the evidence pack goes straight to the insurer
> - Paytm earns on the insurance premium AND reduces claim processing cost"

---

## 6. Anticipated judge questions and answers

| Question | Answer |
|----------|--------|
| "How is this different from a spreadsheet?" | "A spreadsheet shows a total. StockProof shows WHERE each number came from - which invoice, which page, which line. And it seals the evidence so it can't be tampered with." |
| "What about fraud?" | "StockProof makes fraud harder, not easier. Every quantity traces to a source document. Duplicate invoices are flagged. The seal chain prevents post-hoc editing. A surveyor can verify the entire chain." |
| "Does this work with real documents?" | "The demo uses synthetic data. Real-document accuracy depends on document quality and OCR. We've built a 16-provider fallback ring and a two-pass RapidOCR pipeline for resilience. Pilot calibration with real merchant documents is the next step." |
| "What's the business model?" | "SaaS per shop per month for the ledger. The claim pack is a one-time fee or included in Paytm Insurance premium. The cover check is free - it drives insurance sales." |
| "Why not just use ChatGPT?" | "ChatGPT can read one invoice. It can't reconcile 50 documents across 3 categories, match items to a catalog with unit conversion, seal the result cryptographically, and let a surveyor trace every number. That's what StockProof does." |
| "How do you handle handwritten documents?" | "Currently we handle printed invoices via OCR and AI vision. Handwritten ledger recognition is a known limitation - we'd address it in pilot with training data from real merchants." |
| "What languages actually work?" | "All 13 scheduled Indian languages. The UI translates fully. Voice input uses browser Speech Recognition API. AI responses come back in the merchant's language." |

---

## 7. Closing (20 seconds)

> "India's small shopkeepers deserve better than losing twice - once to the disaster, and again to the paperwork. StockProof gives them a way to prove what they had, in their own language, with evidence a surveyor can trust. We'd love to pilot this with Paytm Insurance."

---

## Presentation DOs and DONTs

**DO:**
- Lead with the human problem, not the technology
- Show the phone, not slides - judges remember live demos
- Speak slowly when showing the language switch - it's visually impressive
- Mention "13 languages" and "16 AI providers" as numbers - they stick
- End with a clear ask: "pilot with Paytm Insurance"

**DON'T:**
- Don't read from slides
- Don't explain the architecture unless asked
- Don't apologize for synthetic data - say "designed for pilot calibration"
- Don't rush the demo to fit everything in - better to show 5 things well than 10 things fast
- Don't claim it replaces surveyors - it helps them
