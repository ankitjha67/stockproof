"""Exhaustive DPDP Act 2023 consent, multi-token PII redaction, local residency, and erasure tests."""

import base64
import json
from http.client import HTTPConnection
from threading import Thread

from stockproof.__main__ import FIXTURES, Handler, StockProofServer
from stockproof.llm_vision import LLM_DATA_MINIMIZATION, ZERO_RETENTION_HEADERS, llm_status
from stockproof.redact import inspect_redaction, redact_pii
from stockproof.store import Vault, redact_export


CATALOG = (FIXTURES / "catalog.csv").read_text(encoding="utf-8")


def _api_call(port, method, path, body=None, headers=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=90)
    req_headers = {"Host": f"127.0.0.1:{port}"}
    raw_body = None
    if body is not None:
        raw_body = json.dumps(body).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    conn.request(method, path, body=raw_body, headers=req_headers)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    parsed = json.loads(data) if data else {}
    return resp.status, parsed


def test_inspect_redaction_covers_all_eight_indian_identifier_classes_without_touching_stock_data():
    sample = (
        "Vendor: Shree Kirana, GSTIN 27ABCDE1234F1Z5, Moire GSTIN 27AABCS8821M124, PAN ABCDE1234F, "
        "Aadhaar 1234 5678 9012, VID 9876-5432-1098-7654, Contiguous VID: 1122334455667788, "
        "IFSC HDFC0001234, A/c No: 50100234987612, UPI kirana.pay@paytm, Email owner@shreekirana.in, "
        "Mobile +91 98765 43210, Split 98111-22333, Hindi \u096f\u096e\u096d\u096c\u096b\u096a\u0969\u0968\u0967\u0966, "
        "STD Landline 0124-4567890 and 011 23456789 | "
        "Stock line: Inv VG-2048 | Date 2026-11-16 | SKU TEA-250 Cardamom Tea 250 g | 10 cartons x 12 packs = 120"
    )
    report = inspect_redaction(sample)
    out = report["redacted_text"]
    assert report["changed"] is True
    assert set(report["counts"]) == {"email", "upi", "gstin", "pan", "ifsc", "account", "id", "phone"}
    assert report["counts"]["gstin"] == 2
    assert report["counts"]["pan"] == 1
    assert report["counts"]["id"] == 3
    assert report["counts"]["ifsc"] == 1
    assert report["counts"]["account"] == 1
    assert report["counts"]["upi"] == 1
    assert report["counts"]["email"] == 1
    assert report["counts"]["phone"] == 5

    for secret in (
        "27ABCDE1234F1Z5", "27AABCS8821M124", "ABCDE1234F",
        "1234 5678 9012", "9876-5432-1098-7654", "1122334455667788", "7654",
        "HDFC0001234", "50100234987612", "kirana.pay@paytm", "owner@shreekirana.in",
        "98765 43210", "98111-22333", "\u096f\u096e\u096d\u096c\u096b\u096a\u0969\u0968\u0967\u0966",
        "0124-4567890", "23456789",
    ):
        assert secret not in out, f"Leaked PII token: {secret}"

    assert "Stock line: Inv VG-2048 | Date 2026-11-16 | SKU TEA-250 Cardamom Tea 250 g | 10 cartons x 12 packs = 120" in out
    assert redact_pii(sample) == out


def test_redact_export_and_masked_share_scrub_every_nested_field_and_withhold_binaries(tmp_path):
    synthetic_export = {
        "stock": [{
            "sku": "TEA-250",
            "evidence": [{
                "id": "r1",
                "source": {
                    "file": "9876543210-invoice.pdf",
                    "document_id": "INV-27ABCDE1234F1Z5",
                    "issuer": "Trader owner@kirana.in",
                    "text": "Aadhaar 1234 5678 9012 VID 9876-5432-1098-7654",
                },
                "review_note": "Confirmed with PAN ABCDE1234F",
            }],
            "salvage": {"damaged": 5, "salvageable": 0, "undamaged": 5, "note": "Inspector +91 9811122233"},
        }],
        "review": [{
            "id": "r2",
            "item": "Shorthand kirana.pay@paytm",
            "reason": "Unmatched item from 0124-4567890",
            "source": {"file": "ABCDE1234F.csv", "text": "IFSC HDFC0001234"},
            "review_note": "A/c No: 50100234987612",
        }],
        "excluded": [{
            "id": "r3",
            "item": "Late bill owner@kirana.in",
            "reason": "After cutoff 9876543210",
            "source": {"file": "late-9876543210.csv", "text": "UPI shop.vpa@okaxis"},
        }],
        "checklist": [{
            "code": "unmatched_sku",
            "severity": "blocker",
            "title": "Resolve shorthand kirana.pay@paytm",
            "detail": "Contact 9876543210 or owner@kirana.in",
        }],
        "documents": [{
            "name": "9876543210-invoice.pdf",
            "issuer": "Trader owner@kirana.in",
            "document_id": "INV-27ABCDE1234F1Z5",
            "einvoice": {"seller_gstin": "27ABCDE1234F1Z5", "irn": "ab" * 32},
        }],
        "gstr2b": {
            "file": "27ABCDE1234F1Z5-gstr2b.csv",
            "matched": [{
                "supplier_gstin": "27ABCDE1234F1Z5",
                "supplier_name": "Vendor 9876543210",
                "invoice_number": "INV-9876543210",
                "uploaded_document_id": "DOC-owner@kirana.in",
                "uploaded_file": "9876543210-invoice.pdf",
            }],
            "missing_from_uploads": [{
                "supplier_gstin": "27ABCDE1234F1Z5",
                "supplier_name": "Missing PAN ABCDE1234F",
                "invoice_number": "M-1",
            }],
            "missing_from_gstr2b": [{
                "uploaded_file": "9876543210-extra.pdf",
                "uploaded_document_id": "DOC-1234 5678 9012",
                "uploaded_issuer": "UPI extra@paytm",
            }],
        },
        "seal": {
            "title": "Verma Store 9876543210 GSTIN 27ABCDE1234F1Z5",
            "seal": "c" * 64,
            "inputs": {
                "catalog": "sku,name,base_unit,aliases\nTEA-250,Tea,pack,alias owner@kirana.in",
                "files": [{"name": "9876543210-invoice.pdf", "kind": "invoice", "hash": "d" * 64}],
                "gstr2b": {"name": "27ABCDE1234F1Z5-gstr2b.csv", "hash": "e" * 64},
                "overrides": {"r1": {"sku": "TEA-250", "note": "PAN ABCDE1234F"}},
                "salvage": {"TEA-250": {"damaged": 5, "salvageable": 0, "undamaged": 5, "note": "9811122233"}},
            },
        },
    }
    masked = redact_export(synthetic_export)
    dumped = json.dumps(masked)
    for secret in (
        "9876543210", "9811122233", "0124-4567890", "27ABCDE1234F1Z5", "ABCDE1234F",
        "1234 5678 9012", "9876-5432-1098-7654", "HDFC0001234", "50100234987612",
        "owner@kirana.in", "kirana.pay@paytm", "shop.vpa@okaxis", "extra@paytm", "ab" * 32,
    ):
        assert secret not in dumped, f"redact_export leaked {secret}"

    # Verify HTTP end-to-end including surveyor comment scrubbing and status-only /verify/{seal}
    vault = Vault(tmp_path / "dpdp.sqlite3")
    server = StockProofServer(("127.0.0.1", 0), Handler)
    server.vault = vault
    port = server.server_port
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        csv_bytes = (
            "document_id,issuer,date,item,quantity,unit\n"
            "INV-PII9,Supplier 9876543210 GSTIN 27ABCDE1234F1Z5,2026-11-10,Cardamom Tea 250 g,10,packs\n"
        ).encode("utf-8")
        st, saved = _api_call(port, "POST", "/api/cases", {
            "title": "Shop 9876543210 owner@kirana.in",
            "start": "2026-11-01",
            "end": "2026-11-16",
            "catalog": CATALOG,
            "coverage_attested": True,
            "files": [{"name": "9876543210-bill.csv", "kind": "invoice", "content": base64.b64encode(csv_bytes).decode()}],
        })
        assert st == 200
        case_id = saved["saved"]["seal"]["case_id"]
        seal = saved["saved"]["seal"]["seal"]
        row_id = saved["saved"]["stock"][0]["evidence"][0]["id"]

        # Unconsented share rejected with 400
        st_unconsented, _ = _api_call(port, "POST", f"/api/cases/{case_id}/shares", {
            "expires_hours": 12, "consent_confirmed": False, "redact_pii": True,
        })
        assert st_unconsented == 400

        st_share, share = _api_call(port, "POST", f"/api/cases/{case_id}/shares", {
            "expires_hours": 12, "consent_confirmed": True, "redact_pii": True,
        })
        assert st_share == 200
        tok = share["token"]

        # Add a surveyor comment containing raw PII and confirm masked open_share scrubs comments too
        st_c, _ = _api_call(port, "POST", f"/api/shares/{tok}/comments", {
            "row_id": row_id,
            "decision": "queried",
            "reviewer": "Surveyor 9811122233",
            "comment": "Verify GSTIN 27ABCDE1234F1Z5 and Aadhaar 1234 5678 9012",
        })
        assert st_c == 200

        st_open, opened = _api_call(port, "GET", f"/api/shares/{tok}")
        assert st_open == 200
        raw_opened = json.dumps(opened)
        for secret in ("9876543210", "owner@kirana.in", "27ABCDE1234F1Z5", "9811122233", "1234 5678 9012"):
            assert secret not in raw_opened, f"Masked share leaked {secret}"

        # Seal registry returns strictly status metadata and zero PII or stock data
        st_seal, seal_res = _api_call(port, "GET", f"/verify/{seal}")
        assert st_seal == 200
        assert set(seal_res.keys()) == {"registered", "seal", "version", "sealed_at", "status"}
        assert seal_res["registered"] is True and seal_res["version"] == 1
    finally:
        server.shutdown()
        server.server_close()


def test_workspace_llm_consent_withdrawal_blocks_external_llm_and_enforces_zero_retention_headers(tmp_path, monkeypatch):
    import stockproof.__main__ as main_mod

    assert ZERO_RETENTION_HEADERS == {
        "X-Data-Retention": "none",
        "X-No-Store": "true",
        "Cache-Control": "no-store",
    }
    status_meta = llm_status()
    assert status_meta["data_minimization"] == LLM_DATA_MINIMIZATION
    assert "sqlite_vault_db" in status_meta["data_minimization"]["never_sent"]
    assert "reconciliation_balances" in status_meta["data_minimization"]["never_sent"]

    def forbid_external_llm(*_args, **_kwargs):
        raise AssertionError("External LLM must never be invoked when cloud_llm_extraction consent is withdrawn")

    monkeypatch.setattr(main_mod, "extract_scan_with_llm", forbid_external_llm)

    vault = Vault(tmp_path / "llm-consent.sqlite3")
    server = StockProofServer(("127.0.0.1", 0), Handler)
    server.vault = vault
    port = server.server_port
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        # Withdraw external LLM extraction consent
        st_w, w_res = _api_call(port, "POST", "/api/privacy/llm-consent", {"grant": False})
        assert st_w == 200 and w_res["allowed"] is False and w_res["state"] == "withdrawn"

        # Even if client passes allow_llm=True, server blocks external LLM and runs offline RapidOCR!
        ret_b64 = base64.b64encode((FIXTURES / "supplier-return.png").read_bytes()).decode("ascii")
        st_scan, scan_res = _api_call(port, "POST", "/api/scans", {
            "name": "supplier-return.png", "content": ret_b64, "allow_llm": True,
        })
        assert st_scan == 200
        assert scan_res["llm_consent_blocked"] is True
        assert scan_res["scan"]["provider"] == "local_ocr_only"
        assert scan_res["scan"]["item_count"] >= 1

        # Re-grant consent and verify overview reflects active grant
        st_g, g_res = _api_call(port, "POST", "/api/privacy/llm-consent", {"grant": True})
        assert st_g == 200 and g_res["allowed"] is True and g_res["state"] == "granted"
        st_ov, ov = _api_call(port, "GET", "/api/privacy/overview")
        assert st_ov == 200 and ov["cloud_llm_consent"]["allowed"] is True
    finally:
        server.shutdown()
        server.server_close()


def test_dpdp_global_share_revocation_scan_purge_and_complete_vault_erasure_with_secure_delete(tmp_path):
    db_file = tmp_path / "erasure.sqlite3"
    vault = Vault(db_file)
    server = StockProofServer(("127.0.0.1", 0), Handler)
    server.vault = vault
    port = server.server_port
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        # Foreign Origin / Host rejected on all DPDP privacy endpoints
        for method, route in (
            ("GET", "/api/privacy/overview"),
            ("POST", "/api/privacy/redact-preview"),
            ("POST", "/api/privacy/llm-consent"),
            ("POST", "/api/privacy/revoke-all-shares"),
            ("POST", "/api/privacy/purge-scans"),
            ("POST", "/api/privacy/erase-all"),
        ):
            st_forbid, _ = _api_call(port, method, route, {"text": "x"}, headers={"Origin": "https://evil.example"})
            assert st_forbid == 403, route

        secret_marker = "UNIQUE_ERASE_SECRET_MARKER_994411"
        csv_bytes = (
            "document_id,issuer,date,item,quantity,unit\n"
            f"INV-ERASE1,{secret_marker},2026-11-10,Cardamom Tea 250 g,10,packs\n"
        ).encode("utf-8")
        _, saved1 = _api_call(port, "POST", "/api/cases", {
            "title": f"Case One {secret_marker}",
            "start": "2026-11-01",
            "end": "2026-11-16",
            "catalog": CATALOG,
            "coverage_attested": True,
            "files": [{"name": "erase.csv", "kind": "invoice", "content": base64.b64encode(csv_bytes).decode()}],
        })
        case1 = saved1["saved"]["seal"]["case_id"]
        _, share1 = _api_call(port, "POST", f"/api/cases/{case1}/shares", {"expires_hours": 24, "consent_confirmed": True})

        _, shop = _api_call(port, "POST", "/api/shops", {"name": f"Shop {secret_marker}", "catalog": CATALOG})
        _api_call(port, "POST", f"/api/shops/{shop['id']}/documents", {
            "name": "ledger.csv", "kind": "invoice", "date": "2026-11-10",
            "content": base64.b64encode(csv_bytes).decode(),
        })

        ret_b64 = base64.b64encode((FIXTURES / "supplier-return.png").read_bytes()).decode("ascii")
        _api_call(port, "POST", "/api/scans", {"name": "scan.png", "content": ret_b64, "allow_llm": False})

        assert secret_marker.encode("utf-8") in db_file.read_bytes()

        _, ov = _api_call(port, "GET", "/api/privacy/overview")
        assert ov["residency"]["secure_delete_pragma"] is True
        assert ov["residency"]["cloud_vault_storage"] is False
        assert ov["counts"]["cases"] == 1 and ov["counts"]["shops"] == 1 and ov["counts"]["stored_scans"] == 1
        assert ov["counts"]["active_shares"] == 1 and ov["counts"]["active_consents"] == 1

        # 1. Global share revocation & consent withdrawal
        st_rev, rev_res = _api_call(port, "POST", "/api/privacy/revoke-all-shares", {})
        assert st_rev == 200 and rev_res["revoked_shares"] == 1 and rev_res["withdrawn_consents"] == 1
        st_dead, _ = _api_call(port, "GET", f"/api/shares/{share1['token']}")
        assert st_dead == 404

        # 2. Purge scan archive without touching saved cases or shops
        st_purge, purge_res = _api_call(port, "POST", "/api/privacy/purge-scans", {})
        assert st_purge == 200 and purge_res["purged_scans"] == 1 and purge_res["pruned_blobs"] == 1
        _, ov_after_purge = _api_call(port, "GET", "/api/privacy/overview")
        assert ov_after_purge["counts"]["stored_scans"] == 0 and ov_after_purge["counts"]["cases"] == 1

        # 3. Complete local vault erasure requires exact phrase and physically purges SQLite bytes via secure_delete + VACUUM
        st_bad_erase, _ = _api_call(port, "POST", "/api/privacy/erase-all", {"confirm": "wrong"})
        assert st_bad_erase == 400

        st_erase, erase_res = _api_call(port, "POST", "/api/privacy/erase-all", {"confirm": "ERASE LOCAL VAULT", "double_confirm": True})
        assert st_erase == 200 and erase_res["erased"] is True
        assert erase_res["cases_erased"] == 1 and erase_res["shops_erased"] == 1

        _, ov_empty = _api_call(port, "GET", "/api/privacy/overview")
        assert ov_empty["counts"]["cases"] == 0
        assert ov_empty["counts"]["shops"] == 0
        assert ov_empty["counts"]["stored_blobs"] == 0
        assert ov_empty["counts"]["active_consents"] == 0
        assert vault.integrity_check()["ok"] is True
        # Confirm secret bytes were physically wiped from the compacted SQLite file on disk!
        assert secret_marker.encode("utf-8") not in db_file.read_bytes()
    finally:
        server.shutdown()
        server.server_close()
