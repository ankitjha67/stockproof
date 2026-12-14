"""Tests for GSTR-2B purchase register parsing, cross-checking, vault sealing, bundles, redaction and security."""

import base64
import io
import json
import subprocess
import sys
import zipfile
from threading import Thread
from urllib.request import Request, urlopen

import openpyxl
import pytest

from stockproof.__main__ import FIXTURES, Handler, StockProofServer, parse_request, run_reconcile
from stockproof.documents import DocumentError
from stockproof.gstr2b import parse_gstr2b
from stockproof.reconcile import reconcile
from stockproof.store import Vault
from tests.test_stockproof import csv_file, payload


def _make_xlsx_bytes(rows, sheet_name="B2B"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Read me"
    ws.append(["GSTR-2B Auto-Drafted ITC Statement"])
    b2b = wb.create_sheet(sheet_name)
    for row in rows:
        b2b.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_gstr2b_csv_and_xlsx_parsing_and_matching():
    sample_csv = (FIXTURES / "gstr2b-sample.csv").read_bytes()
    uploads, args = parse_request(payload())
    base_report = run_reconcile(uploads, args)
    with_gstr2b = reconcile(
        uploads, args["catalog"], args["start"], args["end"], args["coverage_attested"],
        args["overrides"], gstr2b=("gstr2b-sample.csv", sample_csv),
    )
    # GSTR-2B must never alter stock quantities
    assert with_gstr2b["stock"] == base_report["stock"]
    g = with_gstr2b["gstr2b"]
    assert g is not None and g["format"] == "csv"
    assert g["in_period_entries"] == 2 and g["outside_period_entries"] == 1
    assert g["matched_count"] == 1 and g["missing_from_uploads_count"] == 1 and g["missing_from_gstr2b_count"] == 0
    assert g["matched"][0]["invoice_number"] == "VG-2048"
    assert g["matched"][0]["uploaded_file"] == "supplier-invoice.pdf"
    assert g["missing_from_uploads"][0]["invoice_number"] == "KD-9012"
    assert any(item["code"] == "gstr2b_missing_invoice" and item["severity"] == "warning"
               for item in with_gstr2b["checklist"])

    # Real GST portal-style XLSX with title preamble rows in B2B sheet and punctuation variant VG/2048
    xlsx_bytes = _make_xlsx_bytes([
        ["Goods and Services Tax - GSTR-2B"],
        ["Return Period: Nov 2026"],
        [],
        ["GSTIN of supplier", "Trade/Legal name", "Invoice number", "Invoice Date", "Invoice Value(₹)"],
        ["27AABCG1234F1Z5", "Greenleaf Wholesale", "VG/2048", "03-Nov-2026", "Rs. 23,200.00"],
        ["27AABCK5678L1Z2", "Kaveri Distributors", "KD-9012", "10.11.2026", 14850],
        ["", "Total", "", "", 38050],
    ])
    extra_inv = csv_file("invoice", "LOCAL-77", qty="2", day="2026-11-06")
    report_xlsx = reconcile(
        [*uploads, extra_inv], args["catalog"], args["start"], args["end"], args["coverage_attested"],
        args["overrides"], gstr2b=("gstr2b-nov.xlsx", xlsx_bytes),
    )
    gx = report_xlsx["gstr2b"]
    assert gx["format"] == "xlsx" and gx["matched_count"] == 1
    assert gx["missing_from_uploads_count"] == 1
    assert gx["missing_from_gstr2b_count"] == 1
    assert gx["missing_from_gstr2b"][0]["uploaded_document_id"] == "LOCAL-77"


def test_gstr2b_vault_sealing_diff_bundle_restore_and_pii_redaction(tmp_path):
    vault = Vault(tmp_path / "gstr2b.sqlite3")
    sample_csv = (FIXTURES / "gstr2b-sample.csv").read_bytes()
    req1 = payload()
    u1, a1 = parse_request(req1)
    v1, _ = vault.save("GSTR-2B Case", u1, a1, run_reconcile(u1, a1))
    case_id = v1["seal"]["case_id"]

    req2 = {**payload(), "gstr2b": {"name": "gstr2b-sample.csv", "content": base64.b64encode(sample_csv).decode()}}
    u2, a2 = parse_request(req2)
    v2, created = vault.save("GSTR-2B Case", u2, a2, run_reconcile(u2, a2), case_id=case_id)
    assert created and v2["seal"]["version"] == 2
    assert v2["seal"]["inputs"]["gstr2b"]["name"] == "gstr2b-sample.csv"
    assert vault.integrity_check()["ok"]

    diff = vault.diff_versions(case_id, 1, 2)
    assert diff["gstr2b"]["changed"] is True and diff["gstr2b"]["from"] is None
    assert diff["gstr2b"]["to"]["name"] == "gstr2b-sample.csv"

    # Bundle export, verification, tamper detection, and unpack restore
    _, zip_bytes = vault.export_case_bundle(case_id, 2)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "gstr2b/gstr2b-sample.csv" in names
        assert "gstr2b/gstr2b-sample.csv" in zf.read("SHA256SUMS.txt").decode("utf-8")
    verified = vault.verify_bundle(zip_bytes)
    assert verified["intact"] and verified["registered"]

    # Tamper with gstr2b file inside bundle
    tampered_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as src, zipfile.ZipFile(tampered_buf, "w") as dst:
        for info in src.infolist():
            content = b"tampered" if info.filename == "gstr2b/gstr2b-sample.csv" else src.read(info.filename)
            dst.writestr(info, content)
    tampered_res = vault.verify_bundle(tampered_buf.getvalue())
    assert not tampered_res["intact"] and "gstr2b/gstr2b-sample.csv" in tampered_res["mismatched_originals"]

    unpacked = vault.unpack_bundle(zip_bytes)
    assert unpacked["gstr2b"] == ("gstr2b-sample.csv", sample_csv)

    # PII-masked surveyor share masks supplier GSTIN and PII in GSTR-2B entries
    share = vault.create_share(case_id, version=2, redact_pii_flag=True)
    opened = vault.open_share(share["token"])
    g_masked = opened["export"]["gstr2b"]
    assert g_masked["matched"][0]["supplier_gstin"] == "[REDACTED-GSTIN]"
    assert g_masked["missing_from_uploads"][0]["supplier_gstin"] == "[REDACTED-GSTIN]"
    assert "27AABCG1234F1Z5" not in json.dumps(opened["export"])

    # HTTP route round-trip for open case and import bundle
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = vault
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            root = f"http://127.0.0.1:{httpd.server_port}"
            with urlopen(root + f"/api/cases/{case_id}", timeout=15) as resp:
                case_data = json.load(resp)
            assert case_data["gstr2b"]["name"] == "gstr2b-sample.csv"
            assert base64.b64decode(case_data["gstr2b"]["content"]) == sample_csv

            req = Request(
                root + "/api/import-bundle",
                data=json.dumps({"content": base64.b64encode(zip_bytes).decode()}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urlopen(req, timeout=15) as resp:
                imported = json.load(resp)
            assert imported["gstr2b"]["name"] == "gstr2b-sample.csv"
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def test_gstr2b_cli_reconcile_integration(tmp_path):
    db_path = tmp_path / "cli-gstr2b.sqlite3"
    bundle_path = tmp_path / "cli-gstr2b.zip"
    cmd = [
        sys.executable, "-m", "stockproof", "reconcile",
        "--catalog", str(FIXTURES / "catalog.csv"),
        "--start", "2026-11-01",
        "--end", "2026-11-16",
        "--file", f"opening:{FIXTURES / 'opening-count.csv'}",
        "--file", f"invoice:{FIXTURES / 'supplier-invoice.pdf'}",
        "--file", f"sale:{FIXTURES / 'sales-register.csv'}",
        "--file", f"return:{FIXTURES / 'supplier-return.png'}",
        "--gstr2b", str(FIXTURES / "gstr2b-sample.csv"),
        "--attested",
        "--save-title", "CLI GSTR-2B Case",
        "--out-bundle", str(bundle_path),
        "--database", str(db_path),
        "--json",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 2  # provisional due to JH-BDL review
    out = json.loads(res.stdout)
    assert out["gstr2b"]["matched_count"] == 1 and out["gstr2b"]["missing_from_uploads_count"] == 1
    assert bundle_path.is_file()
    verify_res = subprocess.run(
        [sys.executable, "-m", "stockproof", "verify", str(bundle_path), "--database", str(db_path)],
        capture_output=True, text=True, check=False,
    )
    assert verify_res.returncode == 0


def test_gstr2b_adversarial_and_security_edges():
    with pytest.raises(DocumentError, match="CSV or XLSX"):
        parse_gstr2b("register.exe", b"abc")
    with pytest.raises(DocumentError, match="valid GSTR-2B file name"):
        parse_gstr2b("bad\u202ename.csv", b"Invoice number,Invoice Date\nINV-1,2026-11-01\n")
    with pytest.raises(DocumentError, match="empty"):
        parse_gstr2b("empty.csv", b"")
    with pytest.raises(DocumentError, match="6 MB"):
        parse_gstr2b("big.csv", b"a" * (6 * 1024 * 1024 + 1))
    with pytest.raises(DocumentError, match="null bytes"):
        parse_gstr2b("null.csv", b"Invoice number,Invoice Date\x00\nINV-1,2026-11-01\n")
    with pytest.raises(DocumentError, match="invoice number and invoice date"):
        parse_gstr2b("wrong-cols.csv", b"col1,col2\nfoo,bar\n")
    with pytest.raises(DocumentError, match="duplicate invoice number or date"):
        parse_gstr2b("dup-cols.csv", b"Invoice number,Invoice no,Invoice Date\nA,B,2026-11-01\n")
    with pytest.raises(DocumentError, match="not a valid workbook"):
        parse_gstr2b("corrupt.xlsx", b"not-a-zip")

    # Path traversal inside XLSX ZIP
    trav_buf = io.BytesIO()
    with zipfile.ZipFile(trav_buf, "w") as zf:
        zf.writestr("../evil.xml", b"<x/>")
    with pytest.raises(DocumentError, match="unsafe archive path"):
        parse_gstr2b("trav.xlsx", trav_buf.getvalue())

    # Uncompressed ZIP bomb defense (>24 MB)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sheet1.xml", b"0" * (25 * 1024 * 1024))
    with pytest.raises(DocumentError, match="24 MB uncompressed"):
        parse_gstr2b("bomb.xlsx", bomb_buf.getvalue())

    # Too many rows (>2000)
    many = "Invoice number,Invoice Date\n" + "".join(f"INV-{i},2026-11-05\n" for i in range(2050))
    with pytest.raises(DocumentError, match="2000 invoice rows"):
        parse_gstr2b("many.csv", many.encode("utf-8"))
