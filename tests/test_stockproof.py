import base64
import io
import json
from http.server import ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from PIL import Image

from stockproof.__main__ import FIXTURES, SAMPLES, Handler, decode_request
from stockproof.catalog import ItemMatcher, load_catalog
from stockproof.documents import DocumentError, SourceLine, parse_document
from stockproof.reconcile import reconcile


CATALOG = (FIXTURES / "catalog.csv").read_text(encoding="utf-8")
START = "2026-11-01"
END = "2026-11-16"
HEADER = "document_id,issuer,date,item,quantity,unit,sku,units_per_pack,movement\n"


def sample_uploads():
    return [(name, kind, (FIXTURES / name).read_bytes()) for name, (kind, _) in SAMPLES.items()]


def stock(files, complete=True, decisions=None):
    return reconcile(files, CATALOG, START, END, complete, decisions)


def csv_file(kind, doc_id, *, qty="2", unit="pack", factor="", movement="", item="Cardamom Tea 250g", day=END):
    row = f'{doc_id},Issuer,{day},{item},"{qty}",{unit},,{factor},{movement}\n'
    return f"{doc_id}.csv", kind, (HEADER + row).encode()


def get_sku(result, sku="TEA-250"):
    return next(entry for entry in result["stock"] if entry["sku"] == sku)


def payload(files=None):
    return {"start": START, "end": END, "coverage_attested": True, "catalog": CATALOG,
            "files": [{"name": name, "kind": kind, "content": base64.b64encode(data).decode()}
                      for name, kind, data in (sample_uploads() if files is None else files)]}


@pytest.fixture(scope="module")
def sample():
    return stock(sample_uploads())


def test_mixed_file_sample_and_trace(sample):
    tea = get_sku(sample)
    assert (tea["opening"], tea["purchases"], tea["sales"], tea["returns"], tea["balance"]) == (0, 120, 36, 24, 60)
    assert sum(row["contribution"] for row in tea["evidence"]) == tea["balance"]
    assert {entry["source"]["method"] for entry in tea["evidence"]} == {"CSV", "PDF text", "OCR"}
    photo = next(entry for entry in tea["evidence"] if entry["kind"] == "return")
    assert photo["source"]["document_id"] == "RET-982"
    bounds = photo["source"]["bounds"]
    img_size = photo["source"]["image_size"]
    assert bounds and img_size and len(photo["source"]["document_hash"]) == 64
    assert 0 <= bounds[0] < bounds[2] <= img_size[0] and 0 <= bounds[1] < bounds[3] <= img_size[1]
    assert all(line["source"]["page"] and line["source"]["line"] and line["source"]["text"] for line in tea["evidence"])
    assert any(row["match"] == "AI catalog match" for row in tea["evidence"])
    assert sample["excluded"][0]["date"] == "2026-11-17"
    assert sample["status"] == "provisional"


def test_manual_match_is_replayable_and_keeps_reason(sample):
    issue = sample["review"][0]
    assert issue["item"] == "JH-BDL"
    decisions = {issue["id"]: {"sku": "BROOM-01", "note": "Shop shorthand checked against the shelf label."}}
    checked = stock(sample_uploads(), decisions=decisions)
    assert checked == stock(sample_uploads(), decisions=decisions)
    broom = get_sku(checked, "BROOM-01")
    assert (broom["balance"], checked["status"], checked["review"]) == (6, "reconciled", [])
    assert broom["evidence"][-1]["review_note"] == decisions[issue["id"]]["note"]


def test_review_can_replace_and_restore_ai_match():
    files = [csv_file("invoice", "model-match", item="Cardamom Tee 250g", qty="3")]
    initial = stock(files)
    row = get_sku(initial)["evidence"][0]
    assert row["ai_suggestion"]["sku"] == "TEA-250"

    alternate = {row["id"]: {"sku": "SOAP-100", "note": "  Confirmed against the supplier label.  "}}
    amended = stock(files, decisions=alternate)
    replaced = get_sku(amended, "SOAP-100")["evidence"][0]
    assert replaced["source"] == row["source"] and replaced["contribution"] == 3
    assert replaced["ai_suggestion"] == row["ai_suggestion"]
    assert replaced["review_note"] == "Confirmed against the supplier label."
    assert stock(files) == initial


def test_review_cannot_override_explicit_or_exact_match():
    file = csv_file("invoice", "exact")
    row = get_sku(stock([file]))["evidence"][0]
    with pytest.raises(DocumentError, match="no longer applies"):
        stock([file], decisions={row["id"]: {"sku": "SOAP-100", "note": "Attempted replacement."}})


def test_bad_reviewed_unit_is_held_with_decision_metadata():
    file = csv_file("invoice", "model-match", item="Cardamom Tee 250g")
    row = get_sku(stock([file]))["evidence"][0]
    final = stock([file], decisions={row["id"]: {"sku": "BROOM-01", "note": "A candidate was selected."}})
    problem = next(issue for issue in final["review"] if issue.get("id") == row["id"])
    assert "unit does not match" in problem["reason"]
    assert problem["review_note"] == "A candidate was selected."
    assert final["counted_rows"] == 0


def test_stale_manual_match_rejected():
    with pytest.raises(DocumentError, match="no longer applies"):
        stock([csv_file("invoice", "A")], decisions={"stale": {"sku": "TEA-250", "note": "Checked note"}})


def test_scan_pdf_uses_ocr():
    buffer = io.BytesIO()
    with Image.open(FIXTURES / "supplier-return.png") as original:
        original.save(buffer, format="PDF")
    doc = parse_document("scan.pdf", "return", buffer.getvalue())
    assert (doc.reference, doc.rows[0].quantity, doc.rows[0].factor) == ("RET-982", "2", "12")
    assert doc.rows[0].source.method == "OCR"


def test_low_ocr_confidence_is_held(monkeypatch):
    texts = ["Purchase Invoice", "Document ID: 123", "Issuer: Test", f"Date: {END}",
             "Product Qty Unit", "Cardamom Tea 250g | 80 | packs"]
    monkeypatch.setattr("stockproof.documents.text_lines", lambda *_: [
        SourceLine(1, idx, line, "OCR", 0.40 if idx == 6 else 0.99) for idx, line in enumerate(texts, 1)])
    result = stock([("test.png", "invoice", b"synthetic")])
    assert result["counted_rows"] == 0
    assert "Low OCR confidence" in result["review"][0]["reason"]


def test_ocr_retries_with_smaller_input(monkeypatch):
    from stockproof.documents import image_lines

    widths = []

    def constrained_ocr(pixels):
        widths.append(pixels.shape[1])
        if len(widths) == 1:
            raise MemoryError
        return SimpleNamespace(txts=None, boxes=None, scores=None)

    monkeypatch.setattr("stockproof.documents.ocr_engine", lambda: constrained_ocr)
    with Image.new("RGB", (1200, 400)) as image:
        assert image_lines(image, 1) == []
    # First pass fails and retries at 900 px; the enhanced agreement pass reuses the smaller size
    assert widths == [1200, 900, 900]


def test_persistent_ocr_error_holds_the_document(monkeypatch):
    def no_memory(_):
        raise MemoryError

    monkeypatch.setattr("stockproof.documents.ocr_engine", lambda: no_memory)
    slip = (FIXTURES / "supplier-return.png").read_bytes()
    result = stock([csv_file("invoice", "I-01"), ("supplier-return.png", "return", slip)])
    assert get_sku(result)["purchases"] == 2
    assert result["documents"][1]["status"] == "held"
    assert any("OCR could not read" in issue["reason"] for issue in result["review"])


def test_no_factor_or_opening_is_invented():
    result = stock([csv_file("invoice", "valid"), csv_file("return", "no-factor", unit="cartons", movement="supplier_return")])
    tea = get_sku(result)
    assert (tea["opening"], tea["returns"], tea["net"], tea["balance"]) == (None, 0, 2, None)
    assert any("own units-per-pack" in problem["reason"] for problem in result["review"])


@pytest.mark.parametrize("value", ["-2", "1.5", "1e4", "1,234,56", "0"])
def test_reject_unsupported_movement_quantities(value):
    result = stock([csv_file("sale", "bad", qty=value)])
    assert result["counted_rows"] == 0
    assert result["status"] == "provisional"


def test_credit_note_without_physical_movement_stays_held():
    result = stock([csv_file("return", "credit", qty="2")])
    assert result["counted_rows"] == 0
    assert "physical return" in result["review"][0]["reason"]


def test_byte_deduplication_and_conflicting_document_identity():
    first = csv_file("invoice", "ref1")
    duplicate = ("renamed.csv", first[1], first[2])
    assert get_sku(stock([first, duplicate]))["purchases"] == 2
    assert stock([first, csv_file("invoice", "ref1", qty="3")])["counted_rows"] == 0
    assert all(doc["status"] == "held" for doc in stock([first, ("changed.csv", "sale", first[2])])["documents"])


def test_cutoff_and_coverage_attestation():
    files = [csv_file("opening", "start", qty="5", day=START), csv_file("sale", "later", day="2026-11-17")]
    result = stock(files)
    assert get_sku(result)["balance"] == 5 and result["status"] == "reconciled"
    assert len(result["excluded"]) == 1
    assert stock(files, complete=False)["status"] == "provisional"


def test_conflicting_opening_counts_and_negative_stock():
    files = [csv_file("opening", "start", qty="1", day=START), csv_file("sale", "later", qty="2")]
    assert get_sku(stock(files))["balance"] == -1
    assert stock(files)["status"] == "provisional"
    files.append(csv_file("opening", "duplicate", qty="9", day=START))
    final = stock(files)
    assert get_sku(final)["balance"] is None
    assert final["counted_rows"] == 1


def test_size_guard_for_catalog_matches():
    matcher = ItemMatcher(load_catalog(CATALOG))
    assert matcher.resolve("Cardamom Tee 250g", "")[0] == "TEA-250"
    assert matcher.resolve("Cardamom Tee 500g", "")[0] is None


def test_txt_document_and_type_conflict():
    text = f"Purchase Invoice\nDoc ID: P-01\nIssuer: ABC\nDate: {END}\nProduct | Qty | Unit\nCardamom Tea 250g | 3 | pack\n"
    assert parse_document("paper.txt", "invoice", text.encode()).rows[0].quantity == "3"
    with pytest.raises(DocumentError, match="conflicts"):
        parse_document("paper.txt", "sale", text.encode())


def test_invalid_api_request_has_named_error():
    request = payload([csv_file("invoice", "ref1")])
    request["files"][0]["content"] = "not base64!"
    with pytest.raises(DocumentError, match="decode"):
        decode_request(request)


def test_http_reconciliation_and_origin_gate():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            root = f"http://127.0.0.1:{server.server_port}"
            request = Request(root + "/api/reconcile", data=json.dumps(payload()).encode(),
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=20) as response:
                actual = json.load(response)
            assert get_sku(actual)["balance"] == 60 and actual["status"] == "provisional"
            request.add_header("Origin", "https://another.example")
            with pytest.raises(HTTPError) as error:
                urlopen(request, timeout=5)
            assert error.value.code == 403
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_readiness_checklist_summarizes_blockers_and_ready_state(sample):
    # Initial sample has 1 unmatched shorthand (JH-BDL)
    codes = [item["code"] for item in sample["checklist"]]
    assert codes == ["unmatched_sku"]
    assert "JH-BDL" in sample["checklist"][0]["detail"]

    # After resolving JH-BDL, checklist flips to ready
    issue = sample["review"][0]
    reconciled = stock(sample_uploads(), decisions={issue["id"]: {"sku": "BROOM-01", "note": "Shelf label checked."}})
    assert [item["code"] for item in reconciled["checklist"]] == ["ready"]
    assert reconciled["checklist"][0]["severity"] == "ready"

    # Missing opening + missing pack factor + unconfirmed coverage -> all three blockers surfaced
    incomplete = stock(
        [csv_file("invoice", "INV-1", qty="2", unit="packs"), csv_file("invoice", "INV-2", qty="1", unit="cartons", factor="")],
        complete=False,
    )
    incomplete_codes = {item["code"] for item in incomplete["checklist"]}
    assert {"missing_opening", "missing_pack_factor", "coverage_unconfirmed"} <= incomplete_codes

    # Duplicate conflicting identity surfaces duplicate_conflict
    conflict = stock([csv_file("invoice", "DUP-1", qty="2"), csv_file("invoice", "DUP-1", qty="5")])
    assert any(item["code"] == "duplicate_conflict" for item in conflict["checklist"])


def test_salvage_and_damage_split_validation_sealing_and_redaction(tmp_path):
    from stockproof.store import Vault, format_stock_schedule_csv, redact_export

    uploads = [
        csv_file("opening", "OPEN-1", qty="20", unit="packs", day=START),
        csv_file("invoice", "INV-1", qty="10", unit="packs", day="2026-11-05"),
    ]
    # Valid split adds up to supported balance 30
    split = {"TEA-250": {"damaged": 18, "salvageable": 7, "undamaged": 5, "note": "Lower shelf flood contact 9876543210"}}
    report = reconcile(uploads, CATALOG, START, END, True, {}, split)
    tea = get_sku(report, "TEA-250")
    assert tea["balance"] == 30 and tea["salvage"] == split["TEA-250"]
    assert report["salvage_summary"] == {
        "recorded_skus": 1, "total_skus": 1, "damaged_units": 18, "salvageable_units": 7, "undamaged_units": 5,
    }

    # Inconsistent sum, boolean, negative, unknown SKU, bidi control char, and missing opening are all rejected
    for bad_salvage in (
        {"TEA-250": {"damaged": 10, "salvageable": 10, "undamaged": 5}},
        {"TEA-250": {"damaged": True, "salvageable": 0, "undamaged": 29}},
        {"TEA-250": {"damaged": -1, "salvageable": 1, "undamaged": 30}},
        {"NO-SUCH": {"damaged": 1, "salvageable": 0, "undamaged": 0}},
        {"TEA-250": {"damaged": 10, "salvageable": 10, "undamaged": 10, "note": "bad\u202enote"}},
    ):
        with pytest.raises(DocumentError):
            reconcile(uploads, CATALOG, START, END, True, {}, bad_salvage)

    # Cannot record salvage when opening count is missing (balance is None)
    with pytest.raises(DocumentError, match="supported non-negative closing balance"):
        reconcile([csv_file("invoice", "INV-1", qty="10", unit="packs")], CATALOG, START, END, True, {},
                  {"TEA-250": {"damaged": 5, "salvageable": 0, "undamaged": 5}})

    # Vault sealing, version diff, ZIP bundle round-trip, CSV export and PII redaction all preserve/mask salvage
    vault = Vault(tmp_path / "salvage.sqlite3")
    base_args = {"start": START, "end": END, "catalog": CATALOG, "coverage_attested": True, "overrides": {}, "salvage": {}}
    v1_report = reconcile(uploads, CATALOG, START, END, True, {}, {})
    v1, _ = vault.save("Salvage Case", uploads, base_args, v1_report)
    v2, _ = vault.save("Salvage Case", uploads, {**base_args, "salvage": split}, report, v1["seal"]["case_id"])
    diff = vault.diff_versions(v1["seal"]["case_id"], 1, 2)
    assert "TEA-250" in diff["salvage"]["added"]
    _, zip_bytes = vault.export_case_bundle(v1["seal"]["case_id"], 2)
    unpacked = vault.unpack_bundle(zip_bytes)
    assert unpacked["salvage"] == split
    csv_out = format_stock_schedule_csv(v2, "Salvage Case", v2["seal"])
    assert "damaged,salvageable,undamaged" in csv_out and ",18,7,5" in csv_out
    masked = redact_export(v2)
    assert "9876543210" not in json.dumps(masked) and "[REDACTED-PHONE]" in masked["stock"][0]["salvage"]["note"]
