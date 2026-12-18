"""Tests for M2 extraction quality harness, Extractor interface, kind detection and boundaries."""

import ast
import base64
import json
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from scripts.eval_stockproof import evaluate
from stockproof.__main__ import Handler, StockProofServer
from stockproof.documents import (
    DocumentError,
    Extractor,
    Movement,
    SourceLine,
    detect_document_kind,
    get_extractor,
    parse_document,
)
from stockproof.store import Vault


ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "tests" / "eval_set"


def test_engine_does_not_import_web_or_storage():
    """Architecture rule 8.1: engine modules import neither store, sqlite3 nor http."""
    forbidden = {"store", "sqlite3", "http"}
    for module_name in ("documents.py", "catalog.py", "reconcile.py", "redact.py", "readers.py", "gstr2b.py", "llm_vision.py", "llm_assistant.py", "rag.py"):
        tree = ast.parse((ROOT / "stockproof" / module_name).read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert not (imported & forbidden), f"{module_name} imported forbidden modules: {imported & forbidden}"


def test_extractor_interface_and_custom_extractor():
    for suffix, expected_name in ((".csv", "csv"), (".txt", "text"), (".pdf", "pdf"), (".png", "image_ocr"), (".jpeg", "image_ocr")):
        assert get_extractor(suffix).name == expected_name
    with pytest.raises(DocumentError, match="CSV, TXT, PDF, PNG or JPEG"):
        get_extractor(".xlsx")

    class CustomExtractor(Extractor):
        name = "custom"
        extensions = frozenset({".txt"})

        def extract(self, document, data):
            document.reference = "CUST-01"
            document.issuer = "Custom Supplier"
            from datetime import date
            document.rows.append(
                Movement("Cardamom Tea 250 g", "5", "packs", "", "", date(2026, 11, 5), SourceLine(1, 1, "custom", "Custom"))
            )

    doc = parse_document("note.txt", "invoice", b"ignored", extractor=CustomExtractor())
    assert doc.reference == "CUST-01" and len(doc.rows) == 1 and doc.rows[0].source.method == "Custom"


def test_content_based_kind_detection_and_http_route(tmp_path):
    # Ambiguous filename ("upload-01.txt") should still detect from content title!
    invoice_bytes = (EVAL_DIR / "txt-ai-invoice.txt").read_bytes()
    detected = detect_document_kind("upload-01.txt", invoice_bytes)
    assert detected["kind"] == "invoice" and detected["method"] == "content"

    return_csv = (EVAL_DIR / "csv-missing-factor.csv").read_bytes()
    detected_csv = detect_document_kind("record.csv", return_csv)
    assert detected_csv["kind"] == "return" and detected_csv["method"] == "content"

    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = Vault(tmp_path / "detect.sqlite3")
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            root = f"http://127.0.0.1:{httpd.server_port}"
            body = json.dumps({"name": "upload-01.txt", "content": base64.b64encode(invoice_bytes).decode()}).encode()
            req = Request(root + "/api/detect-kind", data=body, headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=15) as resp:
                result = json.load(resp)
            assert result["kind"] == "invoice" and result["method"] == "content"

            req.add_header("Origin", "https://foreign.example")
            with pytest.raises(HTTPError) as err:
                urlopen(req, timeout=5)
            assert err.value.code == 403
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def test_billing_pos_csv_header_aliases_and_conflict_rejection():
    pos_bytes = (EVAL_DIR / "csv-billing-pos-sales.csv").read_bytes()
    assert detect_document_kind("pos-export.csv", pos_bytes)["kind"] == "sale"
    doc = parse_document("pos-export.csv", "sale", pos_bytes)
    assert doc.reference == "POS-BILL-11" and doc.issuer == "Verma General Store" and len(doc.rows) == 2

    tally_bytes = (EVAL_DIR / "csv-tally-purchase.csv").read_bytes()
    assert detect_document_kind("tally.csv", tally_bytes)["kind"] == "invoice"
    inv = parse_document("tally.csv", "invoice", tally_bytes)
    assert inv.reference == "INV-TALLY-42" and inv.rows[0].factor == "12" and inv.rows[0].unit_cost == "125"

    # Reject ambiguous CSV where two columns map to the same canonical field (qty + quantity)
    conflicting = b"invoice_no,supplier,bill_date,product,qty,quantity,uom\nINV-1,Vendor,2026-11-05,Tea,5,5,packs\n"
    with pytest.raises(DocumentError, match="unique"):
        parse_document("conflict.csv", "invoice", conflicting)


def test_devanagari_numerals_and_indian_fmcg_abbreviations():
    from stockproof.catalog import ItemMatcher, load_catalog
    from stockproof.store import parse_unit_cost

    csv_bytes = (EVAL_DIR / "csv-devanagari-numerals.csv").read_bytes()
    doc = parse_document("hindi-pos.csv", "sale", csv_bytes)
    assert doc.reference == "POS-HIN-09" and len(doc.rows) == 2
    assert doc.rows[0].day.isoformat() == "2026-11-14" and "१२" in doc.rows[0].source.text

    # Devanagari size tokens (२५० vs ५००) normalize to ASCII digits while preserving the size guard!
    matcher = ItemMatcher(load_catalog((EVAL_DIR / "catalog.csv").read_text(encoding="utf-8")))
    assert matcher.resolve("इलायची चाय २५० ग्राम", "")[0] == "TEA-250"
    assert matcher.resolve("इलायची चाय ५०० ग्राम", "")[0] is None

    txt_bytes = (EVAL_DIR / "txt-fmcg-abbrev-invoice.txt").read_bytes()
    inv = parse_document("fmcg-bill.txt", "invoice", txt_bytes)
    assert inv.reference == "INV-FMCG-77" and len(inv.rows) == 3
    assert inv.rows[0].day.isoformat() == "2026-11-09"
    assert inv.rows[0].factor == "12" and parse_unit_cost(inv.rows[0].unit_cost) == 125


def test_tally_and_dot_dates_and_detect_kind_document_date():
    from stockproof.documents import parse_date

    for raw, expected in (
        ("15-Nov-2026", "2026-11-15"),
        ("15 Nov 2026", "2026-11-15"),
        ("15 November 2026", "2026-11-15"),
        ("15.11.2026", "2026-11-15"),
        ("१५.११.२०२६", "2026-11-15"),
    ):
        assert parse_date(raw).isoformat() == expected
    with pytest.raises(DocumentError):
        parse_date("2026/31/12")

    # detect_document_kind extracts latest valid document_date across CSV, TXT and PDF
    pos_info = detect_document_kind("pos.csv", (EVAL_DIR / "csv-billing-pos-sales.csv").read_bytes())
    assert pos_info["kind"] == "sale" and pos_info["document_date"] == "2026-11-13"
    txt_info = detect_document_kind("gst.txt", (EVAL_DIR / "txt-gst-invoice.txt").read_bytes())
    assert txt_info["kind"] == "invoice" and txt_info["document_date"] == "2026-11-11"
    pdf_info = detect_document_kind("inv.pdf", (ROOT / "stockproof" / "fixtures" / "supplier-invoice.pdf").read_bytes())
    assert pdf_info["kind"] == "invoice" and pdf_info["document_date"] == "2026-11-03"


def test_gst_hsn_table_and_retail_rate_column():
    from stockproof.documents import parse_document
    from stockproof.store import parse_unit_cost

    hsn_bytes = (EVAL_DIR / "txt-gst-hsn-invoice.txt").read_bytes()
    doc = parse_document("gst-hsn.txt", "invoice", hsn_bytes)
    assert doc.reference == "INV-HSN-402"
    assert doc.issuer == "Bharat Wholesale GST Distributors"
    assert not doc.issues and len(doc.rows) == 2
    assert doc.rows[0].item == "Cardamom Tea 250g" and doc.rows[0].quantity == "5" and doc.rows[0].factor == "12"
    assert parse_unit_cost(doc.rows[0].unit_cost) == 125.0
    assert doc.rows[1].item == "Mustard Oil 1L" and doc.rows[1].quantity == "15" and doc.rows[1].factor == ""
    assert parse_unit_cost(doc.rows[1].unit_cost) == 170.0

    # Double-space aligned HSN table without serial column also parses cleanly
    spaced = (
        "TAX INVOICE\nInvoice No: INV-HSN-403\nSupplier: Metro Wholesale\nDate: 14.11.2026\n"
        "Particulars  HSN  Qty  UOM  Rate\n"
        "Mustard Oil 1L  151491  10  bottles  INR 168.50\n"
    ).encode("utf-8")
    doc2 = parse_document("gst-hsn-spaced.txt", "invoice", spaced)
    assert not doc2.issues and len(doc2.rows) == 1
    assert doc2.rows[0].item == "Mustard Oil 1L" and doc2.rows[0].quantity == "10" and doc2.rows[0].factor == ""
    assert parse_unit_cost(doc2.rows[0].unit_cost) == 168.5


def test_two_pass_ocr_agreement_and_einvoice_qr_states(tmp_path, monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from stockproof.readers import compare_passes, decode_qr_tokens, parse_einvoice_jwt
    from stockproof.reconcile import reconcile

    # Box-matched reads that disagree on digits are labelled for holding; matches are confirmed
    first = [SourceLine(1, 1, "Cardamom Tea 250g 2 cartons 12", "OCR", 0.97, (10, 10, 400, 40), (800, 600)),
             SourceLine(1, 2, "Document ID: RET-982", "OCR", 0.98, (10, 60, 400, 90), (800, 600))]
    second = [SourceLine(1, 1, "Cardamom Tea 250g 7 cartons 12", "OCR", 0.95, (12, 11, 398, 41), (800, 600)),
              SourceLine(1, 2, "Document ID: RET-982", "OCR", 0.97, (11, 61, 401, 89), (800, 600))]
    labels = [label for _, label in compare_passes(first, second)]
    assert labels == ["RapidOCR two passes disagree", "RapidOCR two passes agree"]
    assert [label for _, label in compare_passes(first[:1], [])] == ["RapidOCR, second pass found no matching line"]

    # A disagreeing line is held by the parser and never contributes a quantity
    from stockproof.documents import Document, parse_text
    doc = Document("slip.png", "return", "0" * 64)
    lines = [SourceLine(1, 1, "SUPPLIER RETURN", "OCR", 0.99, (0, 0, 1, 1), (2, 2), "RapidOCR two passes agree"),
             SourceLine(1, 2, "Document ID: RET-1", "OCR", 0.99, (0, 0, 1, 1), (2, 2), "RapidOCR two passes agree"),
             SourceLine(1, 3, "Issuer: Greenleaf", "OCR", 0.99, (0, 0, 1, 1), (2, 2), "RapidOCR two passes agree"),
             SourceLine(1, 4, "Date: 2026-11-15", "OCR", 0.99, (0, 0, 1, 1), (2, 2), "RapidOCR two passes agree"),
             SourceLine(1, 5, "Product  Qty  Unit  Units per pack", "OCR", 0.99, (0, 0, 1, 1), (2, 2), "RapidOCR two passes agree"),
             SourceLine(1, 6, "Cardamom Tea 250g  2  cartons  12", "OCR", 0.99, (0, 0, 1, 1), (2, 2), "RapidOCR two passes disagree")]
    parse_text(doc, lines)
    assert not doc.rows and any("Two OCR reads" in reason for reason, _ in doc.issues)

    # Fullwidth OCR punctuation (for example U+FF1A) is normalised before header matching
    doc2 = Document("slip2.png", "return", "1" * 64)
    parse_text(doc2, lines[:3] + [SourceLine(1, 4, "Date\uff1a2026-11-15", "OCR", 0.99)] + lines[4:5]
               + [SourceLine(1, 6, "Cardamom Tea 250g  2  cartons  12", "OCR", 0.99)])
    assert len(doc2.rows) == 1 and doc2.rows[0].day.isoformat() == "2026-11-15"

    catalog = (EVAL_DIR / "catalog.csv").read_text(encoding="utf-8")
    good = (EVAL_DIR / "einvoice-qr-invoice.png").read_bytes()
    tampered = (EVAL_DIR / "einvoice-qr-tampered.png").read_bytes()
    from PIL import Image
    import io
    tokens = decode_qr_tokens(Image.open(io.BytesIO(good)))
    assert tokens and parse_einvoice_jwt(tokens[0])[1]["DocNo"] == "EINV-7781"

    def run(data):
        report = reconcile([("einv.png", "invoice", data)], catalog, "2026-11-01", "2026-11-20", True)
        return report, report["documents"][0]["einvoice"]

    # No key: payload cross-check only, never claims a verified signature
    monkeypatch.delenv("STOCKPROOF_IRP_PUBLIC_KEY", raising=False)
    report, info = run(good)
    assert info["status"] == "payload_matched" and info["signature_checked"] is False
    assert sorted((e["sku"], e["contribution"]) for s in report["stock"] for e in s["evidence"]) == [("OIL-1L", 10), ("TEA-250", 48)]

    # Matching test key: signature verified
    monkeypatch.setenv("STOCKPROOF_IRP_PUBLIC_KEY", str(EVAL_DIR / "test-irp-public.pem"))
    _, info = run(good)
    assert info["status"] == "signature_verified" and info["signature_checked"] is True

    # Wrong key: signature_invalid holds every row
    wrong = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    wrong_path = tmp_path / "wrong.pem"
    wrong_path.write_bytes(wrong)
    monkeypatch.setenv("STOCKPROOF_IRP_PUBLIC_KEY", str(wrong_path))
    report, info = run(good)
    assert info["status"] == "signature_invalid" and report["counted_rows"] == 0
    assert any(item["code"] == "einvoice_mismatch" for item in report["checklist"])

    # Tampered QR (DocNo differs from the page) holds every row even without a key
    monkeypatch.delenv("STOCKPROOF_IRP_PUBLIC_KEY", raising=False)
    report, info = run(tampered)
    assert info["status"] == "mismatch" and report["counted_rows"] == 0
    assert "EINV-9999" in info["mismatches"][0]


def test_eval_harness_passes_quality_gates():
    result = evaluate(warm_pass=False)
    assert result["passed"], json.dumps(result, indent=2)
    assert result["overall"]["cases"] == 25
    assert result["overall"]["row_precision"] == 1.0
    assert result["overall"]["row_recall"] == 1.0
    assert result["overall"]["adverse_false_counts"] == 0
    assert result["overall"]["kind_accuracy"] == 1.0
    assert set(result["formats"]) == {"csv", "txt", "pdf_text", "pdf_scan", "image"}
