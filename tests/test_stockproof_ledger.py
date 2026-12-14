"""Tests for the StockProof stock-ledger (M3) and cover-check (M4) layer."""

import base64
import json
import sqlite3
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from stockproof.__main__ import Handler, StockProofServer, parse_request, run_reconcile
from stockproof.documents import DocumentError
from stockproof.store import CaseNotFound, Vault
from tests.test_stockproof import csv_file, payload


FIXTURES = Path(__file__).resolve().parent.parent / "stockproof" / "fixtures"
LEDGER = FIXTURES / "ledger"
DEMO_DOCS = [
    ("opening-count.csv", "opening", "2026-11-01"),
    ("invoice-week1.csv", "invoice", "2026-11-05"),
    ("sales-week1.csv", "sale", "2026-11-07"),
    ("invoice-week2.csv", "invoice", "2026-11-12"),
    ("sales-week2.csv", "sale", "2026-11-14"),
    ("invoice-week3.csv", "invoice", "2026-11-19"),
    ("sales-week3.csv", "sale", "2026-11-22"),
]


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path / "ledger.sqlite3")


@pytest.fixture
def server(tmp_path):
    with StockProofServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.vault = Vault(tmp_path / "http-ledger.sqlite3")
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", httpd.vault
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def call(root, path, body=None, method=None, headers=None):
    request = Request(
        root + path,
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def load_demo_shop(vault, sum_insured=250000, policy="POL-001"):
    catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("Verma General Store", catalog, sum_insured, policy)
    for name, kind, day in DEMO_DOCS:
        vault.add_document(shop["id"], name, kind, (LEDGER / name).read_bytes(), day)
    return shop


def test_create_list_get_and_validation(vault):
    catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("Test Shop", catalog, 100000, "POL-001")
    shops = vault.list_shops()
    assert len(shops) == 1 and shops[0]["name"] == "Test Shop" and shops[0]["entries"] == 0
    detail = vault.get_shop(shop["id"])
    assert detail["entries"] == 0 and detail["weeks"] == [] and detail["documents"] == []

    with pytest.raises(DocumentError, match="catalog|headers"):
        vault.create_shop("Bad catalog", "not,valid,csv")
    with pytest.raises(DocumentError, match="Sum insured"):
        vault.create_shop("Bool sum", catalog, True)
    with pytest.raises(DocumentError, match="Sum insured"):
        vault.create_shop("Neg sum", catalog, -10)
    with pytest.raises(DocumentError, match="Policy number"):
        vault.create_shop("Bad policy", catalog, 1000, "POL\n01")


def test_shop_position_and_gaps_across_dates(vault):
    shop = load_demo_shop(vault)
    pos_w1 = vault.shop_position(shop["id"], "2026-11-07")
    tea_w1 = next(s for s in pos_w1["stock"] if s["sku"] == "TEA-250")
    assert (tea_w1["opening"], tea_w1["purchases"], tea_w1["sales"], tea_w1["balance"]) == (0, 120, 20, 100)
    assert pos_w1["gaps"] == [] and pos_w1["readiness"]["score"] == 100

    pos_w3 = vault.shop_position(shop["id"], "2026-11-22")
    tea_w3 = next(s for s in pos_w3["stock"] if s["sku"] == "TEA-250")
    assert (tea_w3["opening"], tea_w3["purchases"], tea_w3["sales"], tea_w3["balance"]) == (0, 288, 56, 232)
    assert pos_w3["documents"] == 7 and pos_w3["gaps"] == []

    pos_later = vault.shop_position(shop["id"], "2026-12-10")
    assert "2026-W48" in pos_later["gaps"] and pos_later["readiness"]["score"] < 100


def test_empty_shop_position_and_cover_check(vault):
    catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("Empty Shop", catalog, 100000, "POL-EMPTY")
    pos = vault.shop_position(shop["id"], "2026-11-22")
    assert pos["status"] == "provisional" and pos["stock"] == [] and pos["counted_rows"] == 0
    cc = vault.cover_check(shop["id"], "2026-11-22")
    assert cc["adequacy"] == "unknown" and cc["stock_value"] is None and cc["gap"] is None


def test_cover_check_documented_cost_and_adequacy_states(vault):
    shop = load_demo_shop(vault, sum_insured=250000, policy="POL-CC")
    cc = vault.cover_check(shop["id"], "2026-11-22")
    # 232*125 + 69*40 + 23*170 + 9*520 + 46*55 = 29000 + 2760 + 3910 + 4680 + 2530 = 42880
    assert cc["stock_value"] == 42880
    assert cc["gap"] == 250000 - 42880
    assert cc["adequacy"] == "partial"  # BROOM-01 has no documented invoice unit cost
    assert cc["unvalued_skus"] == ["BROOM-01"]
    assert "not insurance advice" in cc["notice"]
    tea = next(item for item in cc["items"] if item["sku"] == "TEA-250")
    assert tea["cost_per_unit"] == 125 and tea["value"] == 29000
    assert tea["cost_source"]["document_id"] == "INV-W3" and tea["cost_source"]["date"] == "2026-11-17"

    # Lower sum insured below documented stock value -> underinsured even with unvalued SKU
    vault.update_shop(shop["id"], sum_insured=35000)
    cc_under = vault.cover_check(shop["id"], "2026-11-22")
    assert cc_under["adequacy"] == "underinsured" and cc_under["gap"] == 35000 - 42880

    # Exact match with all SKUs valued -> adequate (zero gap must not become unknown!)
    one_sku = vault.create_shop("Single SKU", "sku,name,base_unit,aliases\nTEA-250,Cardamom Tea 250 g,pack,\n", 1200)
    opening = b"document_id,issuer,date,item,quantity,unit,sku\nOP-1,Shop,2026-11-01,Cardamom Tea 250 g,0,pack,TEA-250\n"
    inv = b"document_id,issuer,date,item,quantity,unit,unit_cost\nINV-1,Sup,2026-11-02,Cardamom Tea 250 g,10,packs,120\n"
    vault.add_document(one_sku["id"], "open.csv", "opening", opening, "2026-11-01")
    vault.add_document(one_sku["id"], "inv.csv", "invoice", inv, "2026-11-02")
    cc_exact = vault.cover_check(one_sku["id"], "2026-11-02")
    assert cc_exact["stock_value"] == 1200 and cc_exact["gap"] == 0 and cc_exact["adequacy"] == "adequate"


def test_cover_check_does_not_treat_missing_opening_as_balance(vault):
    catalog = "sku,name,base_unit,aliases\nTEA-250,Cardamom Tea 250 g,pack,\n"
    shop = vault.create_shop("No opening", catalog, 10000)
    inv = b"document_id,issuer,date,item,quantity,unit,unit_cost\nINV-1,Sup,2026-11-02,Cardamom Tea 250 g,10,packs,120\n"
    vault.add_document(shop["id"], "inv.csv", "invoice", inv, "2026-11-02")
    cc = vault.cover_check(shop["id"], "2026-11-02")
    assert cc["stock_value"] is None and cc["adequacy"] == "unknown"
    assert cc["items"][0]["balance"] is None and cc["items"][0]["value"] is None


def test_cover_check_requires_positive_sum_insured(vault):
    catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("No sum", catalog)
    with pytest.raises(DocumentError, match="sum insured"):
        vault.cover_check(shop["id"])


def test_case_delete_preserves_ledger_blobs_and_entry_delete_prunes(vault):
    catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("Blob Shop", catalog)
    extra = csv_file("invoice", "INV-SHARED", qty="5")
    entry = vault.add_document(shop["id"], extra[0], extra[1], extra[2], "2026-11-16")

    req = payload([extra])
    uploads, args = parse_request(req)
    saved, _ = vault.save("Shared Case", uploads, args, run_reconcile(uploads, args))
    vault.delete(saved["seal"]["case_id"])

    # Blob must STILL exist for the shop ledger!
    with sqlite3.connect(vault.path) as db:
        assert db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 1
    pos = vault.shop_position(shop["id"], "2026-11-16")
    assert pos["documents"] == 1

    # Now delete the ledger entry -> blob must be pruned
    vault.delete_ledger_entry(shop["id"], entry["id"])
    with sqlite3.connect(vault.path) as db:
        assert db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 0
    assert vault.audit_intact()


def test_max_shops_and_delete_shop(vault):
    catalog = "sku,name,base_unit,aliases\nA,A,pack,"
    ids = [vault.create_shop(f"Shop {i}", catalog)["id"] for i in range(10)]
    with pytest.raises(DocumentError, match="up to 10"):
        vault.create_shop("One too many", catalog)
    vault.delete_shop(ids[0])
    assert len(vault.list_shops()) == 9
    with pytest.raises(CaseNotFound):
        vault.get_shop(ids[0])
    assert vault.audit_intact()


def test_http_shop_ledger_cover_check_and_origin_gate(server):
    root, vault = server
    demo = call(root, "/api/ledger-demo")
    assert demo["sum_insured"] == 250000 and len(demo["weeks"]) == 4

    created = call(root, "/api/shops", {
        "name": "HTTP Kirana", "catalog": demo["catalog"],
        "sum_insured": 250000, "policy_number": "PIB-HTTP-1",
    })
    shop_id = created["id"]
    assert len(call(root, "/api/shops")["shops"]) == 1

    entry_ids = []
    for name, kind, day in DEMO_DOCS:
        res = call(root, f"/api/shops/{shop_id}/documents", {
            "name": name, "kind": kind, "date": day,
            "content": base64.b64encode((LEDGER / name).read_bytes()).decode(),
        })
        entry_ids.append(res["id"])

    entries = call(root, f"/api/shops/{shop_id}/documents")["entries"]
    assert len(entries) == 7

    # Query-string as_of must work
    pos = call(root, f"/api/shops/{shop_id}/position?as_of=2026-11-22")
    tea = next(s for s in pos["stock"] if s["sku"] == "TEA-250")
    assert tea["balance"] == 232 and pos["readiness"]["score"] == 100

    cc = call(root, f"/api/shops/{shop_id}/cover-check?as_of=2026-11-22")
    assert cc["stock_value"] == 42880 and cc["adequacy"] == "partial"

    # Update policy and verify underinsured
    call(root, f"/api/shops/{shop_id}", {"sum_insured": 30000, "policy_number": "PIB-HTTP-2"})
    cc2 = call(root, f"/api/shops/{shop_id}/cover-check?as_of=2026-11-22")
    assert cc2["adequacy"] == "underinsured" and cc2["policy_number"] == "PIB-HTTP-2"

    # Claim inputs endpoint returns all 7 files for Stage 3 handoff
    claim_inputs = call(root, f"/api/shops/{shop_id}/claim-inputs?as_of=2026-11-22")
    assert len(claim_inputs["files"]) == 7 and claim_inputs["start"] == "2026-11-01" and claim_inputs["end"] == "2026-11-22"

    # Delete one entry
    assert call(root, f"/api/shops/{shop_id}/documents/{entry_ids[-1]}", method="DELETE") == {"deleted": entry_ids[-1]}
    assert len(call(root, f"/api/shops/{shop_id}/documents")["entries"]) == 6

    # Origin gate on shop routes
    for path, method in ((f"/api/shops/{shop_id}", None), (f"/api/shops/{shop_id}/position?as_of=2026-11-22", None),
                         (f"/api/shops/{shop_id}", "DELETE")):
        with pytest.raises(HTTPError) as err:
            call(root, path, method=method, headers={"Origin": "https://evil.example"})
        assert err.value.code == 403

    # 404 on unknown shop documents / position
    for path in ("/api/shops/" + "f" * 32 + "/documents", "/api/shops/" + "f" * 32 + "/position?as_of=2026-11-22"):
        with pytest.raises(HTTPError) as err:
            call(root, path)
        assert err.value.code == 404

    assert call(root, f"/api/shops/{shop_id}", method="DELETE") == {"deleted": shop_id}
    assert call(root, "/api/shops")["shops"] == []
    assert vault.audit_intact()


def test_broker_portfolio_summary_and_origin_gate(server):
    root, vault = server
    load_demo_shop(vault, sum_insured=250000, policy="POL-OK")
    load_demo_shop(vault, sum_insured=30000, policy="POL-UNDER")

    summary = call(root, "/api/broker/summary")
    assert summary["total_shops"] == 2
    assert summary["claim_ready_shops"] == 2
    assert summary["underinsured_shops"] == 1
    assert summary["total_documented_stock_value"] == 42880 * 2
    assert summary["total_sum_insured"] == 280000
    assert "not insurance advice" in summary["notice"]

    with pytest.raises(HTTPError) as err:
        call(root, "/api/broker/summary", headers={"Origin": "https://other.example"})
    assert err.value.code == 403


def test_update_shop_catalog_and_alias_referential_integrity(server):
    root, vault = server
    base_catalog = (LEDGER / "catalog.csv").read_text(encoding="utf-8")
    shop = vault.create_shop("Catalog Shop", base_catalog, 100000, "POL-CAT")
    shop_id = shop["id"]
    alias = vault.add_shop_alias(shop_id, "JH-BDL", "BROOM-01", "Shelf shorthand verified.")

    # Adding a new SKU succeeds over HTTP
    expanded_catalog = base_catalog.strip() + "\nSUGAR-1KG,Refined Sugar 1 kg,bag,Chini 1kg\n"
    res = call(root, f"/api/shops/{shop_id}", {"catalog": expanded_catalog})
    assert res == {"updated": True}
    detail = call(root, f"/api/shops/{shop_id}")
    assert any(p["sku"] == "SUGAR-1KG" for p in detail["catalog_products"])

    # Removing a SKU that has an active remembered alias is rejected with 400
    without_broom = "\n".join(line for line in expanded_catalog.splitlines() if not line.startswith("BROOM-01,")) + "\n"
    with pytest.raises(HTTPError) as err:
        call(root, f"/api/shops/{shop_id}", {"catalog": without_broom})
    assert err.value.code == 400

    # After removing the alias, dropping BROOM-01 succeeds cleanly
    vault.delete_shop_alias(shop_id, alias["id"])
    assert call(root, f"/api/shops/{shop_id}", {"catalog": without_broom}) == {"updated": True}
    assert vault.integrity_check()["ok"]


def test_ledger_idempotent_duplicate_guard_and_extended_packaged_units(tmp_path):
    from stockproof.reconcile import reconcile

    vault = Vault(tmp_path / "ledger-dup.sqlite3")
    catalog = (
        "sku,name,base_unit,aliases\n"
        "OIL-POUCH,Sunflower Oil 1L Pouch,pouch,Oil Pouch\n"
        "GHEE-JAR,Cow Ghee 500ml Jar,jar,Ghee Jar\n"
        "BISC-TIN,Butter Biscuit Tin,tin,Biscuit Tin\n"
        "PASTE-TUBE,Herbal Toothpaste 150g,tube,Toothpaste Tube\n"
        "SHAMP-SAC,Herbal Shampoo Sachet,sachet,Shampoo Sachet\n"
    )
    shop = vault.create_shop("Kirana Packaged Units", catalog)
    opening_csv = (
        "document_id,issuer,date,item,quantity,unit,units_per_pack\n"
        "OPEN-1,Kirana Packaged Units,2026-11-01,Sunflower Oil 1L Pouch,10,pouches,\n"
        "OPEN-1,Kirana Packaged Units,2026-11-01,Cow Ghee 500ml Jar,4,jars,\n"
        "OPEN-1,Kirana Packaged Units,2026-11-01,Butter Biscuit Tin,2,tins,\n"
        "OPEN-1,Kirana Packaged Units,2026-11-01,Herbal Toothpaste 150g,6,tubes,\n"
        "OPEN-1,Kirana Packaged Units,2026-11-01,Herbal Shampoo Sachet,50,sachets,\n"
    ).encode("utf-8")
    invoice_txt = (
        "PURCHASE INVOICE\nInvoice No: INV-PK-10\nSupplier: Metro FMCG\nDate: 04-Nov-2026\n"
        "Item | Qty | Unit | Pack\n"
        "Sunflower Oil 1L Pouch | 2 | cartons | 10 pouches\n"
        "Cow Ghee 500ml Jar | 1 | box | 6 jars\n"
    ).encode("utf-8")

    # Adding the same opening file twice with same kind is idempotent (duplicate=True, 1 entry kept)
    first = vault.add_document(shop["id"], "opening.csv", "opening", opening_csv, "2026-11-01")
    second = vault.add_document(shop["id"], "opening-copy.csv", "opening", opening_csv, "2026-11-01")
    assert first["duplicate"] is False and second["duplicate"] is True and first["id"] == second["id"]
    assert len(vault.list_ledger_entries(shop["id"])) == 1

    # Uploading identical bytes under a conflicting kind is rejected before polluting the ledger
    with pytest.raises(DocumentError, match="already in the ledger as Opening count"):
        vault.add_document(shop["id"], "wrong-kind.csv", "sale", opening_csv, "2026-11-01")

    inv = vault.add_document(shop["id"], "invoice.txt", "invoice", invoice_txt, "2026-11-04")
    assert inv["duplicate"] is False
    assert len(vault.list_ledger_entries(shop["id"])) == 2

    # Extended whole packaged units reconcile cleanly across CSV and TXT pack-factor rows
    report = reconcile(
        [("opening.csv", "opening", opening_csv), ("invoice.txt", "invoice", invoice_txt)],
        catalog, "2026-11-01", "2026-11-10", True,
    )
    assert report["status"] == "reconciled" and not report["review"]
    balances = {row["sku"]: row["balance"] for row in report["stock"]}
    assert balances == {"BISC-TIN": 2, "GHEE-JAR": 10, "OIL-POUCH": 30, "PASTE-TUBE": 6, "SHAMP-SAC": 50}


def test_cover_check_excludes_conflicting_duplicate_invoice_unit_costs(tmp_path):
    vault = Vault(tmp_path / "conflict-cost.sqlite3")
    catalog = "sku,name,base_unit,aliases\nTEA-250,Cardamom Tea 250 g,pack,Tea 250\n"
    shop = vault.create_shop("Conflict Cost Shop", catalog, sum_insured=25000)
    opening_csv = (
        "document_id,issuer,date,item,quantity,unit\n"
        "OPEN-1,Conflict Cost Shop,2026-11-01,Cardamom Tea 250 g,100,packs\n"
    ).encode("utf-8")
    inv_a = (
        "document_id,issuer,date,item,quantity,unit,units_per_pack,unit_cost\n"
        "INV-DUP-1,Shree Distributors,2026-11-05,Cardamom Tea 250 g,5,cartons,12,120\n"
    ).encode("utf-8")
    inv_b = (
        "document_id,issuer,date,item,quantity,unit,units_per_pack,unit_cost\n"
        "INV-DUP-1,Shree Distributors,2026-11-05,Cardamom Tea 250 g,5,cartons,12,950\n"
    ).encode("utf-8")
    vault.add_document(shop["id"], "opening.csv", "opening", opening_csv, "2026-11-01")
    vault.add_document(shop["id"], "inv-original.csv", "invoice", inv_a, "2026-11-05")
    vault.add_document(shop["id"], "inv-revised.csv", "invoice", inv_b, "2026-11-05")

    pos = vault.shop_position(shop["id"], "2026-11-10")
    assert any(item["code"] == "duplicate_conflict" for item in pos["checklist"])

    # Neither conflicting copy may leak a unit_cost into Cover Check valuation
    cc = vault.cover_check(shop["id"], "2026-11-10")
    assert cc["adequacy"] == "unknown"
    assert cc["stock_value"] is None
    assert cc["unvalued_skus"] == ["TEA-250"]
    assert cc["items"][0]["cost_per_unit"] is None and cc["items"][0]["cost_source"] is None
