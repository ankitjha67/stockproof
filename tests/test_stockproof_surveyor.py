"""Tests for M5 surveyor review links, per-line accept/query comments and seal registry lookup."""

import json
import sqlite3
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from stockproof.__main__ import FIXTURES, Handler, StockProofServer, parse_request, run_reconcile
from stockproof.documents import DocumentError
from stockproof.redact import redact_pii
from stockproof.store import CaseNotFound, Vault
from tests.test_stockproof import csv_file, get_sku, payload


def sealed(vault, req, title="Surveyor case", case_id=None):
    uploads, args = parse_request(req)
    return vault.save(title, uploads, args, run_reconcile(uploads, args), case_id)


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path / "surveyor.sqlite3")


@pytest.fixture
def server(tmp_path):
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = Vault(tmp_path / "http-surveyor.sqlite3")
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


def test_seal_registry_lookup_returns_status_only(vault):
    export, _ = sealed(vault, payload(), title="Sensitive Shop Name")
    seal = export["seal"]["seal"]
    found = vault.lookup_seal(seal)
    assert found == {
        "registered": True, "seal": seal, "version": 1,
        "sealed_at": export["seal"]["sealed_at"], "status": "provisional",
    }
    assert "Sensitive" not in json.dumps(found)

    missing = vault.lookup_seal("0" * 64)
    assert missing == {"registered": False, "seal": "0" * 64, "version": None, "sealed_at": None, "status": None}

    with pytest.raises(DocumentError, match="64-character"):
        vault.lookup_seal("not-a-seal")


def test_share_lifecycle_comments_expiry_and_scoped_blobs(vault):
    export_a, _ = sealed(vault, payload(), title="Case A")
    case_a = export_a["seal"]["case_id"]
    extra = csv_file("invoice", "INV-SECRET", qty="9")
    export_b, _ = sealed(vault, payload([extra]), title="Case B")
    secret_hash = export_b["seal"]["inputs"]["files"][0]["hash"]

    share = vault.create_share(case_a, expires_hours=24, label="Surveyor Priya")
    token = share["token"]
    assert share["version"] == 1 and share["url"] == f"/share/{token}"

    opened = vault.open_share(token)
    assert opened["export"]["seal"]["seal"] == export_a["seal"]["seal"]
    assert opened["comments"] == []

    # Scoped blob download works for Case A's return slip, but rejects Case B's blob!
    return_file = next(f for f in export_a["seal"]["inputs"]["files"] if f["name"] == "supplier-return.png")
    name, data = vault.get_share_blob(token, return_file["hash"])
    assert name == "supplier-return.png" and data == (FIXTURES / "supplier-return.png").read_bytes()
    with pytest.raises(CaseNotFound, match="not found in this sealed version"):
        vault.get_share_blob(token, secret_hash)

    # Per-line accept and query comments
    row_id = get_sku(export_a)["evidence"][0]["id"]
    c1 = vault.add_review_comment(token, row_id, "accepted", "Priya Nair", "Verified against invoice.")
    c2 = vault.add_review_comment(token, row_id, "queried", "Priya Nair", "Confirm carton seal number.")
    assert c1["decision"] == "accepted" and c2["decision"] == "queried"

    # Rejects query without note, bogus row_id, or bad decision
    with pytest.raises(DocumentError, match="at least 4"):
        vault.add_review_comment(token, row_id, "queried", "Priya Nair", "")
    with pytest.raises(DocumentError, match="does not belong"):
        vault.add_review_comment(token, "nonexistent:1:1", "accepted", "Priya Nair", "ok")
    with pytest.raises(DocumentError, match="accepted or queried"):
        vault.add_review_comment(token, row_id, "rejected", "Priya Nair", "no")

    # Audit log must never contain comment prose and must remain hash-chain intact
    with sqlite3.connect(vault.path) as db:
        audit_text = b"".join(str(tuple(r)).encode() for r in db.execute("SELECT * FROM audit"))
        assert b"carton seal number" not in audit_text
    assert vault.audit_intact()

    # Expiry blocks access
    with sqlite3.connect(vault.path) as db:
        db.execute("UPDATE shares SET expires_at = '2020-01-01T00:00:00Z' WHERE token = ?", (token,))
    with pytest.raises(CaseNotFound, match="expired"):
        vault.open_share(token)

    # Revocation blocks access
    share2 = vault.create_share(case_a, expires_hours=48, label="Second link")
    vault.revoke_share(case_a, share2["token"])
    with pytest.raises(CaseNotFound, match="revoked"):
        vault.open_share(share2["token"])
    assert vault.audit_intact()


def test_http_surveyor_shares_comments_and_verify_registry(server):
    root, vault = server
    saved = call(root, "/api/cases", {**payload(), "title": "HTTP Flood Claim"})
    export = saved["saved"]
    case_id = export["seal"]["case_id"]
    seal = export["seal"]["seal"]

    # Public-style status-only registry endpoint
    reg = call(root, f"/verify/{seal}")
    assert reg["registered"] is True and reg["version"] == 1 and reg["status"] == "provisional"
    assert call(root, "/verify/" + "a" * 64)["registered"] is False

    # Create share link
    share = call(root, f"/api/cases/{case_id}/shares", {"label": "Panel Surveyor", "expires_hours": 12, "consent_confirmed": True})
    token = share["token"]
    shares = call(root, f"/api/cases/{case_id}/shares")["shares"]
    assert len(shares) == 1 and shares[0]["state"] == "active"

    # Read-only HTML page loads
    with urlopen(root + f"/share/{token}", timeout=15) as resp:
        html = resp.read().decode("utf-8")
    assert "Surveyor review" in html and "/surveyor.js" in html

    # Open share API, download original PNG, post comment
    opened = call(root, f"/api/shares/{token}")
    assert opened["export"]["seal"]["seal"] == seal
    ret_hash = next(f["hash"] for f in export["seal"]["inputs"]["files"] if f["name"] == "supplier-return.png")
    with urlopen(root + f"/api/shares/{token}/files/{ret_hash}", timeout=15) as resp:
        assert resp.read() == (FIXTURES / "supplier-return.png").read_bytes()

    row_id = get_sku(export)["evidence"][0]["id"]
    comment = call(root, f"/api/shares/{token}/comments", {
        "row_id": row_id, "decision": "queried", "reviewer": "R. Mehta", "comment": "Send stamped delivery challan.",
    })
    assert comment["decision"] == "queried"
    assert call(root, f"/api/cases/{case_id}/shares")["shares"][0]["queried_count"] == 1
    case_view = call(root, f"/api/cases/{case_id}")
    assert len(case_view["comments"]) == 1
    assert case_view["comments"][0]["comment"] == "Send stamped delivery challan."
    assert case_view["comments"][0]["version"] == 1 and case_view["comments"][0]["decision"] == "queried"

    # Origin gate on new routes
    for path, body, method in (
        (f"/verify/{seal}", None, None),
        (f"/api/cases/{case_id}/shares", {"expires_hours": 12}, "POST"),
        (f"/api/shares/{token}", None, None),
        (f"/api/cases/{case_id}/shares/{token}", None, "DELETE"),
    ):
        with pytest.raises(HTTPError) as err:
            call(root, path, body, method, {"Origin": "https://other.example"})
        assert err.value.code == 403

    # Revoke and verify 404 on subsequent open
    assert call(root, f"/api/cases/{case_id}/shares/{token}", method="DELETE") == {"revoked": token}
    with pytest.raises(HTTPError) as err:
        call(root, f"/api/shares/{token}")
    assert err.value.code == 404
    assert vault.audit_intact()


def test_dpdp_consent_withdrawal_revokes_shares_and_pii_redaction(server):
    root, vault = server
    sample_text = (
        "Issuer: Verma (+91 9876543210, owner@kirana.in, verma.store@paytm, GSTIN 27ABCDE1234F1Z5, "
        "PAN ABCDE1234F, IFSC HDFC0001234, ID 1234 5678 9012) Cardamom Tea 250g 10 packs 2026-11-16 TEA-250 VG-2048"
    )
    redacted = redact_pii(sample_text)
    assert "[REDACTED-PHONE]" in redacted and "[REDACTED-EMAIL]" in redacted
    assert "[REDACTED-UPI]" in redacted and "[REDACTED-GSTIN]" in redacted
    assert "[REDACTED-PAN]" in redacted and "[REDACTED-IFSC]" in redacted and "[REDACTED-ID]" in redacted
    for secret in ("9876543210", "owner@kirana.in", "verma.store@paytm", "27ABCDE1234F1Z5", "ABCDE1234F", "HDFC0001234"):
        assert secret not in redacted
    assert "Cardamom Tea 250g 10 packs 2026-11-16 TEA-250 VG-2048" in redacted

    pii_csv = (
        "document_id,issuer,date,item,quantity,unit\n"
        "INV-PII1,Verma 9876543210 owner@kirana.in,2026-11-10,Cardamom Tea 250 g,10,packs\n"
    ).encode("utf-8")
    saved = call(root, "/api/cases", {**payload([("pii.csv", "invoice", pii_csv)]), "title": "PII Case"})
    case_id = saved["saved"]["seal"]["case_id"]
    seal = saved["saved"]["seal"]["seal"]

    # Refuses share creation without DPDP consent confirmation
    with pytest.raises(HTTPError) as err:
        call(root, f"/api/cases/{case_id}/shares", {"consent_confirmed": False, "expires_hours": 12})
    assert err.value.code == 400

    # Share with consent + PII redaction masks excerpts while seal stays registered
    share = call(root, f"/api/cases/{case_id}/shares", {
        "label": "Redacted Surveyor", "expires_hours": 24, "consent_confirmed": True, "redact_pii": True,
    })
    token = share["token"]
    opened = call(root, f"/api/shares/{token}")
    assert opened["share"]["redact_pii"] is True
    row_id = opened["export"]["stock"][0]["evidence"][0]["id"]
    assert "[REDACTED-PHONE]" in opened["redacted_excerpts"][row_id]
    assert "[REDACTED-EMAIL]" in opened["redacted_excerpts"][row_id]
    assert call(root, f"/verify/{seal}")["registered"] is True

    # The server never sends raw PII on a masked link: no raw value anywhere in the JSON response
    raw_json = json.dumps(opened)
    for secret in ("9876543210", "owner@kirana.in"):
        assert secret not in raw_json, secret
    assert opened["export"]["redacted"] is True
    # Originals and bundles carry unmasked bytes, so they are withheld on masked links
    file_hash = opened["export"]["documents"][0]["hash"]
    for path in (f"/api/shares/{token}/files/{file_hash}", f"/api/shares/{token}/bundle"):
        with pytest.raises(HTTPError) as err:
            urlopen(root + path, timeout=15)
        assert err.value.code == 400

    # Withdrawing sharing consent atomically revokes active surveyor links!
    consents = call(root, f"/api/cases/{case_id}/consents")["consents"]
    assert len(consents) == 1 and consents[0]["state"] == "active"
    withdrawn = call(root, f"/api/cases/{case_id}/consents/{consents[0]['id']}", method="DELETE")
    assert withdrawn["revoked_shares"] == 1
    with pytest.raises(HTTPError) as err:
        call(root, f"/api/shares/{token}")
    assert err.value.code == 404
    assert vault.integrity_check()["ok"]
