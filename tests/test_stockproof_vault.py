import base64
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from stockproof.__main__ import FIXTURES, Handler, StockProofServer, parse_request, run_reconcile
from stockproof.documents import DocumentError
from stockproof.store import MAX_VERSIONS, CaseNotFound, Vault, canonical
from tests.test_stockproof import csv_file, get_sku, payload


NOTE = "Checked the shop shorthand against the shelf label."


def sealed(vault, request, title="Flood case", case_id=None):
    uploads, args = parse_request(request)
    return vault.save(title, uploads, args, run_reconcile(uploads, args), case_id)


def broom_review(vault_export):
    held = next(item for item in vault_export["review"] if item.get("resolution") == "confirm_sku")
    return {held["id"]: {"sku": "BROOM-01", "note": NOTE}}


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path / "vault.sqlite3")


def call(root, path, body=None, method=None, headers=None):
    request = Request(root + path, data=None if body is None else json.dumps(body).encode(), method=method,
                      headers={"Content-Type": "application/json", **(headers or {})})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


@pytest.fixture
def server(tmp_path):
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = Vault(tmp_path / "http.sqlite3")
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", httpd.vault
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def test_versions_chain_and_identical_inputs_do_not_add_a_version(vault):
    first, created = sealed(vault, payload())
    assert created and first["seal"]["version"] == 1 and first["seal"]["previous_seal"] is None
    case_id = first["seal"]["case_id"]
    again, created_again = sealed(vault, payload(), case_id=case_id)
    assert not created_again and again["seal"]["seal"] == first["seal"]["seal"]

    reviewed = {**payload(), "overrides": broom_review(first)}
    second, created = sealed(vault, reviewed, case_id=case_id)
    assert created and second["seal"]["version"] == 2 and second["seal"]["previous_seal"] == first["seal"]["seal"]
    assert second["status"] == "reconciled" and first["status"] == "provisional"
    assert vault.version(case_id, 1)["seal"]["seal"] == first["seal"]["seal"]
    assert [case["versions"] for case in vault.list()] == [2]
    assert vault.audit_intact()


def test_verify_detects_edits_and_unknown_vaults(vault, tmp_path):
    export, _ = sealed(vault, payload())
    browser_copy = json.loads(json.dumps(export))
    assert vault.verify(browser_copy)["registered"]

    edited = json.loads(json.dumps(export))
    get_sku(edited)["balance"] = 600
    result = vault.verify(edited)
    assert not result["intact"] and not result["registered"] and "changed after it was sealed" in result["verdict"]

    moved = json.loads(json.dumps(export))
    moved["seal"]["inputs"]["end"] = "2026-11-17"
    assert not vault.verify(moved)["intact"]

    other = Vault(tmp_path / "other.sqlite3").verify(export)
    assert other["intact"] and not other["registered"]
    with pytest.raises(DocumentError, match="no StockProof seal"):
        vault.verify({key: value for key, value in export.items() if key != "seal"})


def test_seal_survives_a_javascript_number_round_trip(vault):
    export, _ = sealed(vault, payload())
    assert b"1.0" not in canonical(export)
    row = next(entry for entry in get_sku(export)["evidence"] if entry["similarity"] == 1)
    row["similarity"] = 1.0
    assert vault.verify(export)["registered"]


def test_delete_erases_documents_unless_another_case_uses_them(vault):
    first, _ = sealed(vault, payload(), "Case A")
    extra = csv_file("invoice", "INV-EXTRA", qty="3")
    second, _ = sealed(vault, payload([extra]), "Case B")
    shared, _ = sealed(vault, payload([extra]), "Case C")
    with sqlite3.connect(vault.path) as db:
        assert db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 5
    vault.delete(first["seal"]["case_id"])
    vault.delete(second["seal"]["case_id"])
    with sqlite3.connect(vault.path) as db:
        assert db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM versions").fetchone()[0] == 1
        assert b"Cardamom" not in b"".join(str(tuple(row)).encode() for row in db.execute("SELECT * FROM audit"))
    assert [case["id"] for case in vault.list()] == [shared["seal"]["case_id"]]
    assert not vault.verify(first)["registered"] and vault.audit_intact()
    with pytest.raises(CaseNotFound):
        vault.delete(first["seal"]["case_id"])


def test_limits_titles_and_unknown_cases(vault):
    with pytest.raises(DocumentError, match="title"):
        sealed(vault, payload(), title="  ")
    with pytest.raises(CaseNotFound):
        sealed(vault, payload(), case_id="0" * 32)
    with pytest.raises(CaseNotFound):
        vault.version("../etc")
    export, _ = sealed(vault, payload())
    case_id = export["seal"]["case_id"]
    with sqlite3.connect(vault.path) as db:
        db.execute("UPDATE versions SET number = ? WHERE case_id = ?", (MAX_VERSIONS, case_id))
    with pytest.raises(DocumentError, match="up to 50 versions"):
        sealed(vault, {**payload(), "coverage_attested": False}, case_id=case_id)


def test_tampered_audit_chain_is_detected(vault):
    sealed(vault, payload())
    with sqlite3.connect(vault.path) as db:
        db.execute("UPDATE audit SET action = 'case_viewed' WHERE seq = 1")
    assert not vault.audit_intact()


def test_http_save_open_verify_delete(server):
    root, vault = server
    saved = call(root, "/api/cases", {**payload(), "title": "Synthetic shop flood example"})
    assert saved["created"] and get_sku(saved["saved"])["balance"] == 60
    case_id = saved["saved"]["seal"]["case_id"]

    forged = {**payload(), "title": "Forged", "case_id": case_id, "report": {"status": "reconciled", "stock": []}}
    assert not call(root, "/api/cases", forged)["created"]

    listing = call(root, "/api/cases")["cases"]
    assert [(case["id"], case["versions"], case["status"]) for case in listing] == [(case_id, 1, "provisional")]

    opened = call(root, f"/api/cases/{case_id}")
    originals = {file["name"]: base64.b64decode(file["content"]) for file in payload()["files"]}
    assert {file["name"]: base64.b64decode(file["content"]) for file in opened["files"]} == originals
    assert [entry["action"] for entry in opened["audit"]] == ["case_created", "version_sealed"]
    assert opened["latest"]["seal"]["title"] == "Forged" and len(opened["history"]) == 1

    export = call(root, f"/api/cases/{case_id}/versions/1")
    assert call(root, "/api/verify", export)["registered"]
    export["stock"][0]["balance"] += 1
    assert not call(root, "/api/verify", export)["intact"]

    for path, body, method in (("/api/cases", None, None), (f"/api/cases/{case_id}", None, "DELETE"),
                               ("/api/verify", export, None)):
        with pytest.raises(HTTPError) as error:
            call(root, path, body, method, {"Origin": "https://another.example"})
        assert error.value.code == 403
    for path, method in ((f"/api/cases/{case_id}/versions/9", None), ("/api/cases/" + "f" * 32, "DELETE"),
                         ("/api/cases/not-a-case", None)):
        with pytest.raises(HTTPError) as error:
            call(root, path, method=method)
        assert error.value.code == 404
    with pytest.raises(HTTPError) as error:
        call(root, "/api/cases", {**payload(), "title": ""})
    assert error.value.code == 400

    assert call(root, f"/api/cases/{case_id}", method="DELETE") == {"deleted": case_id}
    assert call(root, "/api/cases")["cases"] == [] and vault.audit_intact()


def test_server_without_a_vault_reports_storage_disabled():
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            with pytest.raises(HTTPError) as error:
                call(f"http://127.0.0.1:{httpd.server_port}", "/api/cases")
            assert error.value.code == 400 and "not enabled" in json.load(error.value)["error"]
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def test_version_diff_and_evidence_bundle_zip_with_cli_verify(server, tmp_path):
    root, vault = server
    v1 = call(root, "/api/cases", {**payload(), "title": "Diff and Bundle Case"})["saved"]
    case_id = v1["seal"]["case_id"]
    reviewed = {**payload(), "title": "Diff and Bundle Case", "case_id": case_id, "overrides": broom_review(v1)}
    v2 = call(root, "/api/cases", reviewed)["saved"]
    assert v2["seal"]["version"] == 2

    diff = call(root, f"/api/cases/{case_id}/diff?from=1&to=2")
    assert diff["directly_chained"] is True
    assert diff["status"] == {"from": "provisional", "to": "reconciled", "changed": True}
    assert len(diff["overrides"]["added"]) == 1
    assert diff["review_counts"] == {"from": 1, "to": 0}
    broom_delta = next(c for c in diff["stock_changes"] if c["sku"] == "BROOM-01")
    assert broom_delta["from"]["balance"] == 8 and broom_delta["to"]["balance"] == 6 and broom_delta["delta_balance"] == -2

    # Export case ZIP bundle and verify contents
    with urlopen(root + f"/api/cases/{case_id}/bundle?version=2", timeout=20) as resp:
        bundle_bytes = resp.read()
    with zipfile.ZipFile(io.BytesIO(bundle_bytes), "r") as zf:
        names = set(zf.namelist())
        assert {"evidence.json", "SHA256SUMS.txt", "README-VERIFY.txt", "originals/supplier-return.png"} <= names
        assert zf.read("originals/supplier-return.png") == (FIXTURES / "supplier-return.png").read_bytes()

    # CLI verify on ZIP bundle -> exit 0 (registered)
    bundle_path = tmp_path / "case-v2.zip"
    bundle_path.write_bytes(bundle_bytes)
    cli_ok = subprocess.run(
        [sys.executable, "-m", "stockproof", "verify", str(bundle_path), "--database", vault.path, "--json"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=False,
    )
    assert cli_ok.returncode == 0
    parsed = json.loads(cli_ok.stdout)
    assert parsed["registered"] is True and parsed["originals_intact"] is True and parsed["originals_checked"] == 4

    # Tamper one original inside the ZIP -> CLI verify fails (exit 1)
    tampered_path = tmp_path / "tampered.zip"
    with zipfile.ZipFile(io.BytesIO(bundle_bytes), "r") as zin, zipfile.ZipFile(tampered_path, "w") as zout:
        for item in zin.infolist():
            data = b"tampered-bytes" if item.filename == "originals/opening-count.csv" else zin.read(item.filename)
            zout.writestr(item, data)
    cli_bad = subprocess.run(
        [sys.executable, "-m", "stockproof", "verify", str(tampered_path), "--database", vault.path, "--json"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=False,
    )
    assert cli_bad.returncode == 1
    bad_parsed = json.loads(cli_bad.stdout)
    assert bad_parsed["intact"] is False and bad_parsed["mismatched_originals"] == ["originals/opening-count.csv"]

    # Surveyor share ZIP bundle includes surveyor-review.json
    share = call(root, f"/api/cases/{case_id}/shares", {"label": "Bundle Surveyor", "expires_hours": 12, "consent_confirmed": True})
    row_id = get_sku(v2)["evidence"][0]["id"]
    call(root, f"/api/shares/{share['token']}/comments", {
        "row_id": row_id, "decision": "accepted", "reviewer": "S. Rao", "comment": "Verified.",
    })
    with urlopen(root + f"/api/shares/{share['token']}/bundle", timeout=20) as resp:
        share_zip = resp.read()
    with zipfile.ZipFile(io.BytesIO(share_zip), "r") as zf:
        assert {"surveyor-review.json", "stock-schedule.csv", "SHA256SUMS.txt"} <= set(zf.namelist())
        assert "stock-schedule.csv" in zf.read("SHA256SUMS.txt").decode("utf-8")
        assert "TEA-250,Cardamom Tea 250 g,pack,0,120,36,24,60,60," in zf.read("stock-schedule.csv").decode("utf-8")
        rev = json.loads(zf.read("surveyor-review.json").decode("utf-8"))
        assert len(rev["comments"]) == 1 and rev["registry_check"]["registered"] is True

    # HTTP /api/verify-bundle on clean and tampered ZIP + origin gate
    http_ok = call(root, "/api/verify-bundle", {"content": base64.b64encode(bundle_bytes).decode()})
    assert http_ok["registered"] is True and http_ok["originals_checked"] == 4
    http_bad = call(root, "/api/verify-bundle", {"content": base64.b64encode(tampered_path.read_bytes()).decode()})
    assert http_bad["intact"] is False and http_bad["mismatched_originals"] == ["originals/opening-count.csv"]
    with pytest.raises(HTTPError) as err:
        call(root, "/api/verify-bundle", {"content": base64.b64encode(bundle_bytes).decode()},
             headers={"Origin": "https://other.example"})
    assert err.value.code == 403

    # HTTP /api/import-bundle unpacks verified share bundle (including surveyor comments), rejects tampered/traversal ZIPs + origin gate
    imported = call(root, "/api/import-bundle", {"content": base64.b64encode(share_zip).decode()})
    assert imported["verification"]["registered"] is True and imported["title"] == "Diff and Bundle Case"
    assert len(imported["files"]) == 4 and len(imported["overrides"]) == 1
    assert len(imported["surveyor_comments"]) == 1 and imported["surveyor_comments"][0]["reviewer"] == "S. Rao"

    with pytest.raises(HTTPError) as err:
        call(root, "/api/import-bundle", {"content": base64.b64encode(tampered_path.read_bytes()).decode()})
    assert err.value.code == 400

    traversal_buf = io.BytesIO()
    with zipfile.ZipFile(traversal_buf, "w") as zbad:
        zbad.writestr("../escape.txt", b"nope")
    with pytest.raises(HTTPError) as err:
        call(root, "/api/import-bundle", {"content": base64.b64encode(traversal_buf.getvalue()).decode()})
    assert err.value.code == 400

    with pytest.raises(HTTPError) as err:
        call(root, "/api/import-bundle", {"content": base64.b64encode(share_zip).decode()},
             headers={"Origin": "https://other.example"})
    assert err.value.code == 403

    # Origin gate on diff and bundle
    for path in (f"/api/cases/{case_id}/diff?from=1&to=2", f"/api/cases/{case_id}/bundle?version=2",
                 f"/api/shares/{share['token']}/bundle", "/api/vault/backup"):
        with pytest.raises(HTTPError) as err:
            urlopen(Request(root + path, headers={"Origin": "https://other.example"}), timeout=10)
        assert err.value.code == 403


def test_atomic_vault_backup_http_and_cli(server, tmp_path):
    root, vault = server
    call(root, "/api/cases", {**payload(), "title": "Backup Test Case"})

    # HTTP GET /api/vault/backup returns a verified SQLite file + matching SHA-256 header
    with urlopen(root + "/api/vault/backup", timeout=20) as resp:
        backup_bytes = resp.read()
        header_sha = resp.headers.get("X-StockProof-SHA256")
    assert header_sha == hashlib.sha256(backup_bytes).hexdigest()
    http_backup_path = tmp_path / "http-backup.sqlite3"
    http_backup_path.write_bytes(backup_bytes)
    check = Vault(http_backup_path).integrity_check()
    assert check["ok"] is True and check["cases"] == 1 and check["versions_checked"] == 1

    # CLI `python -m stockproof backup <dest>` writes a verified SQLite snapshot -> exit 0
    cli_backup_path = tmp_path / "cli-backup.sqlite3"
    cli = subprocess.run(
        [sys.executable, "-m", "stockproof", "backup", str(cli_backup_path), "--database", vault.path, "--json"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=False,
    )
    assert cli.returncode == 0, cli.stdout + cli.stderr
    info = json.loads(cli.stdout)
    assert info["ok"] is True and info["sha256"] == hashlib.sha256(cli_backup_path.read_bytes()).hexdigest()
    assert Vault(cli_backup_path).integrity_check()["ok"] is True
