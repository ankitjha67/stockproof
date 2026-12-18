"""Exhaustive unit, integration, DPDP security, and edge-case tests for Unified Invoice/Photo History and Hybrid Multilingual RAG."""

import base64
import json
import threading
import urllib.error
import urllib.request

from stockproof.__main__ import FIXTURES, SAMPLES, Handler, StockProofServer
from stockproof.llm_assistant import INDIAN_LANGUAGES
from stockproof.rag import answer_history_rag, build_rag_chunks, retrieve_rag
from stockproof.store import Vault


def _http_call(base_url, path, method="GET", payload=None, headers=None, expect_binary=False):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req_headers = {}
    if not expect_binary:
        req_headers["Accept"] = "application/json"
    if body is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(f"{base_url}{path}", data=body, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            if expect_binary:
                return resp.status, raw, dict(resp.headers)
            return resp.status, json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read()
        if expect_binary:
            return err.code, raw, dict(err.headers)
        return err.code, json.loads(raw.decode("utf-8"))


def _populate_sample_vault(vault: Vault):
    ret_bytes = (FIXTURES / "supplier-return.png").read_bytes()
    catalog_text = (FIXTURES / "catalog.csv").read_text(encoding="utf-8")

    # 1. Camera scan extraction of supplier-return.png
    scan_rec = vault.save_scan_extraction(
        "supplier-return.png",
        ret_bytes,
        "return",
        "nvidia",
        "nemotron-vl",
        {
            "document_kind": "return",
            "document_id": "RET-982",
            "document_date": "2026-11-12",
            "issuer": "Greenleaf Tea Co",
            "issuer_gstin": "27AAACG1234F1Z5",
            "invoice_total": 2880,
            "items": [
                {
                    "sku": "TEA-250",
                    "item": "Cardamom Tea 250 g",
                    "quantity": "2",
                    "unit": "carton",
                    "units_per_pack": "12",
                    "unit_cost": "120",
                    "source_excerpt": "Cardamom Tea 250 g | 2 cartons x 12 packs",
                }
            ],
        },
        ocr_text="Supplier Return Slip RET-982\nDate: 2026-11-12\nGreenleaf Tea Co\nCardamom Tea 250 g 2 cartons x 12",
    )

    # 2. Sealed case containing all 4 sample files + GSTR-2B CSV (shares supplier-return.png SHA-256!)
    from stockproof.__main__ import decode_request

    files_payload = [
        {
            "name": name,
            "kind": kind,
            "content": base64.b64encode((FIXTURES / name).read_bytes()).decode("ascii"),
        }
        for name, (kind, _) in SAMPLES.items()
    ]
    gstr_bytes = (FIXTURES / "gstr2b-sample.csv").read_bytes()
    req_payload = {
        "start": "2026-11-01",
        "end": "2026-11-16",
        "catalog": catalog_text,
        "coverage_attested": True,
        "files": files_payload,
        "gstr2b": {
            "name": "gstr2b-sample.csv",
            "content": base64.b64encode(gstr_bytes).decode("ascii"),
        },
    }
    report = decode_request(req_payload)
    uploads = [(name, kind, (FIXTURES / name).read_bytes()) for name, (kind, _) in SAMPLES.items()]
    saved, _ = vault.save(
        "Verma Flood Claim",
        uploads,
        {
            "start": "2026-11-01",
            "end": "2026-11-16",
            "catalog": catalog_text,
            "coverage_attested": True,
            "overrides": {},
            "salvage": {},
            "gstr2b": ("gstr2b-sample.csv", gstr_bytes),
        },
        report,
    )

    # 3. Shop weekly ledger entry
    shop = vault.create_shop("Verma General Store", catalog_text, sum_insured=250000, policy_number="POL-101")
    w1_bytes = (FIXTURES / "ledger" / "invoice-week1.csv").read_bytes()
    vault.add_document(shop["id"], "invoice-week1.csv", "invoice", w1_bytes, "2026-11-05")

    return scan_rec, saved, shop


def test_unified_history_deduplicates_across_scans_cases_and_ledgers_and_tracks_provenance(tmp_path):
    vault = Vault(tmp_path / "hist.sqlite3")
    scan_rec, _, _ = _populate_sample_vault(vault)

    hist = vault.document_history()
    summary = hist["summary"]
    # 4 sample files + 1 gstr2b + 1 distinct ledger CSV = 6 unique SHA-256 blobs (supplier-return.png deduplicated!)
    assert summary["total_documents"] == 6
    assert summary["total_photos"] == 1
    assert summary["total_invoices"] == 2  # supplier-invoice.pdf + invoice-week1.csv
    assert summary["total_rag_chunks"] >= 12
    assert summary["by_origin"]["scan"] == 1
    assert summary["by_origin"]["case"] == 5
    assert summary["by_origin"]["ledger"] == 1

    ret_entry = next(r for r in hist["records"] if r["file_hash"] == scan_rec["file_hash"])
    assert ret_entry["is_photo"] is True
    assert ret_entry["media_type"] == "image/png"
    assert set(ret_entry["origin_types"]) == {"scan", "case"}
    assert len(ret_entry["origins"]) == 2
    assert ret_entry["document_id"] == "RET-982"

    # Filter checks
    photos_only = vault.document_history(photos_only=True)
    assert photos_only["filtered_count"] == 1
    assert photos_only["records"][0]["file_name"] == "supplier-return.png"

    ledger_only = vault.document_history(origin="ledger")
    assert ledger_only["filtered_count"] == 1
    assert ledger_only["records"][0]["file_name"] == "invoice-week1.csv"
    assert ledger_only["records"][0]["item_count"] >= 1

    gstr_only = vault.document_history(kind="gstr2b")
    assert gstr_only["filtered_count"] == 1
    assert gstr_only["records"][0]["file_name"] == "gstr2b-sample.csv"


def test_hybrid_multilingual_rag_retrieves_exact_fuzzy_and_indian_script_queries_and_abstains(tmp_path):
    vault = Vault(tmp_path / "rag.sqlite3")
    # 1. Empty vault abstains deterministically
    empty_res = answer_history_rag("Show all invoices", vault.all_history_records(), lang_code="hi-IN", allow_llm=False)
    assert empty_res["citations"] == []
    assert empty_res["stats"]["total_documents"] == 0
    assert "\u2014" not in empty_res["reply"]

    _populate_sample_vault(vault)
    records = vault.all_history_records()
    chunks = build_rag_chunks(records)
    assert len(chunks) >= 12

    # 2. Exact document ID retrieval across all 13 Indian languages
    for lang_entry in INDIAN_LANGUAGES:
        code = lang_entry["code"]
        res = answer_history_rag("RET-982 return photo", records, lang_code=code, allow_llm=False)
        assert res["language"] == code
        assert res["rtl"] is (code == "ur-IN")
        assert len(res["citations"]) >= 1
        assert res["citations"][0]["document_id"] == "RET-982"
        assert res["citations"][0]["is_photo"] is True
        assert "RET-982" in res["reply"]
        assert "\u2014" not in res["reply"]

    # 3. Fuzzy / typo trigram query ("cardamum elaichi 250g") retrieves TEA-250 documents
    fuzzy_hits = retrieve_rag("cardamum elaichi 250g", chunks, top_k=5)
    assert len(fuzzy_hits) >= 1
    assert any("tea" in h["text"].lower() for h in fuzzy_hits)

    # 4. Cross-script Hindi, Tamil, and Urdu queries retrieve English/mixed invoice & photo records
    hi_rag = answer_history_rag("इलायची चाय की फोटो और रिटर्न दिखाओ", records, lang_code="hi-IN", allow_llm=False)
    assert any(c["is_photo"] and c["document_id"] == "RET-982" for c in hi_rag["citations"])

    ta_rag = answer_history_rag("தேயிலை புகைப்படம் காட்டு", records, lang_code="ta-IN", allow_llm=False)
    assert any(c["is_photo"] for c in ta_rag["citations"])

    ur_rag = answer_history_rag("چائے کا بل اور تصویر دکھائیں", records, lang_code="ur-IN", allow_llm=False)
    assert ur_rag["rtl"] is True
    assert len(ur_rag["citations"]) >= 1

    # 5. Completely unrelated gibberish / non-existent vendor abstains cleanly with 0 citations
    noise_res = answer_history_rag("ZetaPlutoQuantum Rocketry 999888777", records, lang_code="en-IN", allow_llm=False)
    assert noise_res["citations"] == []
    assert noise_res["stats"]["matched_documents"] == 0


def test_rag_dpdp_pii_scrubbing_before_external_llm_caller():
    sensitive_records = [
        {
            "file_hash": "a" * 64,
            "file_name": "scan-sharma-9876543210.jpg",
            "media_type": "image/jpeg",
            "is_photo": True,
            "size_bytes": 42000,
            "blob_url": f"/api/history/blob/{'a' * 64}",
            "document_kind": "invoice",
            "document_id": "VG-2048",
            "document_date": "2026-11-03",
            "issuer": "Vindhya Wholesale GSTIN 27ABCDE1234F1Z5",
            "issuer_gstin": "27ABCDE1234F1Z5",
            "invoice_total": 14400,
            "origins": ["Case: Aadhaar 4912 8834 7721 PAN ABCDE1234F"],
            "items": [
                {
                    "line": 1,
                    "sku": "TEA-250",
                    "item": "Cardamom Tea 250 g",
                    "quantity": "120",
                    "unit": "pack",
                    "factor": "1",
                    "unit_cost": "120",
                    "excerpt": "Pay UPI vindhya@paytm IFSC SBIN0001234 billing@vindhya.in",
                }
            ],
            "ocr_text": "Customer phone +91 9876543210 Aadhaar 4912 8834 7721",
            "excerpts": [],
            "last_seen_at": "2026-12-18T10:00:00Z",
        }
    ]
    captured = {}

    def spy_llm(system_prompt, messages, lang):
        captured["system"] = system_prompt
        captured["messages"] = messages
        captured["lang"] = lang
        return "Invoice VG-2048 includes 120 pack of TEA-250."

    res = answer_history_rag(
        "Find TEA-250 invoice VG-2048 for phone 9876543210 and GSTIN 27ABCDE1234F1Z5",
        sensitive_records,
        lang_code="en-IN",
        allow_llm=True,
        caller=spy_llm,
    )
    assert res["provider"] == "custom"
    assert len(res["citations"]) == 1
    sent_blob = json.dumps(captured, ensure_ascii=False)
    for secret in (
        "27ABCDE1234F1Z5",
        "9876543210",
        "4912 8834 7721",
        "ABCDE1234F",
        "vindhya@paytm",
        "SBIN0001234",
        "billing@vindhya.in",
    ):
        assert secret not in sent_blob
    assert "TEA-250" in sent_blob
    assert "VG-2048" in sent_blob


def test_http_history_blob_streaming_rag_chat_citations_and_security_guards(tmp_path):
    vault = Vault(tmp_path / "http_rag.sqlite3")
    scan_rec, saved, shop = _populate_sample_vault(vault)

    server = StockProofServer(("127.0.0.1", 0), Handler)
    server.vault = vault
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        # 1. GET /api/history + query filters
        st, hist_body = _http_call(base_url, "/api/history?photos_only=1")
        assert st == 200
        assert hist_body["filtered_count"] == 1
        photo_hash = hist_body["records"][0]["file_hash"]
        assert photo_hash == scan_rec["file_hash"]

        # 2. GET /api/history/blob/{sha256} streams byte-identical PNG with SHA-256 header
        expected_png = (FIXTURES / "supplier-return.png").read_bytes()
        st_bin, raw_png, hdrs = _http_call(base_url, f"/api/history/blob/{photo_hash}", expect_binary=True)
        assert st_bin == 200
        assert raw_png == expected_png
        assert hdrs.get("X-StockProof-SHA256") == photo_hash
        assert "image/png" in hdrs.get("Content-Type", "")

        # ?download=1 sets attachment Content-Disposition
        st_dl, _, dl_hdrs = _http_call(base_url, f"/api/history/blob/{photo_hash}?download=1", expect_binary=True)
        assert st_dl == 200
        assert "attachment;" in dl_hdrs.get("Content-Disposition", "")

        # 3. GET /api/history/item/{sha256} returns base64 content
        st_item, item_body = _http_call(base_url, f"/api/history/item/{photo_hash}")
        assert st_item == 200
        assert base64.b64decode(item_body["item"]["content"]) == expected_png

        # 4. Defense-in-depth: unreferenced orphan blob in blobs table is refused with 404
        orphan_bytes = b"orphan-unreferenced-blob"
        import hashlib
        orphan_hash = hashlib.sha256(orphan_bytes).hexdigest()
        with vault.connect() as db, db:
            db.execute("INSERT INTO blobs VALUES (?,?,?)", (orphan_hash, len(orphan_bytes), orphan_bytes))
        st_orphan, _, _ = _http_call(base_url, f"/api/history/blob/{orphan_hash}", expect_binary=True)
        assert st_orphan == 404

        # 5. Foreign Origin CSRF gate blocks /api/history, /api/history/blob, and /api/rag/query with 403
        for blocked_path, method, body in [
            ("/api/history", "GET", None),
            (f"/api/history/blob/{photo_hash}", "GET", None),
            ("/api/rag/query", "POST", {"question": "RET-982"}),
        ]:
            st_csrf, _ = _http_call(
                base_url,
                blocked_path,
                method=method,
                payload=body,
                headers={"Origin": "https://attacker.example"},
            )
            assert st_csrf == 403

        # 6. Withdraw cloud_llm_extraction consent -> POST /api/rag/query enforces local_grounded
        st_c, _ = _http_call(base_url, "/api/privacy/llm-consent", method="POST", payload={"grant": False})
        assert st_c == 200

        st_rag, rag_res = _http_call(
            base_url,
            "/api/rag/query",
            method="POST",
            payload={"question": "Show RET-982 return photo", "language": "hi-IN", "allow_llm": True},
        )
        assert st_rag == 200
        assert rag_res["llm_consent_blocked"] is True
        assert rag_res["provider"] == "local_grounded"
        assert len(rag_res["citations"]) >= 1
        assert rag_res["citations"][0]["file_hash"] == photo_hash

        # 7. POST /api/llm/chat also returns grounded RAG photo citations
        st_chat, chat_res = _http_call(
            base_url,
            "/api/llm/chat",
            method="POST",
            payload={"question": "Show photo of supplier return RET-982", "language": "en-IN", "allow_llm": False},
        )
        assert st_chat == 200
        assert any(c["file_hash"] == photo_hash and c["is_photo"] is True for c in chat_res.get("citations", []))

        # 8. Deleting scan, case, and shop prunes blobs and clears history + blob streaming
        vault.delete_scan_extraction(scan_rec["id"])
        vault.delete(saved["seal"]["case_id"])
        vault.delete_shop(shop["id"])
        st_after, hist_after = _http_call(base_url, "/api/history")
        assert st_after == 200
        assert hist_after["summary"]["total_documents"] == 0
        st_gone, _, _ = _http_call(base_url, f"/api/history/blob/{photo_hash}", expect_binary=True)
        assert st_gone == 404
    finally:
        server.shutdown()
        server.server_close()
