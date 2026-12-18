# StockProof current handoff

## Active scope

PRD 3.3 (`SP-52` / `SP-T46`) adds finale UX polish: SVG mic icons, complete 13-language i18n coverage, dedicated History tab with calendar/vendor/amount filters, `#op-progress` view gating, and a verified judges presentation brief. Built on top of unified History and Hybrid RAG (`SP-51`), 13-language Voice & LLM Chat Copilot (`SP-50`), Privacy & DPDP Center (`SP-49`), multi-section shell (`SP-48`), Camera2 scanner and 16-provider LLM ring (`SP-47`), GSTR-2B checks (`SP-46`), and Salvage splits (`SP-45`). Use [STOCKPROOF_STARTUP.md](STOCKPROOF_STARTUP.md) when picking up work.

## Observed on 18 December 2026

- **SP-T46 verified (Finale UX polish, complete i18n, History tab with filters, judges brief)**:
  - Replaced text `Mic` buttons with inline SVG microphone icons in 3 voice bars (`#ai-voice-bar`, `#ai-chat-dialog`, `#rag-mic-btn`) in `stockproof/web/index.html`.
  - Extended `stockproof/web/i18n.js` `UI_STRINGS` with `data-i18n` attributes across all remaining untranslated UI elements in all 12 non-English Indian language dictionaries for complete language switching coverage.
  - Promoted History to a dedicated 5th mobile bottom nav tab (`data-view="history"`) with calendar date-range pickers (`#history-date-from`, `#history-date-to`), auto-populated vendor dropdown (`#history-vendor-filter`), amount-range filter (`#history-amount-filter` with 5 Indian-formatted ranges), and clear-filters button. Updated `styles.css` to 5-column mobile bottom nav grid.
  - Added `#op-progress` reconciliation bar hiding in non-claim views via CSS and JS toggle in `setActiveView()`.
  - Created `submission/judges-brief.md` with 7 Q&A sections individually verified against the live application.
- **SP-T45 verified**: Unified Invoice & Photo History, Hybrid Multilingual RAG and dark-cobalt Menu redesign.
- **SP-T44, SP-T43, SP-T42 & SP-T41 verified**: 13-language Indian UI + Mic STT & Speaker TTS + inline AI assist, `#privacy-dpdp` DPDP center, Camera2 OIS/EIS scanner, 16-provider vision/text ring, and 50-file / 80 MB case capacity.
- **Verification gate**: Visual verification on OnePlus 9 (`LE2111`) via ADB and Chromium browser (`http://127.0.0.1:8780`): 22 archived records in History tab (12 photos, 14 invoices), all date/vendor/amount filters functional, SVG mic icons rendering correctly, full i18n translation across 13 languages confirmed, and all 7 judges-brief Q&A claims individually tested against the live application.

## Not done

- Refresh `submission/stockproof-pitch.html`, `submission/stockproof-case-study.md`, `output/pdf/stockproof-one-page-pitch.pdf`, and `output/stockproof-demo.mp4` (`--artifacts`) for v3.3 finale readiness, and replace `[Add the registered team members]` in `submission/stockproof-pitch.html`.
- Commit and push the v3.3 changes to Git.

## Next callable step

Update `submission/stockproof-pitch.html` and `submission/stockproof-case-study.md` for v3.3 and run `.\.venv\Scripts\python.exe scripts\verify_stockproof_browser.py --artifacts` to regenerate the 1-page pitch PDF and captioned demo MP4.
