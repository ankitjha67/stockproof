# StockProof judge Q&A cheat sheet - finale defense

## Paytm Insurance Broking integration

**Q: How does this fit under Paytm's insurance business?**
StockProof runs through Paytm Insurance Broking under its IRDAI broking licence (disclosed Feb 2026). StockProof is an evidence preparation tool, not an advice or payout engine. The insurer and licensed surveyor own loss assessment, coverage decisions and payout. Paytm Insurance Broking's role is distribution and regulatory compliance.

**Q: What does Paytm get from this?**
Three things no standalone startup has: distribution (1.64 crore merchant subscriptions via QR and Soundbox), the broking licence to sell shop cover and support claims, and with merchant consent Paytm sales data to fill register gaps. Revenue comes from insurance premiums (broking commission), not from StockProof itself.

**Q: How would you roll this out within Paytm?**
Start with a 45-day retrospective pilot on 30 masked historical claim files with one insurer partner. Primary metric: median time to a surveyor-reviewable pack, targeting at least 50% reduction. If it works, embed StockProof in the merchant app alongside QR and Soundbox as a value-add for insured merchants.

## IRDAI non-advice boundaries

**Q: Does the cover check constitute insurance advice?**
No. Cover checks display a broker-review non-advice notice. They show documented stock value versus sum insured (adequate, partial, underinsured) based on uploaded invoice costs. No recommendation to buy or change cover is made. We flag this as an open question: whether merchant-facing cover-check wording needs broker-only gating under IRDAI rules.

**Q: Who is responsible for the claim payout?**
StockProof never calculates or suggests payouts. Supported quantities and invoice-cost cover signals are evidence for review. Coverage, damage verification, admissibility and payout remain exclusively with the insurer and licensed surveyor.

## DPDP consent and redaction

**Q: How do you handle merchant data privacy?**
Purpose consent is recorded before any data is shared. When a surveyor link is issued, the merchant explicitly consents. Withdrawal atomically revokes all active share links. Shared excerpts mask GSTIN, IFSC, UPI VPA, PAN, Aadhaar, email and phone. The seal registry endpoint returns status only, no data.

**Q: Where is the data stored?**
Everything runs locally on the merchant's device. The SQLite vault, sealed versions, and all uploaded documents stay on the local machine. No cloud storage, no third-party data processing. The 16-provider LLM cascade sends only document images for extraction, never the vault or reconciliation data.

**Q: What if the merchant wants their data deleted?**
Withdrawing consent revokes share links immediately. The local vault is on their device. For any cloud-processed scans via the LLM cascade, we send only images for text extraction with no retention - the structured output returns and the image is not stored by the provider.

## Unit economics

**Q: What does this cost per merchant?**
Infrastructure cost is near zero for the prototype - everything runs locally. The LLM cascade uses free-tier API keys across 16 providers with round-robin fallback. At scale: offline RapidOCR handles most documents at zero marginal cost. Vision LLM calls for complex scans cost roughly 0.5-2 INR per document. A merchant with 10-20 documents per week costs under 100 INR per month in API calls.

**Q: What is the revenue model?**
Embedded in insurance distribution: Paytm Insurance Broking earns commission on premiums. StockProof makes shop cover more attractive (evidence-ready merchants get faster settlements) and reduces claims processing cost for the insurer. Can also charge a small SaaS fee (50-100 INR per month) for the stock ledger as a standalone tool.

**Q: How does this scale?**
The local-first architecture means no server costs per merchant. The 50-file/80 MB per-case capacity handles typical kirana stock. The 16-provider fallback ring ensures no single API rate limit blocks the merchant. Paytm's existing merchant network provides distribution without customer acquisition cost.

## Technical depth

**Q: Why 16 LLM providers?**
Reliability. A kirana shop owner scanning invoices cannot retry if one API is down. The mutual fallback ring (configurable via STOCKPROOF_LLM_PRIORITY) round-robins across providers with fatal-auth fast-failover. If all cloud providers fail, the offline two-pass RapidOCR + ZBar QR safety net still extracts text. Tested with venue Wi-Fi drop scenarios.

**Q: How do you prevent AI hallucinations in stock counts?**
AI reads text from documents. Arithmetic is deterministic fixed rules, never AI. Low-confidence OCR (below 0.84), missing pack factors, credit-only notes, size mismatches (250g vs 500g) and duplicate conflicts abstain automatically and go to human review. The kill criterion: any unsupported quantity shown as established stock stops the project.

**Q: How does the surveyor trust the evidence?**
Every saved version is recalculated server-side and SHA-256 sealed into an append-only chain. The surveyor opens an expiring read-only link, verifies the seal against the registry, inspects original documents with OCR highlight overlays, and logs per-line accept/query notes. Evidence bundles are verifiable offline via CLI.

**Q: What about Devanagari and Hindi documents?**
Full support: Devanagari numeral conversion (0-9), Hindi/Devanagari CSV aliases, Indian FMCG abbreviations (pcs, btl, pkt, etc.), TallyPrime export formats, GST HSN/SAC layouts. Tested on 25 synthetic cases including Hindi and Devanagari inputs.

## Competitive positioning

**Q: What else exists in this space?**
Encircle catalogues post-loss contents (household focus). InsurDex serves insurer-side surveyor intake. Recoverly demonstrated household receipt capture. StockProof owns the gap: merchant-side movement reconstruction from purchase, sales and physical return records with weekly evidence building before an incident happens.

**Q: Why not just use Tally or accounting software?**
Tally tracks financials, not physical stock movement with source tracing. It cannot read photographed return slips, match supplier shorthand to catalog SKUs, or produce a sealed, verifiable evidence pack for a surveyor. StockProof reads Tally exports as one input among many.

## Handling tough questions

**Q: This seems overengineered for a hackathon.**
Every feature exists because a real claims workflow needs it. The surveyor needs to trust the numbers (sealed vault), the merchant needs to prove what they had (source tracing), the regulator needs consent controls (DPDP), and the shop owner needs it to work on their phone (Camera2 scanner). 174 tests is not overengineering - it is the minimum to trust stock counts that determine a claim payout.

**Q: What if the merchant fabricates invoices?**
StockProof verifies format and cross-references (GSTR-2B coverage flags unuploaded invoices, e-invoice QR verification checks signatures). But it is an evidence preparation tool, not a fraud detection system. The surveyor inspects originals, and the insurer's own fraud protocols apply. Fabrication is a surveyor and insurer problem, not an evidence tool's job.

**Q: Can this work without Paytm?**
Technically yes - it runs locally. But distribution, the broking licence, and merchant sales data are what make it viable as a business. Building this outside Paytm means acquiring merchants one by one and partnering with a broker from scratch.
