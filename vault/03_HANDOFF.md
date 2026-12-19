# StockProof current handoff

## Active scope

PRD 3.4 (`SP-53` / `SP-T47`) adds three-layer AI chat guardrails against jailbreaks, sensitive information disclosure and off-topic misuse, plus Android WebView Close button fix. Built on top of finale UX polish (`SP-52`), unified History and Hybrid RAG (`SP-51`), 13-language Voice & LLM Chat Copilot (`SP-50`), Privacy & DPDP Center (`SP-49`), multi-section shell (`SP-48`), Camera2 scanner and 16-provider LLM ring (`SP-47`), GSTR-2B checks (`SP-46`), and Salvage splits (`SP-45`). Use [STOCKPROOF_STARTUP.md](STOCKPROOF_STARTUP.md) when picking up work.

## Observed on 19 December 2026

- **SP-T47 verified (AI chat guardrails and Android WebView Close fix)**:
  - Fixed AI Chat Close button for Android WebView: replaced `<form method="dialog">` with JS click handler (`#chat-close-btn`) in `stockproof/web/index.html` and `stockproof/web/app.js`. Commit `c24c908`.
  - Added three-layer AI chat guardrails in `stockproof/llm_assistant.py` (commit `d02c50f`):
    - Input filtering (`_check_chat_guardrails`): 15 compiled jailbreak regex patterns, sensitive keyword detection (Paytm/API/MNPI with StockProof-context allowthrough), off-topic blocking (creative writing, general knowledge, crypto/trading).
    - Output sanitization (`_sanitize_llm_output`): strips NVAPI keys, `sk-` keys, `ghp_` tokens, JWTs, password/token assignments and Paytm internal references.
    - System prompt hardening: strict scope rule, jailbreak resistance clause, prohibition list.
    - History sanitization: blocked user turns replaced with `[blocked input]`.
    - Blocked requests return `provider: "guardrail"`, `model: "StockProof-Safety-Filter"`, `blocked: True`.
  - API testing: 8/8 attack vectors blocked, 3/3 legitimate queries passed.
  - Mobile verification on OnePlus 9 (`LE2111`) via ADB: AI Chat dialog opens, Close button works, queries answered correctly.
  - All 187 pytest tests pass. Both commits pushed to main.
- **SP-T46 verified**: Finale UX polish, complete i18n, History tab with filters, SVG mic icons, judges brief.
- **SP-T45 verified**: Unified Invoice & Photo History, Hybrid Multilingual RAG and dark-cobalt Menu redesign.
- **SP-T44, SP-T43, SP-T42 & SP-T41 verified**: 13-language Indian UI + Mic STT & Speaker TTS + inline AI assist, `#privacy-dpdp` DPDP center, Camera2 OIS/EIS scanner, 16-provider vision/text ring, and 50-file / 80 MB case capacity.

## Not done

- Refresh `submission/stockproof-pitch.html`, `submission/stockproof-case-study.md`, `output/pdf/stockproof-one-page-pitch.pdf`, and `output/stockproof-demo.mp4` (`--artifacts`) for v3.4 finale readiness.
- Medium/lower audit findings not yet fixed: Android `server_url` intent extra and WebView debugging always on; PII masking gaps; Gemini calls without zero-retention headers; duplicate invoices from slight reference differences; debug keystore/APKs tracked in repo; `busy()` resets `#run` label to English.

## Next callable step

Update `submission/stockproof-pitch.html` and `submission/stockproof-case-study.md` for v3.4 and run `.\.venv\Scripts\python.exe scripts\verify_stockproof_browser.py --artifacts` to regenerate the 1-page pitch PDF and captioned demo MP4.
