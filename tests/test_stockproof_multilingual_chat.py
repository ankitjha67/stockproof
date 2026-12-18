import base64
import json
import threading
import urllib.error
import urllib.request

from stockproof.__main__ import FIXTURES, SAMPLES, Handler, StockProofServer, decode_request
from stockproof.llm_assistant import (
    INDIAN_LANGUAGES,
    answer_merchant_chat,
    assist_sku_suggestion,
    normalize_language_code,
    scrub_context_for_llm,
)
from stockproof.store import Vault


def _demo_request():
    return {
        "start": "2026-11-01",
        "end": "2026-11-16",
        "catalog": (FIXTURES / "catalog.csv").read_text(encoding="utf-8"),
        "coverage_attested": True,
        "files": [
            {
                "name": name,
                "kind": kind,
                "content": base64.b64encode((FIXTURES / name).read_bytes()).decode("ascii"),
            }
            for name, (kind, _) in SAMPLES.items()
        ],
    }


def _http_json(base_url, path, method="GET", payload=None, headers=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req_headers = {"Accept": "application/json"}
    if body is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(f"{base_url}{path}", data=body, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_all_13_indian_languages_produce_grounded_replies_without_em_dashes():
    report = decode_request(_demo_request())
    assert len(INDIAN_LANGUAGES) == 13
    assert normalize_language_code("hi") == "hi-IN"
    assert normalize_language_code("ta") == "ta-IN"
    assert normalize_language_code("ur-in") == "ur-IN"
    assert normalize_language_code("unknown-locale") == "en-IN"

    context = {
        "active_case_title": "Verma Kirana Claim",
        "report": report,
        "cases": [{"id": "case001", "title": "Verma Kirana Claim", "status": "needs_review", "versions": 2}],
        "scans": [
            {
                "file_name": "inv-01.jpg",
                "document_kind": "purchase",
                "document_id": "VG-2048",
                "document_date": "2026-11-03",
                "issuer": "Vindhya Distributors",
                "invoice_total": 14500,
                "item_count": 3,
                "provider": "nvidia",
            }
        ],
        "broker": {
            "shops": [
                {
                    "name": "Verma General Store",
                    "document_count": 5,
                    "Supported": 2,
                    "needs_review": 1,
                    "sum_insured": 250000,
                }
            ]
        },
        "privacy_counts": {"active_shares": 0, "active_consents": 1},
    }

    for entry in INDIAN_LANGUAGES:
        code = entry["code"]
        res = answer_merchant_chat(
            "Fetch all stock balances and items needing review",
            context,
            lang_code=code,
            allow_llm=False,
        )
        assert res["language"] == code
        assert res["rtl"] is (code == "ur-IN")
        assert res["provider"] == "local_grounded"
        assert "TEA-250" in res["reply"]
        assert "60" in res["reply"]
        assert "JH-BDL" in res["reply"]
        assert "\u2014" not in res["reply"]
        action_types = {a["type"] for a in res["actions"]}
        assert "set_view" in action_types
        assert "open_review_tab" in action_types

    # Native Hindi query detection
    hi_review = answer_merchant_chat("समीक्षा वाले आइटम दिखाओ", context, lang_code="hi-IN", allow_llm=False)
    assert "JH-BDL" in hi_review["reply"]
    assert any(a["type"] == "open_review_tab" for a in hi_review["actions"])

    # Native Tamil stock query detection + specific SKU mention
    ta_stock = answer_merchant_chat("சரக்கு இருப்பு TEA-250 காட்டு", context, lang_code="ta-IN", allow_llm=False)
    assert "TEA-250" in ta_stock["reply"]
    assert any(a["type"] == "select_sku" and a["sku"] == "TEA-250" for a in ta_stock["actions"])


def test_dpdp_pii_is_scrubbed_before_reaching_external_llm_caller():
    raw_context = {
        "active_case_title": "Sharma Store GSTIN 27ABCDE1234F1Z5 Phone +91 9876543210",
        "report": {
            "status": "needs_review",
            "start": "2026-11-01",
            "end": "2026-11-15",
            "stock": [
                {
                    "sku": "TEA-250",
                    "name": "Cardamom Tea 250 g",
                    "unit": "pack",
                    "opening": 0,
                    "purchased": 120,
                    "sold": 36,
                    "returned": 24,
                    "expected_on_hand": 60,
                    "status": "Supported",
                }
            ],
            "needs_review": [
                {
                    "id": "rev-1",
                    "item": "JH-BDL",
                    "quantity": 10,
                    "reason": "Merchant Aadhaar 4912 8834 7721 UPI sharma@paytm PAN ABCDE1234F",
                    "candidates": ["BROOM-01"],
                }
            ],
            "warnings": [{"code": "note", "message": "Contact shop@example.com IFSC SBIN0001234"}],
            "checklist": {"ready": False, "summary": "1 item held"},
        },
    }

    scrubbed = scrub_context_for_llm(raw_context)
    serialized = json.dumps(scrubbed, ensure_ascii=False)
    for forbidden in (
        "27ABCDE1234F1Z5",
        "9876543210",
        "4912 8834 7721",
        "sharma@paytm",
        "ABCDE1234F",
        "shop@example.com",
        "SBIN0001234",
    ):
        assert forbidden not in serialized

    captured = {}

    def spy_caller(system_prompt, messages, lang):
        captured["system"] = system_prompt
        captured["messages"] = messages
        captured["lang"] = lang
        return "TEA-250 balance is 60 pack and JH-BDL is held for review."

    res = answer_merchant_chat(
        "My phone is 9876543210 and GSTIN is 27ABCDE1234F1Z5 - what is my TEA-250 stock?",
        raw_context,
        lang_code="en-IN",
        allow_llm=True,
        caller=spy_caller,
    )
    assert res["provider"] == "custom"
    prompt_blob = json.dumps(captured, ensure_ascii=False)
    assert "9876543210" not in prompt_blob
    assert "27ABCDE1234F1Z5" not in prompt_blob
    assert "4912 8834 7721" not in prompt_blob
    assert "TEA-250" in prompt_blob


def test_assist_sku_suggestion_matches_shorthand_and_abstains_on_pack_size_conflict():
    catalog = [
        {"sku": "TEA-250", "name": "Cardamom Tea 250 g", "unit": "pack"},
        {"sku": "SOAP-4P", "name": "Neem Bath Soap 4 pack", "unit": "pack"},
        {"sku": "BROOM-01", "name": "Grass Broom", "unit": "piece"},
    ]
    shorthand_res = assist_sku_suggestion(
        {"item": "JH-BDL", "source": {"text": "JH-BDL 10 pcs"}, "candidates": []},
        catalog,
        lang_code="hi-IN",
        allow_llm=False,
    )
    assert shorthand_res["recommended_sku"] == "BROOM-01"
    assert shorthand_res["confidence"] == "medium"
    assert shorthand_res["language"] == "hi-IN"

    # Pack size conflict: 500 g must NOT match Cardamom Tea 250 g
    conflict_res = assist_sku_suggestion(
        {"item": "Cardamom Tea 500 g", "source": {"text": "Cardamom Tea 500 g 12 packs"}, "candidates": []},
        catalog,
        lang_code="en-IN",
        allow_llm=False,
    )
    assert conflict_res["recommended_sku"] == ""
    assert conflict_res["confidence"] == "abstain"

    # Custom LLM hallucinating a non-existent SKU is sanitized to empty string
    hallucinated = assist_sku_suggestion(
        {"item": "Unknown Masala", "source": {"text": "Unknown Masala 5"}, "candidates": []},
        catalog,
        lang_code="en-IN",
        caller=lambda *_: '{"recommended_sku": "FAKE-999", "confidence": "high", "reason": "Guessed"}',
    )
    assert hallucinated["recommended_sku"] == ""


def test_http_languages_chat_and_assist_enforce_dpdp_consent_and_origin(tmp_path):
    vault = Vault(tmp_path / "chat.sqlite3")
    server = StockProofServer(("127.0.0.1", 0), Handler)
    server.vault = vault
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        status, lang_body = _http_json(base_url, "/api/languages")
        assert status == 200
        assert len(lang_body["languages"]) == 13
        assert any(item["code"] == "ur-IN" and item["rtl"] is True for item in lang_body["languages"])

        demo_req = _demo_request()
        demo_req["coverage_attested"] = False
        status, report = _http_json(
            base_url,
            "/api/reconcile",
            method="POST",
            payload=demo_req,
        )
        assert status == 200

        # Withdraw cloud LLM consent -> server forces offline local_grounded and flags llm_consent_blocked
        status, _ = _http_json(
            base_url,
            "/api/privacy/llm-consent",
            method="POST",
            payload={"grant": False},
        )
        assert status == 200

        status, chat_res = _http_json(
            base_url,
            "/api/llm/chat",
            method="POST",
            payload={
                "question": "सभी स्टॉक बैलेंस और समीक्षा आइटम बताएं",
                "language": "hi-IN",
                "allow_llm": True,
                "report": report,
                "active_case_title": "Synthetic flood case",
            },
        )
        assert status == 200
        assert chat_res["llm_consent_blocked"] is True
        assert chat_res["provider"] == "local_grounded"
        assert chat_res["language"] == "hi-IN"
        assert "TEA-250" in chat_res["reply"]

        # Test all /api/llm/assist modes
        for mode, extra_fields in [
            ("explain_report", {"report": report}),
            ("explain_sku", {"report": report, "sku": "TEA-250"}),
            ("explain_cover", {"extra": {"shop_name": "Verma Store", "sum_insured": 250000}}),
            ("summarize_scans", {}),
        ]:
            payload = {"mode": mode, "language": "te-IN", "allow_llm": False}
            payload.update(extra_fields)
            st, body = _http_json(base_url, "/api/llm/assist", method="POST", payload=payload)
            assert st == 200, (mode, body)
            assert body["mode"] == mode
            assert body["language"] == "te-IN"
            assert body["reply"]

        st, sku_body = _http_json(
            base_url,
            "/api/llm/assist",
            method="POST",
            payload={
                "mode": "suggest_sku",
                "language": "hi-IN",
                "allow_llm": False,
                "review_item": report["review"][0],
                "catalog_products": report["catalog"],
            },
        )
        assert st == 200
        assert sku_body["recommended_sku"] == "BROOM-01"

        # Foreign origin blocked with 403
        st_bad, _ = _http_json(
            base_url,
            "/api/llm/chat",
            method="POST",
            payload={"question": "Stock?"},
            headers={"Origin": "https://evil.example"},
        )
        assert st_bad == 403
    finally:
        server.shutdown()
        server.server_close()
