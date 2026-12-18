# LLM Prompt - StockProof Finale Presentation Deck

Use the following prompt with any AI presentation tool (Gamma, Beautiful.ai, Google Slides + Gemini, or ChatGPT with DALL-E) to generate a polished 12-slide deck.

---

## Prompt

Create a professional, visually striking 12-slide presentation deck for **StockProof** - an AI-powered insurance stock evidence platform being presented at the **Paytm Build for India AI Hackathon** in-person finale in Gurugram (Dec 18-19, 2026).

**Design direction:** Dark theme with deep navy/cobalt (#0A0E1A background, #42A5F5 accent blue, white text). Clean, modern SaaS aesthetic. Use icons and diagrams over bullet walls. Each slide should have ONE clear visual focus.

**Team:** Ankit Kumar

---

### Slide 1 - Title
**StockProof**
*AI-powered stock evidence for India's 63M+ MSMEs*
Paytm Build for India AI Hackathon - Gurugram Finale 2026
Team: Ankit Kumar

Visual: A mobile phone showing the StockProof app interface with the dark cobalt UI.

---

### Slide 2 - The Problem
**When disaster strikes, merchants lose twice**

- 63M+ MSMEs in India, most with zero digital inventory
- After a flood, fire or theft, merchants must PROVE what stock they had
- Invoices use different names, units don't match, records are scattered across paper, PDFs, and photos
- Reconstruction is manual, error-prone, takes weeks
- Result: delayed claims, reduced payouts, uninsured losses

Visual: Split image - left side shows scattered paper invoices and damaged shop, right side shows a question mark over an insurance form. Use icons for flood, fire, theft.

---

### Slide 3 - The Solution
**StockProof: Three stages, one evidence engine**

A single platform that builds traceable, sealed evidence packs - in the merchant's own language, using AI.

Show a simple 3-stage horizontal flow diagram:
1. **Stock Ledger** (everyday) - Upload invoices and photos, AI extracts items, builds running stock position
2. **Cover Check** (at renewal) - Compare stock value vs sum insured, flag under-insurance gaps
3. **Claim Pack** (after incident) - AI reconciles all documents, every number traces to source, sealed with SHA-256

Visual: Clean 3-column layout with icons for each stage and arrows connecting them.

---

### Slide 4 - How It Works (Technical Flow)
**From camera to sealed evidence**

Show a visual pipeline:
Camera/Upload -> Two-pass OCR (RapidOCR + ZBar QR) -> AI Extraction (16-provider fallback ring) -> Catalog matching with unit conversion -> Stock reconciliation (opening + purchased - sold - returned) -> SHA-256 seal chain -> Export (JSON/CSV/Print)

Key callout: "Works entirely offline on the merchant's device. Zero data leaves without explicit consent."

Visual: Horizontal pipeline diagram with icons at each step.

---

### Slide 5 - Tech Stack
**Built for resilience, privacy, and scale**

| Layer | Technology |
|-------|-----------|
| **Backend** | Python 3.12, aiohttp async server, SQLite vault |
| **Frontend** | Vanilla JS (no framework), dark-cobalt design system |
| **AI/ML** | 16-provider LLM fallback ring (NVIDIA NIM, Groq, Gemini, OpenAI, Claude, Mistral, and 10 more) |
| **OCR** | Two-pass RapidOCR + ZBar QR code pipeline (fully offline) |
| **NLP** | Hybrid RAG: Okapi BM25 + char-trigram TF-IDF + 13-language query expansion |
| **Voice** | Web Speech API (STT/TTS) + Android RecognizerIntent/TextToSpeech |
| **Mobile** | Native Android WebView wrapper (Java, Camera2 API with OIS/EIS) |
| **Evidence** | SHA-256 hash chain, cryptographic seal registry |
| **Privacy** | DPDP Act 2023 compliant: PII redaction, purpose-limited consent, secure_delete + VACUUM erasure |
| **Languages** | 13 Indian languages (en, hi, bn, te, mr, ta, gu, kn, ml, pa, or, as, ur with RTL) |
| **Testing** | 187 pytest cases, 6 Playwright browser flows, 12 on-device Android suites |

Visual: Tech stack as a layered architecture diagram or icon grid, not a plain table.

---

### Slide 6 - 16-Provider AI Fallback Ring
**Never depend on one AI provider**

Show a circular ring diagram with 16 providers in fallback order:
NVIDIA NIM -> Local grounded -> Groq -> Gemini -> OpenRouter -> Together AI -> Fireworks -> Mistral -> OpenAI -> HuggingFace -> Anthropic -> xAI -> SambaNova -> Cerebras -> DeepSeek -> GitHub Models

"If provider #1 is slow or down, the ring automatically tries the next. The merchant never waits."

Callouts:
- Ultra-low-latency text prioritized (nvidia/nemotron-3.5-bolt-e4b)
- Deterministic 13-language offline fallback always available
- Zero-retention headers on all external calls

Visual: Circular provider ring with the NVIDIA logo highlighted as primary, arrows showing fallback flow.

---

### Slide 7 - 13 Indian Languages
**Every shopkeeper uses their own language**

Show a map of India with language labels:
English, Hindi, Bengali, Telugu, Marathi, Tamil, Gujarati, Kannada, Malayalam, Punjabi, Odia, Assamese, Urdu (RTL)

"Complete UI translation - not just labels, but buttons, filters, voice input, AI responses, and status messages. All 13 languages, fully functional."

Features: data-i18n attribute system, UI_STRINGS dictionary, Web Speech API voice in native language, cross-script RAG query expansion for Devanagari/Tamil/Bengali/Telugu scripts.

Visual: India map with language regions highlighted, plus a phone screenshot showing Hindi UI.

---

### Slide 8 - Privacy and DPDP Compliance
**Built for India's Digital Personal Data Protection Act 2023**

Four pillars shown as cards:
1. **Local-first** - All processing on 127.0.0.1. No cloud dependency for core functions.
2. **Consent-gated** - Cloud LLM extraction requires explicit merchant toggle. Off by default.
3. **PII redaction** - All merchant data scrubbed before any external LLM call. Names, addresses, Aadhaar stripped.
4. **Right to erasure** - PRAGMA secure_delete=ON + VACUUM. Complete data destruction, not just deletion.

"Surveyors get read-only, time-limited access. The merchant controls their data."

Visual: Four shield/lock icons with the pillars, plus a small DPDP Act reference.

---

### Slide 9 - Evidence Integrity
**Every number traces to its source**

Show a visual chain:
Final stock balance -> Reconciliation formula (Opening + Purchased - Sold - Returned) -> Individual line items -> Source document, page number, line number -> SHA-256 hash of original document

"A surveyor can click any number and trace it back to the exact invoice, the exact page, the exact line. The seal chain proves nothing was altered after saving."

Callouts:
- Duplicate invoice detection
- Unit conversion with pack-size matching
- Needs Review flags for ambiguous items (AI abstains rather than guessing)

Visual: Traceability tree diagram showing one number tracing back through layers to source documents.

---

### Slide 10 - Paytm Fit
**Why Paytm wins here**

| Paytm Asset | StockProof Use |
|-------------|---------------|
| 1.64 Cr+ merchant base | Distribution: merchants already trust Paytm |
| Paytm Insurance | Native integration: stock ledger feeds into policy lifecycle |
| UPI transaction data | Corroboration: purchase invoices can cross-check against UPI payments |
| Paytm for Business app | Channel: StockProof rides existing merchant touchpoint |

**Revenue model:**
- SaaS per shop/month for stock ledger
- Claim pack fee (or bundled in insurance premium)
- Cover check is free - it drives insurance sales

**Paytm earns on the premium AND reduces claim processing cost.**

Visual: Paytm ecosystem diagram showing StockProof connecting merchant app, insurance, and UPI.

---

### Slide 11 - Pilot Design
**45-day proof with one metric**

| Phase | Days | Action |
|-------|------|--------|
| Setup | 1-5 | Onboard 20 kirana shops in one Gurugram pin code via Paytm field team |
| Calibration | 6-15 | Merchants upload real invoices. Tune OCR accuracy against real documents. |
| Steady state | 16-40 | Weekly uploads. AI extraction accuracy tracked per merchant. |
| Evaluation | 41-45 | Measure: % of line items traced to source document |

**Kill metric:** If <60% of line items trace to source after tuning, the approach needs rethinking.
**Success metric:** >80% traceability = ready for scaled pilot with Paytm Insurance.

Target segment: Kirana and general trade shops with stock insurance policies.

Visual: Timeline/Gantt-style chart showing the 4 phases.

---

### Slide 12 - Close
**India's shopkeepers deserve better than losing twice**

> "Once to the disaster. And again to the paperwork."

StockProof gives them:
- Evidence that exists BEFORE the incident
- In their own language (13 Indian languages)
- With AI that never depends on one provider (16 fallback providers)
- Sealed so a surveyor can trust it (SHA-256 chain)
- Built for India's privacy law (DPDP Act 2023)

**Our ask: Pilot StockProof with Paytm Insurance.**

Team: Ankit Kumar
GitHub: github.com/jhaankit/paytm-hackathon-stockproof

Visual: Mobile phone with the StockProof app, Paytm logo alongside, and a confident "Let's build this" energy.

---

## Production notes for the AI tool

- Use a 16:9 widescreen format
- Dark navy background (#0A0E1A) with cobalt blue accents (#42A5F5) and white text
- Prefer diagrams, flow charts, and icon grids over bullet-point lists
- Each slide should be readable from 3 meters away (large fonts, high contrast)
- Include slide numbers in bottom-right corner
- Keep text to 40 words max per slide where possible - let visuals carry the message
- If the tool supports speaker notes, add them based on the judges-brief.md content above
- Total presentation time: 8-10 minutes (3 min pitch + 4 min demo + 1 min close + 2 min Q&A)
