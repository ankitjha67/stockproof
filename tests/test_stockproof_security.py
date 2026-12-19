"""Security regression tests covering the audit findings across server, vault, engine and redaction."""

import base64
import http.client
import io
import json
import time
import zipfile
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pytest

from stockproof.__main__ import WORKERS, Handler, StockProofServer, content_disposition
from stockproof.documents import DocumentError, check_upload, parse_document
from stockproof.redact import redact_pii
from stockproof.store import Vault, _safe_csv_cell, clean_comment, clean_imported_comments, clean_reviewer, redact_export
from tests.test_stockproof import csv_file, payload

LEDGER_CATALOG = "sku,name,base_unit,aliases\nTEA-250,Cardamom Tea 250 g,pack,Tea 250\n"


@pytest.fixture
def server(tmp_path):
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = Vault(tmp_path / "security.sqlite3")
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", httpd
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def call(root, path, body=None, *, method=None, headers=None, raw=None, content_type="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = Request(root + path, data=data, method=method or ("POST" if data is not None else "GET"),
                  headers={"Content-Type": content_type, **(headers or {})})
    with urlopen(req, timeout=30) as resp:
        return json.loads(resp.read()), resp.headers


def status_of(root, path, body=None, **kwargs):
    try:
        call(root, path, body, **kwargs)
        return 200
    except HTTPError as err:
        return err.code


# ---------- Engine: ReDoS, filenames, line limits ----------

@pytest.mark.parametrize("line", [
    "s.no" + " " * 20000 + "z",
    "1" * 20000,
    "Item " + "a1 " * 6000,
    "Date:" + " " * 30000 + "x",
])
def test_pathological_lines_parse_in_bounded_time(line):
    body = f"PURCHASE INVOICE\nInvoice No: INV-R\nSupplier: S\nDate: 2026-11-03\nItem | Qty | Unit\n{line}\n".encode()
    start = time.perf_counter()
    doc = parse_document("redos.txt", "invoice", body)
    assert time.perf_counter() - start < 1.0
    assert not doc.rows
    assert any("longer than 500 characters" in reason for reason, _ in doc.issues)


def test_six_mb_single_line_file_is_rejected_quickly():
    start = time.perf_counter()
    with pytest.raises(DocumentError, match="document ID and issuer"):
        parse_document("big.txt", "invoice", b"PURCHASE INVOICE\n" + b"1" * (6 * 1024 * 1024 - 32))
    assert time.perf_counter() - start < 3.0


@pytest.mark.parametrize("name", [
    "inv\u202egnp.pdf", "inv\u200b.pdf", "inv\x7f.pdf", "inv\x00.pdf", "a/b.pdf", "..\\x.pdf", "C:\\x.pdf",
    "x" * 161 + ".pdf", " ", "\ufeffinv.pdf",
])
def test_check_upload_rejects_hostile_filenames(name):
    with pytest.raises(DocumentError):
        check_upload(name, "invoice", b"x")


def test_check_upload_accepts_legitimate_unicode_names():
    for name in ("\u092c\u093f\u0932.pdf", "\u20b9 invoice.csv", "invoice 03-11.txt"):
        assert check_upload(name, "invoice", b"x")


# ---------- HTTP: headers, filenames, malformed requests, origin, limits ----------

def test_security_headers_on_every_response(server):
    root, _ = server
    for path in ("/", "/api/demo", "/api/cases", "/does-not-exist"):
        try:
            with urlopen(root + path, timeout=10) as resp:
                headers = resp.headers
        except HTTPError as err:
            headers = err.headers
        assert headers["Referrer-Policy"] == "no-referrer"
        assert headers["X-Frame-Options"] in ("DENY", "SAMEORIGIN")
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert ("frame-ancestors 'none'" in headers["Content-Security-Policy"]
                or "frame-ancestors 'self'" in headers["Content-Security-Policy"])
        assert "base-uri 'none'" in headers["Content-Security-Policy"]
        assert headers["Cache-Control"] == "no-store"


def test_content_disposition_is_latin1_safe_and_injection_free():
    for name in ("\u092c\u093f\u0932.pdf", 'a"; filename="evil.exe', "x\r\nSet-Cookie: a=b.csv", "\u20b9inv.pdf"):
        header = content_disposition(name)
        header.encode("latin-1")
        assert "\r" not in header and "\n" not in header
        assert header.count('"') == 2
        assert "filename*=UTF-8''" in header


def test_unicode_filename_share_download_succeeds(server):
    root, _ = server
    name, kind, data = csv_file("invoice", "INV-UNI")
    saved, _ = call(root, "/api/cases", {**payload([("\u092c\u093f\u0932.csv", kind, data)]), "title": "Unicode"})
    case_id = saved["saved"]["seal"]["case_id"]
    share, _ = call(root, f"/api/cases/{case_id}/shares", {"expires_hours": 2, "consent_confirmed": True})
    file_hash = saved["saved"]["seal"]["inputs"]["files"][0]["hash"]
    with urlopen(root + f"/api/shares/{share['token']}/files/{file_hash}", timeout=15) as resp:
        assert resp.status == 200 and resp.read() == data
        assert "filename*=UTF-8''%E0%A4%AC" in resp.headers["Content-Disposition"]


@pytest.mark.parametrize("length", ["-5", "abc", "99999999999", ""])
def test_bad_content_length_is_rejected(server, length):
    root, httpd = server
    conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
    conn.putrequest("POST", "/api/reconcile")
    conn.putheader("Content-Type", "application/json")
    conn.putheader("Content-Length", length)
    conn.endheaders()
    resp = conn.getresponse()
    assert resp.status == 400
    conn.close()


def test_malformed_json_bodies_return_400_not_crash(server):
    root, _ = server
    for raw in (b"[" * 100000 + b"]" * 100000, b"{\"files\": 5}", b"null", b"\xff\xfe", b"{\"files\": [{\"content\": 1}]}"):
        assert status_of(root, "/api/reconcile", raw=raw) == 400
    assert status_of(root, "/api/reconcile", raw=b"{}", content_type="text/plain") == 400
    assert status_of(root, "/api/verify", raw=json.dumps({"seal": {"inputs": {"files": "abc"}}}).encode()) == 400


def test_foreign_origin_and_host_are_rejected_on_heavy_and_data_routes(server):
    root, _ = server
    shop, _ = call(root, "/api/shops", {"name": "Origin Shop", "catalog": LEDGER_CATALOG})
    for path in (f"/api/shops/{shop['id']}/position", f"/api/shops/{shop['id']}/cover-check", "/api/broker/summary",
                 "/api/vault/health", "/api/cases"):
        assert status_of(root, path, headers={"Origin": "https://evil.example"}) == 403
        assert status_of(root, path, headers={"Host": "evil.example"}) == 403
    assert status_of(root, "/api/detect-kind", {"name": "a.csv", "content": ""}, headers={"Origin": "null"}) == 403


def test_heavy_get_routes_respect_worker_cap(server):
    root, _ = server
    shop, _ = call(root, "/api/shops", {"name": "Busy Shop", "catalog": LEDGER_CATALOG})
    acquired = [WORKERS.acquire(blocking=False) for _ in range(2)]
    try:
        assert all(acquired)
        for path in (f"/api/shops/{shop['id']}/position", "/api/broker/summary"):
            assert status_of(root, path) == 429
        assert status_of(root, "/api/detect-kind", {"name": "a.png", "content": base64.b64encode(b"x").decode(),
                                                    "allow_ocr": True}) == 429
        # Without OCR the light path still answers while workers are busy
        result, _ = call(root, "/api/detect-kind", {"name": "sales.csv", "content": base64.b64encode(b"x").decode(),
                                                    "allow_ocr": "true"})
        assert result["method"] in {"filename", "unknown"}
    finally:
        for ok in acquired:
            if ok:
                WORKERS.release()


def test_connection_cap_refuses_extra_clients(server):
    root, httpd = server
    taken = 0
    while httpd._connections.acquire(blocking=False):
        taken += 1
    try:
        assert taken == httpd.max_connections
        with pytest.raises((HTTPError, URLError, http.client.RemoteDisconnected, ConnectionError)) as err:
            urlopen(root + "/api/demo", timeout=5)
        if isinstance(err.value, HTTPError):
            assert err.value.code == 503
    finally:
        for _ in range(taken):
            httpd._connections.release()
    with urlopen(root + "/api/demo", timeout=10) as resp:
        assert resp.status == 200


# ---------- Bundles: forged, malformed, zip tricks ----------

def build_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, data in entries:
            archive.writestr(zipfile.ZipInfo(name), data)
    return buf.getvalue()


def test_bundle_parser_rejects_malformed_and_hostile_archives(tmp_path):
    vault = Vault(tmp_path / "bundle.sqlite3")
    fake_seal = {"seal": {"schema": 1, "case_id": "a" * 32, "version": 1, "sealed_at": "x", "previous_seal": None,
                          "seal": "b" * 64, "inputs": {"files": "abc"}}}
    hostile = [
        b"not a zip",
        build_zip([("evidence.json", json.dumps(fake_seal))]),
        build_zip([("evidence.json", json.dumps({**fake_seal, "seal": {**fake_seal["seal"], "inputs": {"files": [{"name": 1}]}}}))]),
        build_zip([("evidence.json", "[" * 50000)]),
        build_zip([("evidence.json", "{}"), ("evidence.json", "{}")]),
        build_zip([(f"f{i}.txt", "x") for i in range(90)] + [("evidence.json", "{}")]),
        build_zip([("C:evil.txt", "x"), ("evidence.json", "{}")]),
        build_zip([("../escape.txt", "x"), ("evidence.json", "{}")]),
        build_zip([("/abs.txt", "x"), ("evidence.json", "{}")]),
        build_zip([("evidence.json", " " * (4 * 1024 * 1024 + 1))]),
        build_zip([("readme.txt", "no evidence")]),
    ]
    for archive in hostile:
        with pytest.raises(DocumentError):
            vault.verify_bundle(archive)
        with pytest.raises(DocumentError):
            vault.unpack_bundle(archive)


def test_forged_bundle_is_intact_but_unregistered_and_comments_are_sanitised(server, tmp_path):
    root, httpd = server
    saved, _ = call(root, "/api/cases", {**payload(), "title": "Bundle Source"})
    case_id = saved["saved"]["seal"]["case_id"]
    with urlopen(root + f"/api/cases/{case_id}/bundle", timeout=20) as resp:
        genuine = resp.read()
    # Rebuild the archive with injected surveyor comments (not covered by the seal)
    with zipfile.ZipFile(io.BytesIO(genuine)) as archive:
        entries = [(n, archive.read(n)) for n in archive.namelist()]
    bad_comments = {"comments": [
        {"row_id": "r1", "decision": "accepted", "reviewer": "Real Name", "comment": "ok"},
        {"row_id": "r2", "decision": "approved_payout", "reviewer": "X Y", "comment": "pay"},
        {"row_id": "r3", "decision": "queried", "reviewer": "Evil\u202eName", "comment": "note text"},
        {"row_id": "r4" * 200, "decision": "accepted", "reviewer": "Long Row", "comment": ""},
        "not a dict",
    ] + [{"row_id": f"x{i}", "decision": "accepted", "reviewer": "Bulk Reviewer", "comment": ""} for i in range(500)]}
    entries.append(("surveyor-review.json", json.dumps(bad_comments).encode()))
    forged = build_zip(entries)
    # A different vault never sealed it: intact yet unregistered
    other = Vault(tmp_path / "other.sqlite3")
    unpacked = other.unpack_bundle(forged)
    assert unpacked["verification"]["intact"] is True and unpacked["verification"]["registered"] is False
    comments = unpacked["surveyor_comments"]
    assert len(comments) <= 200 and all(c["unverified"] for c in comments)
    assert comments[0]["reviewer"] == "Real Name"
    assert not any(c["row_id"] in {"r2", "r3"} or len(c["row_id"]) > 160 for c in comments)


# ---------- Redaction and masked shares ----------

def test_redaction_covers_case_variants_split_phones_accounts_and_devanagari_digits():
    text = ("pan abcde1234f gstin 27abcde1234f1z5 ifsc hdfc0001234 call 98765 43210 or +91-98765-43210 "
            "A/c No: 1234 5678 9012 345 \u096f\u096e\u096d\u096c\u096b\u096a\u0969\u0968\u0967\u0966 "
            "Cardamom Tea 250g 10 packs 2026-11-16 TEA-250 VG-2048 qty 1234")
    out = redact_pii(text)
    for secret in ("abcde1234f", "27abcde1234f1z5", "hdfc0001234", "98765 43210", "98765-43210", "1234 5678 9012 345",
                   "\u096f\u096e\u096d\u096c\u096b\u096a\u0969\u0968\u0967\u0966"):
        assert secret not in out, secret
    assert "Cardamom Tea 250g 10 packs 2026-11-16 TEA-250 VG-2048 qty 1234" in out
    assert redact_pii("") == "" and redact_pii(None) is None


def test_redact_export_masks_every_free_text_field():
    export = {
        "stock": [{"evidence": [{"source": {"text": "ph 9876543210", "issuer": "x@y.com"}, "review_note": "pan ABCDE1234F"}]}],
        "review": [{"source": {"text": "mail a@b.in"}}],
        "excluded": [{"source": {"text": "upi shop@paytm", "issuer": "9876543210"}}],
        "documents": [{"issuer": "owner 9876543210", "einvoice": {"seller_gstin": "27ABCDE1234F1Z5", "irn": "ab" * 32}}],
        "seal": {"inputs": {"overrides": {"r": {"sku": "A", "note": "spoke to 9876543210"}}}},
    }
    masked = redact_export(export)
    raw = json.dumps(masked)
    for secret in ("9876543210", "x@y.com", "ABCDE1234F", "a@b.in", "shop@paytm", "27ABCDE1234F1Z5", "ab" * 32):
        assert secret not in raw, secret
    assert masked["redacted"] is True and "9876543210" in json.dumps(export), "input is not mutated"


def test_review_text_rejects_bidi_and_invisible_controls():
    for bad in ("Evil\u202eName", "Zero\u200bWidth", "Tab\tName"):
        with pytest.raises(DocumentError):
            clean_reviewer(bad)
        with pytest.raises(DocumentError):
            clean_comment(bad + " note")
    assert clean_imported_comments([{"row_id": "a", "decision": "queried", "reviewer": "Ok Name", "comment": ""}]) == []


# ---------- CSV formula injection ----------

@pytest.mark.parametrize("value", ["=1+1", " =cmd", "\u00a0+SUM(A1)", "-2+3", "@x", "\uff1dHYPERLINK()", "\tz", "\uff0b1"])
def test_csv_cells_neutralise_formula_prefixes(value):
    assert _safe_csv_cell(value).startswith("'")
    assert _safe_csv_cell(value, is_numeric=True).startswith("'"), "strings are never trusted as numeric"


def test_csv_cells_keep_real_numbers():
    assert _safe_csv_cell(-24, is_numeric=True) == "-24"
    assert _safe_csv_cell(0, is_numeric=True) == "0"
    assert _safe_csv_cell(True, is_numeric=True) == "True"
    assert _safe_csv_cell(None) == ""


# ---------- Vault: atomic backup ----------

def test_backup_overwrite_is_atomic_and_leaves_no_partials(tmp_path):
    vault = Vault(tmp_path / "v.sqlite3")
    dest = tmp_path / "out" / "backup.sqlite3"
    first = vault.backup_to_file(dest)
    second = vault.backup_to_file(dest)
    assert first["ok"] and second["ok"] and dest.is_file()
    assert not [p for p in dest.parent.iterdir() if p.name.endswith(".partial")]
    assert Vault(dest).integrity_check()["ok"]


def test_cli_bounded_reads_atomic_writes_and_nested_json(tmp_path):
    from stockproof.__main__ import _cli_verify, _read_bounded, _write_atomic

    big = tmp_path / "big.json"
    big.write_bytes(b"x" * 2048)
    with pytest.raises(DocumentError, match="size limit"):
        _read_bounded(big, 1024, "Test file")
    with pytest.raises(DocumentError, match="not found"):
        _read_bounded(tmp_path / "missing.json", 1024, "Test file")

    out = tmp_path / "nested" / "out.csv"
    _write_atomic(out, b"a,b\r\n1,2\r\n")
    assert out.read_bytes() == b"a,b\r\n1,2\r\n"
    assert not [p for p in out.parent.iterdir() if p.name.endswith(".partial")]

    deep = tmp_path / "deep.json"
    deep.write_bytes(b"[" * 5000 + b"]" * 5000)
    assert _cli_verify([str(deep), "--database", str(tmp_path / "v.sqlite3"), "--json"]) == 1
