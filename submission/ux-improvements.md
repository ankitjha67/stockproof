# StockProof UX/UI Improvement Audit

Screenshots referenced below are in the scratchpad folder.

---

## Critical Issues (Must Fix for Demo)

### 1. Mobile bottom nav has 7 tabs - too many
**Screenshot**: 05_mobile_view.jpg
- 7 tiny tap targets: Overview, Claim, Vault, Ledger, Scans, History, DPDP
- Labels truncate or become unreadable on small phones
- **Fix**: Consolidate to 4 tabs: Home, Claim, Vault, More (hamburger). Move Ledger, Scans, History, DPDP into the "More" menu or the existing Options dialog

### 2. Hero section + Voice bar + AI chips consume entire first screen
**Screenshot**: 01_overview_top.jpg, 05_mobile_view.jpg
- On mobile, user must scroll past: hero (3 buttons), voice bar heading, 3 CTA buttons, 6 AI query chips before seeing ANY data
- That is 100% of the viewport wasted on chrome before content
- **Fix**: Collapse hero into a compact toolbar. Move voice bar into a slide-up panel triggered by a Mic FAB. AI chips go into AI Chat dialog

### 3. Sub-bar with 7 quick-command buttons duplicates navigation
**Screenshot**: 01_overview_top.jpg
- "Blank case", "Sample data", "Verify bundle", "Audit vault", "Test AI models", "Invoice and photo RAG", "DPDP and privacy"
- These duplicate the tab navigation - e.g., "DPDP and privacy" = DPDP tab
- Horizontally scrollable on mobile but not discoverable
- **Fix**: Remove sub-bar entirely. These commands already exist in the Options dialog and as buttons within each section

### 4. Reconciliation section has 6 export buttons in a row
**Screenshot**: 02_claim_buttons.jpg
- "AI summary and audio", "Save sealed version", "Export evidence", "Export CSV", "Evidence lines CSV", "Print-ready packet"
- Overwhelming and cluttered
- **Fix**: Keep "Save sealed version" as primary. Put all exports in a dropdown "Export" button. Move "AI summary and audio" to the AI Chat

### 5. Top bar overflows on mobile
**Screenshot**: 05_mobile_view.jpg
- "Quick sc..." is truncated
- Language selector, Mic, AI Chat, Quick scan, Options all crammed
- **Fix**: On mobile, collapse to: brand + hamburger. Move language, Mic, AI Chat, Quick scan into the hamburger/Options menu

---

## Moderate Issues (Should Fix)

### 6. Progress bar always visible even when done
**Screenshot**: 02_claim_buttons.jpg, 03_scans_section.jpg
- "Reconciling stock - COMPLETED WITH WARNINGS - 100%" stays visible across ALL tabs
- Takes up valuable screen real estate
- **Fix**: Auto-dismiss completed progress after 5 seconds, or collapse to a small notification pill

### 7. Section descriptions too verbose
- Every section has a long subtitle paragraph explaining what it does
- e.g., "Inspect stored camera scans, stage archived invoices into a case, and monitor the 16-provider Vision/Text LLM mutual fallback router"
- **Fix**: One-line subtitles max. Move detailed descriptions to tooltips or help modals

### 8. Scans section has 4 action buttons before content
**Screenshot**: 03_scans_section.jpg
- "AI scan summary", "Capture new scan", "Refresh scans", "Probe AI providers"
- **Fix**: Make "Capture new scan" the primary CTA, move others to overflow menu

### 9. DPDP section is information-dense for a merchant app
- 3 long explanatory cards, regulatory compliance matrix table, erasure controls
- Merchants need simple controls, not regulatory citations
- **Fix**: Lead with simple toggle controls (sharing on/off, LLM on/off). Hide regulatory details behind "Learn more" expandable sections

### 10. Vault section mixes view and verify functionality
- Saved cases list + bundle verifier + seal checker in one view
- **Fix**: Keep cases list as primary. Move verifier to Options or a floating action

---

## Minor Issues (Nice to Have)

### 11. Options dialog is well-structured but hidden
**Screenshot**: 04_options_menu.jpg
- The Options dialog already has great section navigation cards
- But users must discover the "Options" button to access it
- **Fix**: Make this the "More" tab content in the consolidated bottom nav

### 12. No loading skeleton or empty state illustrations
- Empty states just show text like "No camera scans stored in this database yet"
- **Fix**: Add simple SVG illustrations for empty states

### 13. AI query chips are scattered across multiple locations
- Same chips in hero voice bar, AI Chat dialog, RAG section
- **Fix**: Consolidate into AI Chat dialog only

### 14. No visual feedback for active/completed operations
- When user clicks "Probe AI providers" or "Audit vault", only a progress bar shows
- **Fix**: Add toast notifications with results summary

---

## Proposed Navigation Restructure

### Current (7 tabs):
Overview | Claim | Vault | Ledger | Scans | History | DPDP

### Proposed (4 tabs):
**Home** | **Claim** | **Vault** | **Menu**

Where **Menu** opens the Options dialog, enhanced with:
- Stock ledger section link
- Scans and AI section link
- History and RAG section link
- Privacy and DPDP section link
- All settings (language, AI toggles, maintenance tools)

### Mobile top bar restructure:
**Current**: StockProof | English | Mic | AI Chat | Quick scan | Options
**Proposed**: StockProof | [Scan icon] | [AI Chat icon] | [Hamburger]

### Remove entirely:
- Sub-bar quick commands (duplicates)
- Voice bar on main page (move to AI Chat panel)
- Redundant AI chip rows (consolidate in AI Chat)
