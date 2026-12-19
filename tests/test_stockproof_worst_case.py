"""Hardened worst-case end-to-end tests across scanning, LLM/OCR fallbacks, 50-file scale, vault, bundles and security."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PIL import Image
from pypdf import PdfWriter
import pytest

import stockproof.documents as doc_mod
from stockproof.documents import DocumentError, MAX_FILE_BYTES
import stockproof.llm_vision as llm_mod
from stockproof.llm_vision import extract_scan_with_llm, normalize_gstin, sanitize_llm_payload
from stockproof.__main__ import MAX_FILES, Handler, StockProofServer, parse_request, run_reconcile
from stockproof.reconcile import reconcile
from stockproof.store import Vault


FULL_6_SKU_CATALOG = """sku,name,base_unit,aliases
TEA-250,Cardamom Tea 250g,pack,Cardamom Tea 250 g|Tea 250g
SOAP-100,Lemon Soap 100g,pack,Lemon Soap 100 g|Soap 100g
OIL-1L,Mustard Oil 1L,bottle,Mustard Oil 1 L
RICE-1KG,Basmati Rice 1kg,bag,Basmati Rice 1 kg
BISC-200,Glucose Biscuits 200g,pack,Glucose Biscuits 200 g
BROOM-01,Small Coconut Broom,piece,Coconut Broom
"""

SCAN_PACK_DIR = Path(__file__).resolve().parent.parent / "output" / "scan-pack"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "stockproof" / "fixtures"


@pytest.fixture
def isolated_env(monkeypatch):
    """Prevent live .env keys or live network LLM calls during deterministic worst-case tests."""
    monkeypatch.setattr(llm_mod, "load_local_dotenv", lambda *a, **k: 0)
    for spec in llm_mod.PROVIDERS:
        for env_name in spec["env_keys"]:
            monkeypatch.delenv(env_name, raising=False)
    monkeypatch.delenv("STOCKPROOF_OCR_LLM_FALLBACK", raising=False)
    doc_mod._LLM_DOC_CACHE.clear()


@pytest.fixture
def live_server(tmp_path, isolated_env):
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = Vault(tmp_path / "worst_case.sqlite3")
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", httpd
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def http_json(root: str, path: str, body: object = None, *, method: str | None = None, headers: dict | None = None):
    raw = json.dumps(body).encode("utf-8") if body is not None else None
    req = Request(
        root + path,
        data=raw,
        method=method or ("POST" if raw is not None else "GET"),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8")), resp.status


def http_status(root: str, path: str, body: object = None, **kwargs) -> int:
    try:
        _, code = http_json(root, path, body, **kwargs)
        return code
    except HTTPError as err:
        return err.code


def make_csv(name: str, kind: str, doc_id: str, issuer: str, dt: str, rows: list[tuple[str, str, str, str, str]]):
    has_mov = kind == "return"
    header = "document_id,issuer,date,item,quantity,unit,units_per_pack,unit_cost" + (",movement" if has_mov else "")
    lines = [header]
    for item, qty, unit, factor, cost in rows:
        suffix = ",supplier_return" if has_mov else ""
        lines.append(f"{doc_id},{issuer},{dt},{item},{qty},{unit},{factor},{cost}{suffix}")
    return name, kind, ("\n".join(lines) + "\n").encode("utf-8")


# 1. GSTIN Camera-Moire Normalization & Ambiguity Guard
def test_gstin_camera_moire_normalization_and_ocr_corroboration():
    # Pos-14 '2' -> 'Z' (Indian GSTIN position 14 is structurally always 'Z')
    assert normalize_gstin("27AABCS8821M124") == "27AABCS8821M1Z4"
    # Valid 15-char GSTIN untouched
    assert normalize_gstin("27AABCG1234F1Z5") == "27AABCG1234F1Z5"
    # 16-char 1-letter insertion corrected when unique OCR 15-char GSTIN corroborates
    assert normalize_gstin("27AABACK5678L1Z2", ocr_text="Seller GSTIN: 27AABCK5678L1Z2") == "27AABCK5678L1Z2"
    # 14-char 1-letter deletion corrected when unique OCR 15-char GSTIN corroborates
    assert normalize_gstin("27AABCK56781Z2", ocr_text="GSTIN 27AABCK5678L1Z2") == "27AABCK5678L1Z2"
    # If TWO different 15-char OCR GSTINs could match, abstain rather than guessing
    ambiguous_ocr = "GSTIN 27AABCK5678L1Z2 and Buyer 27AABBK5678L1Z2"
    assert normalize_gstin("27AABK5678L1Z2", ocr_text=ambiguous_ocr) == "27AABK5678L1Z2"

    cleaned = sanitize_llm_payload(
        {"document_kind": "invoice", "issuer_gstin": "27aabcs8821m124", "buyer_gstin": "27AABAV4321K1Z9", "items": []},
        ocr_text="Buyer GSTIN: 27AABCV4321K1Z9",
    )
    assert cleaned["issuer_gstin"] == "27AABCS8821M1Z4"


# 2. Multi-Provider 5-Tier Cascade Failure Modes -> Local Two-Pass OCR Fallback
def test_llm_5_tier_total_blackout_rate_limit_malformed_json_and_local_fallback(live_server, monkeypatch):
    root, httpd = live_server
    secret_key = "nvapi-SUPER-SECRET-DO-NOT-LEAK-999"
    monkeypatch.setenv("NVIDIA_API_KEY", secret_key)

    calls = []

    def failing_openai_compat(spec, data, mime_type, ocr_text, model, *, include_image=True):
        calls.append((spec["id"], model, include_image))
        if len(calls) == 1:
            raise RuntimeError(f"HTTP 429 Too Many Requests (auth={secret_key})")
        if len(calls) == 2:
            raise TimeoutError("Vision endpoint timed out after 95s")
        return "```json\n{\"broken_json\": [1, 2, "  # Truncated malformed JSON

    monkeypatch.setattr(llm_mod, "_call_openai_protocol", failing_openai_compat)
    monkeypatch.setattr(
        llm_mod,
        "probe_provider",
        lambda spec, **kw: {
            "provider": spec["id"],
            "name": spec["name"],
            "ok": True,
            "latency_ms": 10.0,
            "total_models": 3,
            "vision_models": ["vis-primary", "vis-secondary"],
            "text_models": ["txt-primary"],
            "selected_vision": "vis-primary",
            "selected_text": "txt-primary",
            "error": None,
        },
    )

    # When every LLM tier fails (429, timeout, truncated JSON), extract_scan_with_llm returns mode='failed' with scrubbed errors
    sample_png = (FIXTURES_DIR / "supplier-return.png").read_bytes()
    failed_res = extract_scan_with_llm("supplier-return.png", sample_png, ocr_text="Return RET-1")
    assert failed_res["mode"] == "failed" and failed_res["extracted"] is None
    assert len(calls) >= 3
    assert secret_key not in json.dumps(failed_res)

    # And POST /api/scans falls back gracefully to deterministic local two-pass OCR and saves to SQLite!
    res, code = http_json(
        root,
        "/api/scans",
        {"name": "supplier-return.png", "content": base64.b64encode(sample_png).decode("ascii"), "allow_llm": True},
    )
    assert code == 200
    assert res["scan"]["provider"] == "local_ocr_only"
    assert res["scan"]["item_count"] >= 1
    assert secret_key not in json.dumps(res)
    assert len(httpd.vault.list_scan_extractions()) == 1


# 3. Adversarial / Hallucinating LLM Outputs Never Produce False Stock
def test_adversarial_llm_hallucinations_never_produce_false_stock(isolated_env, monkeypatch):
    monkeypatch.setenv("STOCKPROOF_OCR_LLM_FALLBACK", "1")
    monkeypatch.setattr(llm_mod, "llm_status", lambda: {"configured": True, "providers": [{"id": "nvidia"}]})

    def malicious_llm(file_name, data, *, ocr_text="", provider_filter=None):
        return {
            "ok": True,
            "provider": "nvidia",
            "provider_name": "NVIDIA NIM",
            "model": "mock-vl",
            "mode": "vision+ocr",
            "latency_ms": 12.0,
            "fallback_used": False,
            "attempts": [],
            "extracted": sanitize_llm_payload(
                {
                    "document_kind": "DROP TABLE versions;--",
                    "document_id": "ADV-666",
                    "document_date": "2026-11-10",
                    "issuer": "=CMD|'/C calc'!A0",
                    "items": [
                        {"item": "Cardamom Tea 250g", "quantity": "-50", "unit": "packs", "units_per_pack": "1", "confidence": 0.99},
                        {"item": "Cardamom Tea 250g", "quantity": "2.75", "unit": "packs", "units_per_pack": "1", "confidence": 0.99},
                        {"item": "Cardamom Tea 250g", "quantity": "99999999", "unit": "packs", "units_per_pack": "1", "confidence": 0.99},
                        {"item": "Lemon Soap 100g", "quantity": "4", "unit": "cartons", "units_per_pack": "", "confidence": 0.99},
                        {"item": "<script>alert('xss')</script>", "quantity": "5", "unit": "packs", "units_per_pack": "1", "confidence": 0.99},
                    ],
                },
                ocr_text="",
            ),
        }

    monkeypatch.setattr(llm_mod, "extract_scan_with_llm", malicious_llm)
    # Create a blank white PNG so local OCR finds 0 rows and triggers LLM fallback
    buf = io.BytesIO()
    Image.new("RGB", (240, 120), (255, 255, 255)).save(buf, format="PNG")
    blank_png = buf.getvalue()

    report = reconcile(
        [("adversarial.png", "invoice", blank_png)],
        FULL_6_SKU_CATALOG,
        "2026-11-01",
        "2026-11-16",
        True,
        allow_cloud_llm=True,
    )
    assert report["counted_rows"] == 0
    assert report["status"] == "provisional"
    assert all(s["purchased"] == 0 for s in report["stock"])
    assert len(report["review"]) >= 5


# 4. Corrupt, Empty, Oversize, Disguised, Blank, Encrypted & >8-Page Inputs
def test_corrupt_empty_oversize_disguised_and_blank_scans_handled_safely(live_server):
    root, _ = live_server

    # Empty, bad base64, and >6 MB rejected with 400 on /api/scans
    assert http_status(root, "/api/scans", {"name": "empty.jpg", "content": ""}) == 400
    assert http_status(root, "/api/scans", {"name": "bad.jpg", "content": "%%%not-base64%%%"}) == 400
    huge_b64 = "A" * (((MAX_FILE_BYTES + 1024) * 4 // 3) + 8)
    assert http_status(root, "/api/scans", {"name": "huge.jpg", "content": huge_b64}) == 400
    assert http_status(root, "/api/scans", {"name": "evil.exe", "content": base64.b64encode(b"MZ1234").decode()}) == 400

    # Pitch-black JPEG, 1x1 white PNG, corrupt JPEG, encrypted PDF, 9-page PDF in /api/reconcile -> held cleanly, never 500
    black_buf = io.BytesIO()
    Image.new("RGB", (320, 240), (0, 0, 0)).save(black_buf, format="JPEG")
    tiny_buf = io.BytesIO()
    Image.new("RGB", (1, 1), (255, 255, 255)).save(tiny_buf, format="PNG")

    enc_pdf = PdfWriter()
    enc_pdf.add_blank_page(width=200, height=200)
    enc_pdf.encrypt("locked")
    enc_buf = io.BytesIO()
    enc_pdf.write(enc_buf)

    nine_pdf = PdfWriter()
    for _ in range(9):
        nine_pdf.add_blank_page(width=200, height=200)
    nine_buf = io.BytesIO()
    nine_pdf.write(nine_buf)

    files = [
        {"name": "black.jpg", "kind": "invoice", "content": base64.b64encode(black_buf.getvalue()).decode()},
        {"name": "tiny.png", "kind": "invoice", "content": base64.b64encode(tiny_buf.getvalue()).decode()},
        {"name": "corrupt.jpg", "kind": "invoice", "content": base64.b64encode(b"\xff\xd8\xff\xe0corrupt").decode()},
        {"name": "locked.pdf", "kind": "invoice", "content": base64.b64encode(enc_buf.getvalue()).decode()},
        {"name": "nine-pages.pdf", "kind": "invoice", "content": base64.b64encode(nine_buf.getvalue()).decode()},
    ]
    res, code = http_json(
        root,
        "/api/reconcile",
        {
            "files": files,
            "catalog": FULL_6_SKU_CATALOG,
            "start": "2026-11-01",
            "end": "2026-11-16",
            "coverage_attested": True,
        },
    )
    assert code == 200
    assert res["counted_rows"] == 0
    assert all(d["status"] == "held" for d in res["documents"])


# 5. All 10 Realistic Vendor Invoices End-to-End (OCR + QR + 2-Page PDF + Tally CSV + Hindi + Return + Adversarial #10)
@pytest.mark.skipif(not SCAN_PACK_DIR.is_dir(), reason="Scan pack directory not generated")
def test_all_10_realistic_vendor_invoices_e2e_reconciliation_gstr2b_salvage_and_bundle(tmp_path, isolated_env):
    opening = make_csv(
        "00-opening-count.csv",
        "opening",
        "OPEN-2026-11",
        "Verma General Store",
        "2026-11-01",
        [
            ("Cardamom Tea 250g", "20", "pack", "1", ""),
            ("Lemon Soap 100g", "15", "pack", "1", ""),
            ("Mustard Oil 1L", "10", "bottle", "1", ""),
            ("Basmati Rice 1kg", "12", "bag", "1", ""),
            ("Glucose Biscuits 200g", "30", "pack", "1", ""),
            ("Small Coconut Broom", "5", "piece", "1", ""),
        ],
    )
    pack_specs = [
        ("01-a4-gst-wholesale-invoice.png", "invoice"),
        ("02-landscape-distributor-bill.png", "invoice"),
        ("03-narrow-thermal-pos-slip.png", "invoice"),
        ("04-einvoice-qr-tax-invoice.png", "invoice"),
        ("05-mobile-photo-tilted-shadow.jpg", "invoice"),
        ("06-compact-challan-return-slip.png", "return"),
        ("07-hindi-devanagari-bill.png", "invoice"),
        ("08-multipage-text-invoice.pdf", "invoice"),
        ("09-tally-purchase-export.csv", "invoice"),
        ("10-adversarial-missing-factor-and-shorthand.png", "invoice"),
    ]
    uploads = [opening]
    for fname, expected_kind in pack_specs:
        raw = (SCAN_PACK_DIR / fname).read_bytes()
        uploads.append((fname, expected_kind, raw))

    gstr2b_raw = (FIXTURES_DIR / "gstr2b-sample.csv").read_bytes()
    report = reconcile(
        uploads,
        FULL_6_SKU_CATALOG,
        "2026-11-01",
        "2026-11-16",
        True,
        gstr2b=("gstr2b-sample.csv", gstr2b_raw),
    )

    docs_by_name = {d["name"]: d for d in report["documents"]}
    # 08 2-page PDF read all 4 rows across both pages
    assert docs_by_name["08-multipage-text-invoice.pdf"]["status"] == "read"
    assert docs_by_name["08-multipage-text-invoice.pdf"]["rows"] == 4
    # 09 TallyPrime CSV alias headers parsed all 3 rows
    assert docs_by_name["09-tally-purchase-export.csv"]["status"] == "read"
    assert docs_by_name["09-tally-purchase-export.csv"]["rows"] == 3
    # 04 e-invoice IRP QR decoded and cross-checked
    einv = docs_by_name["04-einvoice-qr-tax-invoice.png"].get("einvoice")
    assert einv is not None and einv["status"] in {"payload_matched", "qr_checked_unverified_signature", "verified"}
    # 06 pink return challan subtracted return quantities
    stock_by_sku = {s["sku"]: s for s in report["stock"]}
    assert stock_by_sku["TEA-250"]["returns"] == 12
    assert stock_by_sku["SOAP-100"]["returns"] == 20
    # 10 adversarial yellow memo pad held JH-BDL shorthand AND held 3 cartons of Lemon Soap missing pack factor!
    shorthand_issues = [r for r in report["review"] if r.get("item") == "JH-BDL"]
    missing_factor_issues = [r for r in report["review"] if "units-per-pack" in r.get("reason", "")]
    assert len(shorthand_issues) == 1 and shorthand_issues[0]["resolution"] == "confirm_sku"
    assert len(missing_factor_issues) == 1
    # GSTR-2B cross-check matched KD-9012 and warned on missing GSTR-2B invoices without changing stock
    assert report["gstr2b"]["matched_count"] >= 1
    assert any(c["code"] == "gstr2b_missing_invoice" for c in report["checklist"])

    # Confirm manual override on JH-BDL -> BROOM-01 + apply salvage split on BROOM-01 + seal & round-trip ZIP bundle!
    jh_id = shorthand_issues[0]["id"]
    overrides = {jh_id: {"sku": "BROOM-01", "note": "Local Kolhapur code for coconut broom"}}
    r2 = reconcile(
        uploads,
        FULL_6_SKU_CATALOG,
        "2026-11-01",
        "2026-11-16",
        True,
        overrides=overrides,
        gstr2b=("gstr2b-sample.csv", gstr2b_raw),
    )
    broom_sku = next(s for s in r2["stock"] if s["sku"] == "BROOM-01")
    broom_bal = broom_sku["balance"]
    assert broom_bal == 5 + broom_sku["purchases"] and any(e["source"]["document_id"] == "SLT-909" for e in broom_sku["evidence"])
    salvage = {"BROOM-01": {"damaged": 8, "salvageable": 5, "undamaged": broom_bal - 13, "note": "Wet bristles"}}

    vault = Vault(tmp_path / "full10.sqlite3")
    args = {
        "catalog": FULL_6_SKU_CATALOG,
        "start": "2026-11-01",
        "end": "2026-11-16",
        "coverage_attested": True,
        "overrides": overrides,
        "salvage": salvage,
        "gstr2b": ("gstr2b-sample.csv", gstr2b_raw),
    }
    final_rep = run_reconcile(uploads, args)
    saved, created = vault.save("All 10 Vendor Invoices", uploads, args, final_rep)
    assert created and saved["seal"]["version"] == 1
    _, zip_bytes = vault.export_case_bundle(saved["seal"]["case_id"], 1)

    fresh_vault = Vault(tmp_path / "restored10.sqlite3")
    ver = fresh_vault.verify_bundle(zip_bytes)
    assert ver["intact"] and ver["originals_checked"] == 12
    unpacked = fresh_vault.unpack_bundle(zip_bytes)
    assert len(unpacked["files"]) == 11 and unpacked["salvage"]["BROOM-01"]["damaged"] == 8


# 6. 50-File Max-Scale Case Sealing, Bundle Round-Trip, and 51st File Rejection
def test_50_file_max_scale_case_sealing_bundle_roundtrip_and_51_file_rejection(tmp_path):
    assert MAX_FILES == 50
    files_payload = []
    # File 1: Opening count (100 packs)
    op_name, op_kind, op_raw = make_csv(
        "open.csv", "opening", "OPEN-50", "Verma Store", "2026-11-01", [("Cardamom Tea 250g", "100", "pack", "1", "")]
    )
    files_payload.append({"name": op_name, "kind": op_kind, "content": base64.b64encode(op_raw).decode()})
    # Files 2..48: 47 distinct purchase invoices (+10 packs each = +470)
    for idx in range(1, 48):
        day = f"2026-11-{(idx % 20) + 2:02d}"
        nm, kd, rw = make_csv(
            f"inv-{idx:02d}.csv", "invoice", f"INV-SCALE-{idx:03d}", f"Vendor {idx}", day,
            [("Cardamom Tea 250g", "10", "pack", "1", "125")],
        )
        files_payload.append({"name": nm, "kind": kd, "content": base64.b64encode(rw).decode()})
    # File 49: Sales register (-70 packs)
    s_name, s_kind, s_raw = make_csv(
        "sales.csv", "sale", "POS-50", "Verma Store", "2026-11-24", [("Cardamom Tea 250g", "70", "pack", "1", "")]
    )
    files_payload.append({"name": s_name, "kind": s_kind, "content": base64.b64encode(s_raw).decode()})
    # File 50: Supplier return (-25 packs)
    r_name, r_kind, r_raw = make_csv(
        "ret.csv", "return", "RET-50", "Vendor 1", "2026-11-25", [("Cardamom Tea 250g", "25", "pack", "1", "")]
    )
    files_payload.append({"name": r_name, "kind": r_kind, "content": base64.b64encode(r_raw).decode()})
    assert len(files_payload) == 50

    req = {
        "files": files_payload,
        "catalog": FULL_6_SKU_CATALOG,
        "start": "2026-11-01",
        "end": "2026-11-26",
        "coverage_attested": True,
    }
    uploads, args = parse_request(req)
    rep = run_reconcile(uploads, args)
    assert rep["status"] == "reconciled"
    tea = next(s for s in rep["stock"] if s["sku"] == "TEA-250")
    assert tea["balance"] == 100 + 470 - 70 - 25  # 475 exact

    v = Vault(tmp_path / "scale50.sqlite3")
    saved, _ = v.save("50-File Claim Pack", uploads, args, rep)
    _, bundle = v.export_case_bundle(saved["seal"]["case_id"], 1)
    ver = v.verify_bundle(bundle)
    assert ver["intact"] and ver["originals_checked"] == 50 and ver["registered"]
    assert v.integrity_check()["ok"]

    # 51st file must be rejected cleanly
    extra = make_csv("inv-51.csv", "invoice", "INV-999", "Vendor X", "2026-11-25", [("Cardamom Tea 250g", "1", "pack", "1", "125")])
    req_51 = {**req, "files": [*files_payload, {"name": extra[0], "kind": extra[1], "content": base64.b64encode(extra[2]).decode()}]}
    with pytest.raises(DocumentError, match="50"):
        parse_request(req_51)


# 7. Duplicate Conflict Matrix, Negative Closing Balance, and Missing-Opening Valuation Guard
def test_duplicate_conflict_matrix_negative_balance_and_missing_opening_cover_guard(tmp_path):
    _, _, inv_a = make_csv("a.csv", "invoice", "DUP-100", "Acme Traders", "2026-11-05", [("Cardamom Tea 250g", "10", "pack", "1", "125")])
    # Different bytes, same (kind, issuer, doc_id) -> BOTH held!
    _, _, inv_a_variant = make_csv("a-edited.csv", "invoice", "DUP-100", "Acme Traders", "2026-11-05", [("Cardamom Tea 250g", "99", "pack", "1", "125")])
    # Identical bytes assigned conflicting kinds (invoice vs return) -> BOTH held!
    _, _, cross_bytes = make_csv("c1.csv", "invoice", "CROSS-1", "Beta Co", "2026-11-06", [("Lemon Soap 100g", "5", "pack", "1", "32")])
    # Valid opening (10) + excessive sale (25) -> negative balance (-15) flagged provisional!
    op = make_csv("op.csv", "opening", "OP-1", "Shop", "2026-11-01", [("Mustard Oil 1L", "10", "bottle", "1", "")])
    sl = make_csv("sl.csv", "sale", "SL-1", "Shop", "2026-11-08", [("Mustard Oil 1L", "25", "bottle", "1", "")])

    rep = reconcile(
        [
            ("a.csv", "invoice", inv_a),
            ("a-edited.csv", "invoice", inv_a_variant),
            ("c1.csv", "invoice", cross_bytes),
            ("c2.csv", "return", cross_bytes),
            op,
            sl,
        ],
        FULL_6_SKU_CATALOG,
        "2026-11-01",
        "2026-11-10",
        True,
    )
    assert rep["status"] == "provisional"
    statuses = {d["name"]: d["status"] for d in rep["documents"]}
    assert statuses["a.csv"] == "held" and statuses["a-edited.csv"] == "held"
    assert statuses["c1.csv"] == "held" and statuses["c2.csv"] == "held"
    oil = next(s for s in rep["stock"] if s["sku"] == "OIL-1L")
    assert oil["balance"] == -15
    codes = {c["code"] for c in rep["checklist"]}
    assert "duplicate_conflict" in codes and "negative_balance" in codes

    # Stock Ledger Cover Check MUST NEVER value a SKU whose opening balance is missing!
    v = Vault(tmp_path / "cover_guard.sqlite3")
    shop = v.create_shop("No Opening Shop", FULL_6_SKU_CATALOG, sum_insured=50000)
    v.add_document(shop["id"], "a.csv", "invoice", inv_a, "2026-11-05")
    cover = v.cover_check(shop["id"], "2026-11-10")
    assert cover["adequacy"] == "unknown"
    tea_item = next(i for i in cover["items"] if i["sku"] == "TEA-250")
    assert tea_item["balance"] is None and tea_item["value"] is None and cover["stock_value"] is None


# 8. Salvage Split & Override Boundary Rejections
@pytest.mark.parametrize("bad_salvage", [
    {"TEA-250": {"damaged": 10, "salvageable": 10, "undamaged": 10}},  # sum 30 != 20
    {"TEA-250": {"damaged": -1, "salvageable": 1, "undamaged": 20}},   # negative
    {"TEA-250": {"damaged": True, "salvageable": 0, "undamaged": 19}}, # boolean
    {"TEA-250": {"damaged": 5.5, "salvageable": 4.5, "undamaged": 10}}, # float
    {"TEA-250": {"damaged": 5, "salvageable": 5, "undamaged": 10, "note": "bad\u202enote"}}, # bidi override char
    {"SOAP-100": {"damaged": 5, "salvageable": 0, "undamaged": 5}},    # SOAP-100 has no opening balance -> balance is None!
])
def test_salvage_worst_case_rejections(bad_salvage):
    op = make_csv("op.csv", "opening", "OP-S", "Shop", "2026-11-01", [("Cardamom Tea 250g", "20", "pack", "1", "")])
    inv = make_csv("inv.csv", "invoice", "IN-S", "Vendor", "2026-11-03", [("Lemon Soap 100g", "10", "pack", "1", "32")])
    with pytest.raises(DocumentError):
        reconcile([op, inv], FULL_6_SKU_CATALOG, "2026-11-01", "2026-11-10", True, salvage=bad_salvage)


# 9. Concurrent Multi-Thread Scans, Case Saves, Ledger Uploads, and Surveyor Comments
def test_concurrent_scans_cases_ledger_and_shares_under_contention(live_server):
    root, httpd = live_server
    shop, _ = http_json(root, "/api/shops", {"name": "Contention Kirana", "catalog": FULL_6_SKU_CATALOG, "sum_insured": 200000})
    shop_id = shop["id"]

    saw_429_backpressure = []

    def post_with_429_retry(path: str, payload_obj: dict):
        import time as _t
        for attempt in range(25):
            try:
                return http_json(root, path, payload_obj)
            except HTTPError as err:
                if err.code == 429 and attempt < 24:
                    saw_429_backpressure.append(path)
                    _t.sleep(0.05 * (attempt + 1))
                    continue
                raise
            except (URLError, ConnectionError):
                if attempt < 24:
                    saw_429_backpressure.append(path)
                    _t.sleep(0.05 * (attempt + 1))
                    continue
                raise
        raise AssertionError("Exhausted 429 retries")

    def worker(i: int):
        _, _, csv_bytes = make_csv(
            f"w-{i}.csv", "invoice", f"CONC-{i:03d}", f"Supplier {i}", "2026-11-10",
            [("Cardamom Tea 250g", str(i + 1), "pack", "1", "125")],
        )
        b64 = base64.b64encode(csv_bytes).decode("ascii")
        # 1. Concurrent /api/scans (tests WORKERS BoundedSemaphore(2) 429 backpressure + SQLite concurrency)
        scan_res, sc_code = post_with_429_retry("/api/scans", {"name": f"w-{i}.csv", "content": b64, "allow_llm": False})
        assert sc_code == 200 and scan_res["scan"]["id"]
        # 2. Concurrent /api/cases
        case_res, c_code = post_with_429_retry(
            "/api/cases",
            {
                "title": f"Concurrent Case {i}",
                "files": [{"name": f"w-{i}.csv", "kind": "invoice", "content": b64}],
                "catalog": FULL_6_SKU_CATALOG,
                "start": "2026-11-01",
                "end": "2026-11-15",
                "coverage_attested": False,
            },
        )
        assert c_code in (200, 201)
        cid = case_res["saved"]["seal"]["case_id"]
        # 3. Concurrent share + comment
        sh_res, _ = post_with_429_retry(f"/api/cases/{cid}/shares", {"label": f"Surv {i}", "expires_hours": 24, "consent_confirmed": True})
        post_with_429_retry(f"/api/shares/{sh_res['token']}/comments", {"row_id": "report", "decision": "accepted", "reviewer": f"R{i}", "comment": "OK"})
        # 4. Concurrent ledger upload
        post_with_429_retry(f"/api/shops/{shop_id}/documents", {"name": f"w-{i}.csv", "kind": "invoice", "content": b64, "date": "2026-11-10"})
        return cid

    with ThreadPoolExecutor(max_workers=8) as pool:
        cids = list(pool.map(worker, range(10)))

    assert len(set(cids)) == 10
    health = httpd.vault.integrity_check()
    assert health["ok"] is True and not health["problems"]


# 10. PII Zero-Leak Redaction + DPDP Atomic Share Revocation + Origin Gate
def test_pii_redaction_and_dpdp_revocation_zero_leak_under_adversarial_tokens(live_server):
    root, _ = live_server
    # Foreign Origin / DNS rebinding must be blocked with 403 across scan & case endpoints
    assert http_status(root, "/api/scans", {"name": "a.csv", "content": ""}, headers={"Origin": "https://attacker.invalid"}) == 403
    assert http_status(root, "/api/cases", headers={"Host": "evil.attacker.invalid"}) == 403

    pii_secrets = [
        "9876543210",
        "27AABCG1234F1Z5",
        "AABCS8821M",
        "SBIN0004120",
        "merchant.verma@okaxis",
        "owner.verma@shopmail.in",
        "4567 8901 2345",
    ]
    op = make_csv("op.csv", "opening", "OP-PII", "Verma 9876543210", "2026-11-01", [("Cardamom Tea 250g", "30", "pack", "1", "")])
    inv_issuer = "Greenleaf 27AABCG1234F1Z5 IFSC SBIN0004120 UPI merchant.verma@okaxis PAN AABCS8821M"
    inv_csv = (
        "document_id,issuer,date,item,quantity,unit,units_per_pack,unit_cost\n"
        f"INV-PII,{inv_issuer},2026-11-05,Cardamom Tea 250g,10,pack,1,125\n"
        f"INV-PII,{inv_issuer},2026-11-05,JH-UNKNOWN,2,pack,1,50\n"
    ).encode("utf-8")

    saved, _ = http_json(
        root,
        "/api/cases",
        {
            "title": "PII Redaction Stress",
            "files": [
                {"name": op[0], "kind": op[1], "content": base64.b64encode(op[2]).decode()},
                {"name": "inv-pii.csv", "kind": "invoice", "content": base64.b64encode(inv_csv).decode()},
            ],
            "catalog": FULL_6_SKU_CATALOG,
            "start": "2026-11-01",
            "end": "2026-11-10",
            "coverage_attested": False,
            "salvage": {
                "TEA-250": {
                    "damaged": 10,
                    "salvageable": 10,
                    "undamaged": 20,
                    "note": "Call 9876543210 or email owner.verma@shopmail.in ID 4567 8901 2345",
                }
            },
        },
    )
    case_id = saved["saved"]["seal"]["case_id"]
    share, _ = http_json(
        root,
        f"/api/cases/{case_id}/shares",
        {"label": "External Surveyor", "expires_hours": 24, "consent_confirmed": True, "redact_pii": True},
    )
    token = share["token"]

    shared_view, _ = http_json(root, f"/api/shares/{token}")
    serialized = json.dumps(shared_view)
    for secret in pii_secrets:
        assert secret not in serialized, f"PII token leaked in redacted surveyor view: {secret}"
    # Stock quantities remain 100% intact
    tea = next(s for s in shared_view["export"]["stock"] if s["sku"] == "TEA-250")
    assert tea["balance"] == 40
    # Raw file download & ZIP bundle must be blocked (400/403) when redact_pii=True
    assert http_status(root, f"/api/shares/{token}/bundle") in (400, 403)
    doc_hash = shared_view["export"]["documents"][0]["hash"]
    assert http_status(root, f"/api/shares/{token}/files/{doc_hash}") in (400, 403)

    # Withdrawing DPDP consent atomically revokes the share token (410 Gone)
    opened, _ = http_json(root, f"/api/cases/{case_id}")
    consent_id = opened["consents"][0]["id"]
    rev, _ = http_json(root, f"/api/cases/{case_id}/consents/{consent_id}", method="DELETE")
    assert rev["revoked_shares"] == 1
    assert http_status(root, f"/api/shares/{token}") in (404, 410)
