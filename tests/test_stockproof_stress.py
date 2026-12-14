"""Tests for shop alias memory, multi-page mixed PDFs, adversarial inputs and concurrent vault load."""

import base64
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from pypdf import PdfWriter

from stockproof.__main__ import Handler, StockProofServer, parse_request, run_reconcile
from stockproof.documents import DocumentError, MAX_FILE_BYTES, check_upload, parse_document
from stockproof.reconcile import reconcile
from stockproof.store import Vault
from tests.test_stockproof import CATALOG, csv_file, payload


ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "tests" / "eval_set"
LEDGER = ROOT / "stockproof" / "fixtures" / "ledger"


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path / "stress.sqlite3")


@pytest.fixture
def server(tmp_path):
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = Vault(tmp_path / "http-stress.sqlite3")
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", httpd.vault
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def call(root, path, body=None, method=None, headers=None):
    req = Request(
        root + path,
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with urlopen(req, timeout=30) as resp:
        return json.load(resp)


def test_shop_alias_memory_resolves_future_uploads_and_protects_conflicts(server):
    root, vault = server
    catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = call(root, "/api/shops", {"name": "Alias Kirana", "catalog": catalog, "sum_insured": 50000})
    shop_id = shop["id"]

    opening = (LEDGER / "opening-count.csv").read_bytes()
    shorthand_sale = (
        "document_id,issuer,date,item,quantity,unit\n"
        "POS-SH1,Alias Kirana,2026-11-03,JH-BDL,2,pieces\n"
    ).encode("utf-8")
    for name, kind, day, raw in (
        ("opening-count.csv", "opening", "2026-11-01", opening),
        ("sales-shorthand.csv", "sale", "2026-11-03", shorthand_sale),
    ):
        call(root, f"/api/shops/{shop_id}/documents", {
            "name": name, "kind": kind, "date": day,
            "content": base64.b64encode(raw).decode(),
        })

    # Before alias is remembered, JH-BDL is held in review
    pos_before = call(root, f"/api/shops/{shop_id}/position?as_of=2026-11-03")
    assert any(r.get("item") == "JH-BDL" for r in pos_before["review"])
    broom_before = next(s for s in pos_before["stock"] if s["sku"] == "BROOM-01")
    assert broom_before["balance"] == 8

    # Remember alias JH-BDL -> BROOM-01
    added = call(root, f"/api/shops/{shop_id}/aliases", {
        "alias": "JH-BDL", "sku": "BROOM-01", "note": "Shelf shorthand verified in register.",
    })
    assert added["created"] is True and added["sku"] == "BROOM-01"
    # Idempotent repeat returns existing without duplicating
    again = call(root, f"/api/shops/{shop_id}/aliases", {
        "alias": "jh-bdl", "sku": "BROOM-01", "note": "Duplicate confirm.",
    })
    assert again["created"] is False and again["id"] == added["id"]

    # Rejects conflict against another SKU
    with pytest.raises(HTTPError) as err:
        call(root, f"/api/shops/{shop_id}/aliases", {
            "alias": "JH-BDL", "sku": "TEA-250", "note": "Conflicting mapping.",
        })
    assert err.value.code == 400

    # After remembering alias, position and claim-inputs both resolve JH-BDL automatically
    pos_after = call(root, f"/api/shops/{shop_id}/position?as_of=2026-11-03")
    assert not any(r.get("item") == "JH-BDL" for r in pos_after["review"])
    broom_after = next(s for s in pos_after["stock"] if s["sku"] == "BROOM-01")
    assert broom_after["balance"] == 6 and broom_after["sales"] == 2

    claim_inputs = call(root, f"/api/shops/{shop_id}/claim-inputs?as_of=2026-11-03")
    assert "JH-BDL" in claim_inputs["catalog"]

    # Origin gate and deletion undo
    with pytest.raises(HTTPError) as err:
        call(root, f"/api/shops/{shop_id}/aliases", method="GET", headers={"Origin": "https://other.example"})
    assert err.value.code == 403

    assert call(root, f"/api/shops/{shop_id}/aliases/{added['id']}", method="DELETE") == {"deleted": added["id"]}
    assert call(root, f"/api/shops/{shop_id}/aliases")["aliases"] == []
    assert vault.audit_intact()


def test_multipage_mixed_selectable_and_scanned_pdf():
    raw = (EVAL_DIR / "multipage-mixed-invoice.pdf").read_bytes()
    doc = parse_document("multipage-mixed-invoice.pdf", "invoice", raw)
    assert doc.reference == "VG-2048" and doc.issues == []
    assert len(doc.rows) == 3
    assert {r.source.page for r in doc.rows} == {1, 2}
    assert {r.source.method for r in doc.rows} == {"PDF text", "OCR"}

    eval_catalog = (EVAL_DIR / "catalog.csv").read_text(encoding="utf-8")
    report = reconcile([("multipage-mixed-invoice.pdf", "invoice", raw)], eval_catalog, "2026-11-01", "2026-11-20", True)
    by_sku = {s["sku"]: s["purchases"] for s in report["stock"]}
    assert by_sku == {"OIL-1L": 24, "SOAP-100": 30, "TEA-250": 120}


def test_malicious_and_adversarial_file_inputs():
    # Path traversal and control characters in filenames
    for bad_name in ("../secret.csv", "dir/file.csv", "dir\\file.csv", "bad\x00name.csv", "bad\nname.csv"):
        with pytest.raises(DocumentError, match="filename"):
            check_upload(bad_name, "invoice", b"data")

    # Oversize file rejected
    with pytest.raises(DocumentError, match="6 MB"):
        check_upload("huge.csv", "invoice", b"a" * (MAX_FILE_BYTES + 1))

    # Encrypted PDF held cleanly
    enc_writer = PdfWriter()
    enc_writer.add_blank_page(width=200, height=200)
    enc_writer.encrypt("secret")
    enc_buf = io.BytesIO()
    enc_writer.write(enc_buf)
    res_enc = reconcile([("locked.pdf", "invoice", enc_buf.getvalue())], CATALOG, "2026-11-01", "2026-11-16", True)
    assert res_enc["documents"][0]["status"] == "held"
    assert any("locked" in r["reason"].lower() for r in res_enc["review"])

    # Over-8-page PDF held cleanly
    big_writer = PdfWriter()
    for _ in range(9):
        big_writer.add_blank_page(width=200, height=200)
    big_buf = io.BytesIO()
    big_writer.write(big_buf)
    res_big = reconcile([("nine.pdf", "invoice", big_buf.getvalue())], CATALOG, "2026-11-01", "2026-11-16", True)
    assert res_big["documents"][0]["status"] == "held"
    assert any("8 pages" in r["reason"] for r in res_big["review"])

    # Corrupt bytes disguised as PDF and PNG are held without crashing
    res_corrupt = reconcile(
        [("fake.pdf", "invoice", b"not a real pdf"), ("fake.png", "invoice", b"not a real png")],
        CATALOG, "2026-11-01", "2026-11-16", True,
    )
    assert all(d["status"] == "held" for d in res_corrupt["documents"]) and res_corrupt["counted_rows"] == 0

    # Script / formula text in item name never crashes and stays held cleanly
    xss_csv = csv_file("invoice", "XSS-1", item="<script>alert(1)</script>")
    res_xss = reconcile([xss_csv], CATALOG, "2026-11-01", "2026-11-16", True)
    assert res_xss["counted_rows"] == 0 and res_xss["review"][0]["item"] == "<script>alert(1)</script>"


def test_concurrent_vault_writes_preserve_audit_chain(vault):
    catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("Concurrent Shop", catalog, 100000)

    def worker(idx):
        file = csv_file("invoice", f"INV-C{idx}", qty=str(idx + 1))
        req = payload([file])
        uploads, args = parse_request(req)
        saved, created = vault.save(f"Case {idx}", uploads, args, run_reconcile(uploads, args))
        assert created
        case_id = saved["seal"]["case_id"]
        share = vault.create_share(case_id, expires_hours=12, label=f"Surveyor {idx}")
        row_id = saved["stock"][0]["evidence"][0]["id"]
        vault.add_review_comment(share["token"], row_id, "accepted", f"Rev {idx}", "Checked.")
        vault.add_document(shop["id"], file[0], file[1], file[2], "2026-11-10")
        return case_id

    with ThreadPoolExecutor(max_workers=8) as pool:
        case_ids = list(pool.map(worker, range(8)))

    assert len(set(case_ids)) == 8
    assert len(vault.list()) == 8
    assert len(vault.list_ledger_entries(shop["id"])) == 8
    with sqlite3.connect(vault.path) as db:
        assert db.execute("SELECT COUNT(*) FROM review_comments").fetchone()[0] == 8
    assert vault.audit_intact()
    health = vault.integrity_check()
    assert health["ok"] and health["versions_checked"] == 8 and health["blobs_checked"] == 8


def test_vault_integrity_check_detects_version_blob_and_audit_tampering(tmp_path):
    db_path = tmp_path / "tamper.sqlite3"
    v = Vault(db_path)
    req = payload([csv_file("invoice", "INV-T1", qty="5")])
    uploads, args = parse_request(req)
    saved, _ = v.save("Tamper Test", uploads, args, run_reconcile(uploads, args))
    assert v.integrity_check()["ok"]

    # Tamper stored blob bytes
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE blobs SET data = X'000102'")
    check_blob = v.integrity_check()
    assert not check_blob["ok"] and any("blob" in p.lower() for p in check_blob["problems"])

    # Restore blob, tamper version report JSON
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE blobs SET data = ?, size = ?", (uploads[0][2], len(uploads[0][2])))
        db.execute("UPDATE versions SET report = '{\"status\":\"reconciled\"}'")
    check_ver = v.integrity_check()
    assert not check_ver["ok"] and any("seal does not match" in p for p in check_ver["problems"])

    # Tamper audit chain
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE audit SET action = 'edited' WHERE seq = 1")
    check_audit = v.integrity_check()
    assert not check_audit["ok"] and not check_audit["audit_intact"]


def test_cli_verify_and_audit_subcommands(tmp_path):
    db_path = tmp_path / "cli.sqlite3"
    other_db = tmp_path / "other.sqlite3"
    v = Vault(db_path)
    req = payload([csv_file("invoice", "INV-CLI", qty="4")])
    uploads, args = parse_request(req)
    saved, _ = v.save("CLI Case", uploads, args, run_reconcile(uploads, args))

    export_file = tmp_path / "export.json"
    export_file.write_text(json.dumps(saved), encoding="utf-8")

    # Audit clean vault -> exit 0
    audit_res = subprocess.run(
        [sys.executable, "-m", "stockproof", "audit", "--database", str(db_path), "--json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert audit_res.returncode == 0
    assert json.loads(audit_res.stdout)["ok"] is True

    # Verify registered export -> exit 0
    ver_ok = subprocess.run(
        [sys.executable, "-m", "stockproof", "verify", str(export_file), "--database", str(db_path), "--json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert ver_ok.returncode == 0 and json.loads(ver_ok.stdout)["registered"] is True

    # Verify against different vault -> intact but unregistered -> exit 2
    ver_unreg = subprocess.run(
        [sys.executable, "-m", "stockproof", "verify", str(export_file), "--database", str(other_db), "--json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert ver_unreg.returncode == 2 and json.loads(ver_unreg.stdout)["intact"] is True

    # Tamper export -> exit 1
    saved["stock"][0]["purchases"] += 99
    export_file.write_text(json.dumps(saved), encoding="utf-8")
    ver_bad = subprocess.run(
        [sys.executable, "-m", "stockproof", "verify", str(export_file), "--database", str(db_path), "--json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert ver_bad.returncode == 1 and json.loads(ver_bad.stdout)["intact"] is False


def test_http_vault_health_and_indian_gst_invoice_cover_check(server):
    root, vault = server
    health = call(root, "/api/vault/health")
    assert health["ok"] is True and health["audit_intact"] is True
    with pytest.raises(HTTPError) as err:
        call(root, "/api/vault/health", headers={"Origin": "https://foreign.example"})
    assert err.value.code == 403

    # GST-style TXT invoice with S.No., 12/ctn, Rs. 125 and INR 170.00 flows into cover check!
    eval_catalog = (EVAL_DIR / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("GST Kirana", eval_catalog, 50000, "POL-GST")
    opening = (
        "document_id,issuer,date,item,quantity,unit,sku\n"
        "OP-1,GST Kirana,2026-11-01,Cardamom Tea 250 g,0,pack,TEA-250\n"
        "OP-1,GST Kirana,2026-11-01,Mustard Oil 1 L,0,bottle,OIL-1L\n"
    ).encode("utf-8")
    gst_txt = (EVAL_DIR / "txt-gst-invoice.txt").read_bytes()
    vault.add_document(shop["id"], "opening.csv", "opening", opening, "2026-11-01")
    vault.add_document(shop["id"], "txt-gst-invoice.txt", "invoice", gst_txt, "2026-11-11")

    cc = vault.cover_check(shop["id"], "2026-11-11")
    # 60 packs * Rs 125 = 7500; 12 bottles * Rs 170 = 2040 => total 9540
    assert cc["stock_value"] == 9540 and cc["adequacy"] == "adequate"
    tea = next(item for item in cc["items"] if item["sku"] == "TEA-250")
    assert tea["cost_per_unit"] == 125 and tea["cost_source"]["document_id"] == "INV-GST01"


def test_cli_reconcile_subcommand_and_bundle_verify(tmp_path):
    db_path = tmp_path / "batch.sqlite3"
    bundle_out = tmp_path / "cli-bundle.zip"
    fixtures = ROOT / "stockproof" / "fixtures"
    opening = fixtures / "opening-count.csv"
    invoice = fixtures / "supplier-invoice.pdf"
    catalog = fixtures / "catalog.csv"

    # Reconciled run with auto-detected kind + --save-title + --out-bundle -> exit 0
    rec_ok = subprocess.run(
        [
            sys.executable, "-m", "stockproof", "reconcile",
            "--catalog", str(catalog), "--start", "2026-11-01", "--end", "2026-11-16",
            "--file", f"opening:{opening}", "--file", str(invoice),
            "--attested", "--save-title", "CLI Batch Claim",
            "--out-bundle", str(bundle_out), "--database", str(db_path), "--json",
        ],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rec_ok.returncode == 0, rec_ok.stdout + rec_ok.stderr
    data = json.loads(rec_ok.stdout)
    assert data["status"] == "reconciled" and data["seal"]["version"] == 1
    assert bundle_out.is_file()

    # Verify the CLI-produced bundle with `stockproof verify` -> exit 0
    ver = subprocess.run(
        [sys.executable, "-m", "stockproof", "verify", str(bundle_out), "--database", str(db_path), "--json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert ver.returncode == 0
    ver_data = json.loads(ver.stdout)
    assert ver_data["registered"] is True and ver_data["originals_checked"] == 2

    # Provisional run (without --attested) -> exit 2
    rec_prov = subprocess.run(
        [
            sys.executable, "-m", "stockproof", "reconcile",
            "--catalog", str(catalog), "--start", "2026-11-01", "--end", "2026-11-16",
            "--file", f"opening:{opening}", "--json",
        ],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rec_prov.returncode == 2 and json.loads(rec_prov.stdout)["status"] == "provisional"

    # --out-bundle without --save-title -> exit 1 error
    rec_err = subprocess.run(
        [
            sys.executable, "-m", "stockproof", "reconcile",
            "--catalog", str(catalog), "--start", "2026-11-01", "--end", "2026-11-16",
            "--file", f"opening:{opening}", "--out-bundle", str(tmp_path / "bad.zip"), "--json",
        ],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rec_err.returncode == 1 and "requires --save-title" in rec_err.stdout

    # --overrides replays a saved manual SKU decision and --out-csv writes a formula-safe schedule CSV
    sales = fixtures / "sales-register.csv"
    sales_hash = hashlib.sha256(sales.read_bytes()).hexdigest()
    overrides_path = tmp_path / "overrides.json"
    overrides_path.write_text(
        json.dumps({f"{sales_hash}:1:5": {"sku": "BROOM-01", "note": "Verified against register"}}),
        encoding="utf-8",
    )
    csv_out = tmp_path / "cli-schedule.csv"
    rec_ov = subprocess.run(
        [
            sys.executable, "-m", "stockproof", "reconcile",
            "--catalog", str(catalog), "--start", "2026-11-01", "--end", "2026-11-16",
            "--file", f"opening:{opening}", "--file", f"invoice:{invoice}", "--file", f"sale:{sales}",
            "--overrides", str(overrides_path), "--attested",
            "--save-title", "=FormulaTitle", "--out-csv", str(csv_out),
            "--database", str(db_path), "--json",
        ],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert rec_ov.returncode == 0, rec_ov.stdout + rec_ov.stderr
    ov_data = json.loads(rec_ov.stdout)
    assert ov_data["status"] == "reconciled" and ov_data["csv_path"] == str(csv_out)
    csv_text = csv_out.read_text(encoding="utf-8")
    assert "\n\n" not in csv_text
    assert "'=FormulaTitle," in csv_text
    assert "BROOM-01,Small Coconut Broom,piece,8,0,2,0,6,-2,2" in csv_text
