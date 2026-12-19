"""Tests for Vision + Text LLM scan extraction, OCR corroboration, /api/scans SQLite persistence and origin gate."""

import base64
import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from stockproof.__main__ import FIXTURES, Handler, StockProofServer
from stockproof.documents import DocumentError
from stockproof.llm_vision import (
    _DISCOVERY_CACHE,
    extract_scan_with_llm,
    llm_status,
    probe_all_providers,
    rank_models,
    sanitize_llm_payload,
)
from stockproof.store import Vault


def test_nvidia_nim_model_ranking_and_live_probe(monkeypatch):
    _DISCOVERY_CACHE.clear()
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-synthetic-test-key-0001")
    st = llm_status()
    assert st["configured"] is True and st["provider"] == "nvidia"

    fake_nim_catalog = [
        "nvidia/nv-embedqa-e5-v5",
        "meta/llama-3.2-11b-vision-instruct",
        "qwen/qwen2.5-vl-72b-instruct",
        "meta/llama-3.3-70b-instruct",
        "nvidia/nemotron-parse",
    ]
    probe = probe_all_providers(provider_filter="nvidia", fetcher=lambda spec: fake_nim_catalog)
    assert probe["configured_count"] == 1 and probe["healthy_count"] == 1
    nv = probe["providers"][0]
    assert nv["selected_vision"] == "qwen/qwen2.5-vl-72b-instruct"
    assert nv["selected_text"] == "meta/llama-3.3-70b-instruct"
    assert "nvidia/nv-embedqa-e5-v5" not in nv["vision_models"]
    assert "nvidia/nv-embedqa-e5-v5" not in nv["text_models"]
    assert rank_models(fake_nim_catalog, ("meta/llama-3.2-11b-vision-instruct",), vision_only=True)[0] == "meta/llama-3.2-11b-vision-instruct"
    _DISCOVERY_CACHE.clear()


def test_sanitize_llm_payload_and_ocr_corroboration():
    raw = {
        "document_kind": "invoice",
        "document_id": "GL-2026-881\u202e",
        "document_date": "08/11/2026",
        "issuer": "Greenleaf\x00 Wholesale",
        "issuer_gstin": "27aabcg1234f1z5",
        "buyer_name": "Verma General Store",
        "invoice_total": "Rs. 17,241.00",
        "taxable_value": float("nan"),
        "items": [
            {
                "item": "Cardamom Tea 250g",
                "hsn": "0902",
                "quantity": "6",
                "unit": "cartons",
                "units_per_pack": "12",
                "unit_cost": "125",
                "line_total": 9000,
                "source_excerpt": "1 Cardamom Tea 250g 0902 6 cartons 12 Rs. 125",
                "confidence": 0.97,
            },
            {
                "item": "Hallucinated Item",
                "quantity": "999",
                "unit": "packs",
                "units_per_pack": "1",
                "confidence": 0.4,
            },
        ],
    }
    cleaned = sanitize_llm_payload(raw, ocr_text="Cardamom Tea 250g 6 cartons 12 Rs. 125")
    assert cleaned["document_id"] == "GL-2026-881"
    assert cleaned["document_date"] == "2026-11-08"
    assert cleaned["issuer"] == "Greenleaf Wholesale"
    assert cleaned["issuer_gstin"] == "27AABCG1234F1Z5"
    assert cleaned["invoice_total"] == 17241.0
    assert cleaned["taxable_value"] is None
    assert len(cleaned["items"]) == 2
    assert cleaned["items"][0]["ocr_corroborated"] is True
    assert cleaned["items"][1]["ocr_corroborated"] is False


def test_extract_scan_with_llm_mocked_and_offline_fallback(monkeypatch):
    import stockproof.llm_vision as llm_mod

    monkeypatch.setattr(llm_mod, "load_local_dotenv", lambda *a, **k: 0)
    for spec in llm_mod.PROVIDERS:
        for key in spec["env_keys"]:
            monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("STOCKPROOF_LLM_MODEL", raising=False)
    status = llm_status()
    assert status["configured"] is False and status["provider"] == "local_ocr_only"
    assert extract_scan_with_llm("bill.jpg", b"fake") is None

    def fake_caller(name, data, mime, ocr_text):
        return '```json\n{"document_kind":"invoice","document_id":"INV-55","document_date":"2026-11-08","issuer":"Demo","items":[{"item":"Tea 250g","quantity":"4","unit":"cartons","units_per_pack":"12"}]}\n```'

    res = extract_scan_with_llm("bill.jpg", b"fake", ocr_text="Tea 250g 4 cartons 12", caller=fake_caller)
    assert res["extracted"]["document_id"] == "INV-55"
    assert res["extracted"]["items"][0]["ocr_corroborated"] is True

    with pytest.raises(DocumentError, match="malformed JSON"):
        extract_scan_with_llm("bill.jpg", b"fake", caller=lambda *_: "not-json")


def test_http_scans_endpoint_persists_to_sqlite_and_enforces_origin_gate(tmp_path):
    vault = Vault(tmp_path / "scans.sqlite3")
    sample_png = (FIXTURES / "supplier-return.png").read_bytes()

    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = vault
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            root = f"http://127.0.0.1:{httpd.server_port}"
            with urlopen(root + "/api/llm/status", timeout=10) as resp:
                st = json.load(resp)
            assert "provider" in st and "configured" in st

            body = json.dumps({
                "name": "supplier-return.png",
                "content": base64.b64encode(sample_png).decode("ascii"),
                "allow_llm": False,
            }).encode("utf-8")
            req = Request(root + "/api/scans", data=body, headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=30) as resp:
                created = json.load(resp)
            scan = created["scan"]
            assert scan["document_kind"] == "return"
            assert scan["document_id"] == "RET-982"
            assert scan["item_count"] >= 1
            assert vault.integrity_check()["ok"] is True

            with urlopen(root + "/api/scans", timeout=10) as resp:
                listed = json.load(resp)
            assert len(listed["scans"]) == 1 and listed["scans"][0]["id"] == scan["id"]

            # Foreign origin blocked with 403
            req.add_header("Origin", "https://evil.example")
            with pytest.raises(HTTPError) as err:
                urlopen(req, timeout=10)
            assert err.value.code == 403
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def test_multi_tier_vision_to_text_to_local_ocr_fallback_cascade(monkeypatch):
    spec = {"id": "nvidia", "name": "NVIDIA NIM", "protocol": "openai", "api_key": "k", "base_url": "http://x"}
    good_json = json.dumps({
        "document_kind": "invoice",
        "document_id": "FALL-101",
        "document_date": "2026-11-10",
        "issuer": "Fallback Traders",
        "items": [{"item": "Cardamom Tea 250g", "quantity": "4", "unit": "cartons", "units_per_pack": "12"}],
    })

    # Scenario 1: Primary Vision times out -> Secondary Vision succeeds
    def fail_timeout(*_):
        raise TimeoutError("NIM primary timed out")

    res1 = extract_scan_with_llm(
        "bill.jpg", b"img", ocr_text="Cardamom Tea 250g 4 cartons 12",
        attempts_override=[
            (spec, "nvidia/nemotron-3.5-super-vl-120b-a12b", True, fail_timeout),
            (spec, "google/gemma-3-12b-it", True, lambda *_: good_json),
            (spec, "qwen/qwen4-35b-a3b", False, lambda *_: good_json),
        ],
    )
    assert res1["model"] == "google/gemma-3-12b-it" and res1["mode"] == "vision+ocr"
    assert len(res1["fallback_chain"]) == 2
    assert res1["fallback_chain"][0]["ok"] is False and res1["fallback_chain"][1]["ok"] is True

    # Scenario 2: All Vision models fail -> Text LLM over OCR text succeeds
    res2 = extract_scan_with_llm(
        "bill.jpg", b"img", ocr_text="Cardamom Tea 250g 4 cartons 12",
        attempts_override=[
            (spec, "nvidia/nemotron-3.5-super-vl-120b-a12b", True, fail_timeout),
            (spec, "google/gemma-3-12b-it", True, lambda *_: "not-json"),
            (spec, "qwen/qwen4-35b-a3b", False, lambda *_: good_json),
        ],
    )
    assert res2["model"] == "qwen/qwen4-35b-a3b" and res2["mode"] == "text+ocr"
    assert len(res2["fallback_chain"]) == 3 and res2["fallback_chain"][2]["ok"] is True

    # Scenario 3: All LLM tiers fail -> returns structured failed result (never crashes local OCR fallback)
    res3 = extract_scan_with_llm(
        "bill.jpg", b"img", ocr_text="Cardamom Tea 250g 4 cartons 12",
        attempts_override=[
            (spec, "nvidia/nemotron-3.5-super-vl-120b-a12b", True, fail_timeout),
            (spec, "qwen/qwen4-35b-a3b", False, fail_timeout),
        ],
    )
    assert res3["extracted"] is None and res3["mode"] == "failed"
    assert len(res3["fallback_chain"]) == 2 and all(not step["ok"] for step in res3["fallback_chain"])

    # Scenario 4: ImageOcrExtractor recovers from local OCR failure via LLM fallback when enabled
    import stockproof.documents as docs_mod
    import stockproof.llm_vision as llm_mod

    monkeypatch.setenv("STOCKPROOF_OCR_LLM_FALLBACK", "1")
    monkeypatch.setattr(docs_mod, "text_lines", lambda *a, **k: (_ for _ in ()).throw(DocumentError("Blurry scan")))
    monkeypatch.setattr(docs_mod, "qr_tokens_for", lambda *a, **k: [])
    monkeypatch.setattr(llm_mod, "extract_scan_with_llm", lambda *a, **k: res1)
    recovered = docs_mod.parse_document("blurry-snap.jpg", "invoice", b"\xff\xd8\xff\xe0fake-jpeg", allow_cloud_llm=True)
    assert recovered.reference == "FALL-101" and recovered.issuer == "Fallback Traders"
    assert len(recovered.rows) == 1 and recovered.rows[0].quantity == "4"
    assert "Vision LLM" in recovered.rows[0].source.method


def test_all_configured_providers_act_as_mutual_round_robin_fallbacks(tmp_path, monkeypatch):
    import stockproof.llm_vision as llm_mod
    from stockproof.llm_vision import build_mutual_fallback_plan, llm_status

    monkeypatch.setattr(llm_mod, "load_local_dotenv", lambda *a, **k: 0)
    for spec in llm_mod.PROVIDERS:
        for env_name in spec["env_keys"]:
            monkeypatch.delenv(env_name, raising=False)
    monkeypatch.delenv("STOCKPROOF_LLM_PRIORITY", raising=False)
    monkeypatch.delenv("STOCKPROOF_LLM_MODEL", raising=False)
    llm_mod._DISCOVERY_CACHE.clear()

    # Configure 4 distinct providers simultaneously
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_2")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaTestKey1234567890")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-4")

    monkeypatch.setattr(
        llm_mod,
        "probe_provider",
        lambda spec, **kw: {
            "provider": spec["id"],
            "name": spec["name"],
            "ok": True,
            "latency_ms": 5.0,
            "total_models": 3,
            "vision_models": [f"{spec['id']}-vis-1", f"{spec['id']}-vis-2"],
            "text_models": [f"{spec['id']}-txt-1"],
            "selected_vision": f"{spec['id']}-vis-1",
            "selected_text": f"{spec['id']}-txt-1",
            "error": None,
        },
    )

    st = llm_status()
    assert st["configured_providers"] == ["nvidia", "groq", "gemini", "openrouter"]
    assert st["fallback_providers"] == ["groq", "gemini", "openrouter"]
    assert st["mutual_fallback"] is True

    # Verify Wave 1 interleaves top-1 Vision model of EVERY provider before Wave 2 secondary models!
    configured = llm_mod._configured_providers()
    plan = build_mutual_fallback_plan(configured)
    ordered_pairs = [(s["id"], m, inc) for s, m, inc, _ in plan]
    assert ordered_pairs[:4] == [
        ("nvidia", "nvidia-vis-1", True),
        ("groq", "groq-vis-1", True),
        ("gemini", "gemini-vis-1", True),
        ("openrouter", "openrouter-vis-1", True),
    ]
    assert ordered_pairs[4:8] == [
        ("nvidia", "nvidia-vis-2", True),
        ("groq", "groq-vis-2", True),
        ("gemini", "gemini-vis-2", True),
        ("openrouter", "openrouter-vis-2", True),
    ]
    assert ordered_pairs[8:] == [
        ("nvidia", "nvidia-txt-1", False),
        ("groq", "groq-txt-1", False),
        ("gemini", "gemini-txt-1", False),
        ("openrouter", "openrouter-txt-1", False),
    ]

    # Dynamic priority rotation: setting STOCKPROOF_LLM_PRIORITY makes groq primary and nvidia/gemini/openrouter its fallbacks
    monkeypatch.setenv("STOCKPROOF_LLM_PRIORITY", "groq,openrouter")
    st_rot = llm_status()
    assert st_rot["configured_providers"] == ["groq", "openrouter", "nvidia", "gemini"]
    assert st_rot["fallback_providers"] == ["openrouter", "nvidia", "gemini"]
    monkeypatch.delenv("STOCKPROOF_LLM_PRIORITY", raising=False)

    # Simulate Provider 1 (nvidia) failing with 401 auth error (skips nvidia-vis-2!), Provider 2 (groq) failing with 503,
    # and Provider 3 (gemini) rescuing the extraction!
    good_payload = json.dumps({
        "document_kind": "invoice",
        "document_id": "MUTUAL-77",
        "document_date": "2026-11-12",
        "issuer": "Mutual Rescue Traders",
        "items": [{"item": "Cardamom Tea 250g", "quantity": "5", "unit": "packs", "units_per_pack": "1"}],
    })
    attempted = []

    def mock_openai(spec, data, mime_type, ocr_text, model, *, include_image=True):
        attempted.append((spec["id"], model))
        if spec["id"] == "nvidia":
            raise RuntimeError("HTTP 401 Unauthorized invalid_api_key")
        if spec["id"] == "groq":
            raise RuntimeError("HTTP 503 Service temporarily overloaded")
        return good_payload

    def mock_gemini(api_key, data, mime_type, ocr_text, model):
        attempted.append(("gemini", model))
        return good_payload

    monkeypatch.setattr(llm_mod, "_call_openai_protocol", mock_openai)
    monkeypatch.setattr(llm_mod, "_call_gemini", mock_gemini)

    rescued = extract_scan_with_llm("invoice.png", b"\x89PNG\r\n\x1a\nfake", ocr_text="Cardamom Tea 250g 5 packs")
    assert rescued["provider"] == "gemini"
    assert rescued["model"] == "gemini-vis-1"
    assert rescued["fallback_used"] is True
    assert rescued["failed_providers"] == ["nvidia", "groq"]
    # Immediately hopped nvidia-vis-1 -> groq-vis-1 -> gemini-vis-1 without wasting calls on nvidia-vis-2!
    assert attempted == [("nvidia", "nvidia-vis-1"), ("groq", "groq-vis-1"), ("gemini", "gemini-vis-1")]


def test_scan_archive_detail_and_delete_endpoints_with_blob_gc(tmp_path):
    import base64
    from contextlib import closing
    from http.client import HTTPConnection
    from pathlib import Path
    from threading import Thread

    from stockproof.__main__ import Handler, StockProofServer
    from stockproof.store import Vault

    db_path = tmp_path / "vault.sqlite3"
    vault = Vault(db_path)
    png_bytes = (Path(__file__).resolve().parents[1] / "stockproof" / "fixtures" / "supplier-return.png").read_bytes()
    b64_png = base64.b64encode(png_bytes).decode("ascii")

    server = StockProofServer(("127.0.0.1", 0), Handler)
    server.vault = vault
    port = server.server_port
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=30)
        # 1. Ingest scan with allow_llm=False (local two-pass RapidOCR)
        body = json.dumps({"name": "supplier-return.png", "content": b64_png, "allow_llm": False}).encode("utf-8")
        conn.request("POST", "/api/scans", body=body, headers={"Content-Type": "application/json", "Host": f"127.0.0.1:{port}"})
        resp = conn.getresponse()
        assert resp.status == 200
        created = json.loads(resp.read())["scan"]
        scan_id = created["id"]

        # 2. Foreign origin blocked on GET /api/scans/{id} and DELETE /api/scans/{id}
        conn.request("GET", f"/api/scans/{scan_id}", headers={"Host": f"127.0.0.1:{port}", "Origin": "http://evil.example"})
        r_forbid = conn.getresponse()
        r_forbid.read()
        assert r_forbid.status == 403

        conn.request("DELETE", f"/api/scans/{scan_id}", headers={"Host": f"127.0.0.1:{port}", "Origin": "http://evil.example"})
        r_del_forbid = conn.getresponse()
        r_del_forbid.read()
        assert r_del_forbid.status == 403

        # 3. GET /api/scans/{id} returns full metadata, OCR lines, and exact base64 binary
        conn.request("GET", f"/api/scans/{scan_id}", headers={"Host": f"127.0.0.1:{port}"})
        r_detail = conn.getresponse()
        assert r_detail.status == 200
        detail = json.loads(r_detail.read())["scan"]
        assert detail["id"] == scan_id
        assert detail["file_name"] == "supplier-return.png"
        assert detail["document_kind"] == "return"
        assert base64.b64decode(detail["content"]) == png_bytes

        # 4. DELETE /api/scans/{id} removes record, prunes unreferenced blob, and logs scan_deleted
        conn.request("DELETE", f"/api/scans/{scan_id}", headers={"Host": f"127.0.0.1:{port}"})
        r_del = conn.getresponse()
        assert r_del.status == 200
        assert json.loads(r_del.read())["deleted"] == scan_id

        # Unknown / already-deleted scan returns 404
        conn.request("GET", f"/api/scans/{scan_id}", headers={"Host": f"127.0.0.1:{port}"})
        r_gone = conn.getresponse()
        r_gone.read()
        assert r_gone.status == 404

        with closing(vault.connect()) as db:
            rem_blobs = db.execute("SELECT COUNT(*) AS n FROM blobs WHERE hash = ?", (created["file_hash"],)).fetchone()["n"]
            assert rem_blobs == 0
        assert vault.integrity_check()["ok"] is True
        conn.close()
    finally:
        server.shutdown()
        server.server_close()



