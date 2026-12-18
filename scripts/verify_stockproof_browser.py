"""Exercise the real StockProof browser flow and optionally render submission assets."""

import argparse
import json
import subprocess
import sys
import zipfile
from contextlib import contextmanager
from pathlib import Path
from time import monotonic

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".runtime" / "stockproof"
OUTPUT = ROOT / "output"
FIXTURES = ROOT / "stockproof" / "fixtures"
REVIEW_NOTE = "Checked the shop shorthand against the shelf label."


@contextmanager
def serve():
    database = RUNTIME / "verify-vault.sqlite3"
    database.unlink(missing_ok=True)
    process = subprocess.Popen([sys.executable, "-u", "-m", "stockproof", "--port", "0", "--database", str(database)],
                               cwd=ROOT, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        line = process.stdout.readline().strip()
        if not line.startswith("StockProof is running at http://127.0.0.1:"):
            raise RuntimeError(f"Server startup failed: {line}")
        yield line.split()[-1]
    finally:
        process.terminate()
        process.wait(timeout=10)
        process.stdout.close()


def verify_initial(page, url):
    page.goto(url, wait_until="domcontentloaded")
    expect(page.get_by_role("button", name="Cardamom Tea 250 g")).to_be_visible(timeout=30_000)
    expect(page.locator(".equation")).to_contain_text("0 + 120 - 36 - 24 = 60")
    expect(page.get_by_text("Provisional", exact=True)).to_be_visible()


def pick_review(page):
    page.get_by_role("button", name="Needs review (1)").click()
    confirm_sample_broom(page)


def confirm_sample_broom(page):
    expect(page.get_by_role("heading", name="JH-BDL")).to_be_visible()
    review = page.get_by_role("region", name="Reconciliation", exact=True)
    review.get_by_label("Reviewed product").select_option("BROOM-01")
    review.get_by_label("Review reason").fill(REVIEW_NOTE)
    review.get_by_role("button", name="Confirm match").click()
    expect(page.get_by_role("button", name="Needs review (0)")).to_be_visible(timeout=30_000)
    expect(page.get_by_text("Reconciled", exact=True)).to_be_visible()


def verify_desktop(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    verify_initial(page, url)
    expect(page.locator("#readiness-checklist")).to_contain_text("Resolve 1 unmatched item")
    expect(page.locator("#readiness-checklist")).to_contain_text("JH-BDL")
    page.screenshot(path=RUNTIME / "desktop.png", full_page=True)
    page.locator("summary", has_text="Purchase invoice / VG-2048").click()
    expect(page.get_by_text("AI catalog match", exact=False)).to_be_visible()
    purchase = page.locator("details", has_text="Purchase invoice / VG-2048")
    purchase.get_by_role("button", name="Review AI match").click()
    purchase.get_by_label("Review reason").fill("The marked case confirms the 250 g tea.")
    purchase.get_by_role("button", name="Apply review").click()
    expect(page.get_by_text("Match reviewed.", exact=False)).to_be_visible(timeout=20_000)
    purchase.locator("summary").click()
    expect(purchase.get_by_text("Original AI suggestion: TEA-250", exact=False)).to_be_visible()
    purchase.get_by_role("button", name="Undo review").click()
    expect(page.get_by_text("Review undone.", exact=False)).to_be_visible(timeout=20_000)
    expect(page.locator(".equation")).to_contain_text("= 60")

    page.locator("summary", has_text="Supplier return / RET-982").click()
    expect(page.get_by_text("OCR score", exact=False)).to_be_visible()
    page.locator("details", has_text="Supplier return / RET-982").get_by_role("button", name="Inspect source").click()
    dialog = page.get_by_role("dialog", name="Original source")
    expect(dialog.get_by_role("img")).to_be_visible()
    assert dialog.get_by_role("img").evaluate("image => image.decode().then(() => image.naturalWidth > 0)")
    expect(dialog.locator(".ocr-highlight-box")).to_be_visible()
    expect(dialog.locator(".reader-trace")).to_have_text("Reader trace: RapidOCR two passes agree")
    expect(dialog.get_by_text("Highlighted OCR region:", exact=False)).to_be_visible()
    expect(dialog.get_by_text("RET-982", exact=False)).to_be_visible()
    with page.expect_download() as original_event:
        dialog.get_by_role("button", name="Download original").click()
    assert original_event.value.path().read_bytes() == (FIXTURES / "supplier-return.png").read_bytes()
    page.screenshot(path=RUNTIME / "source-dialog.png")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    page.get_by_role("button", name="Outside period (1)").click()
    expect(page.get_by_text("2026-11-17. Movement is outside", exact=False)).to_be_visible()
    pick_review(page)
    expect(page.locator("#readiness-checklist")).to_contain_text("Ready for sealing and surveyor review")
    page.get_by_role("button", name="Stock balances").click()
    page.get_by_role("button", name="Small Coconut Broom").click()
    expect(page.locator(".equation")).to_contain_text("8 + 0 - 2 - 0 = 6")
    page.locator("summary", has_text="Sales record / POS-NOV").click()
    expect(page.get_by_text(REVIEW_NOTE, exact=False)).to_be_visible()

    # Record a salvage and damage split on TEA-250 (35 + 15 + 10 = 60 packs)
    page.get_by_role("button", name="Cardamom Tea 250 g").click()
    salv = page.locator("#salvage-split")
    salv.locator("summary").click()
    salv.get_by_label("Damaged", exact=True).fill("35")
    salv.get_by_label("Salvageable", exact=True).fill("15")
    salv.get_by_label("Undamaged", exact=True).fill("10")
    salv.get_by_label("Condition note (optional)").fill("Water-damaged lower shelf cartons")
    salv.get_by_role("button", name="Apply split").click()
    expect(page.locator("#salvage-split")).to_contain_text("Damaged 35 / Salvageable 15 / Undamaged 10", timeout=15_000)

    with page.expect_download() as event:
        page.get_by_role("button", name="Export evidence").click()
    export = json.loads(event.value.path().read_bytes())
    assert export["status"] == "reconciled" and export["review"] == []
    assert export["salvage_summary"]["damaged_units"] == 35 and export["salvage_summary"]["salvageable_units"] == 15
    assert sum(len(row["evidence"]) for row in export["stock"]) == export["counted_rows"] == 10
    (RUNTIME / "verified-export.json").write_text(json.dumps(export, indent=2), encoding="utf-8")

    with page.expect_download() as csv_event:
        page.get_by_role("button", name="Export CSV").click()
    csv_text = csv_event.value.path().read_text(encoding="utf-8")
    assert "sku,product,base_unit,opening,purchased,sold,returned,supported_balance" in csv_text
    assert "TEA-250,Cardamom Tea 250 g,pack,0,120,36,24,60,60,5,35,15,10" in csv_text

    with page.expect_download() as lines_csv_event:
        page.get_by_role("button", name="Evidence lines CSV").click()
    lines_csv = lines_csv_event.value.path().read_text(encoding="utf-8")
    assert "signed_contribution,match_method,review_note,document_id" in lines_csv
    assert "VG-2048" in lines_csv and "RET-982" in lines_csv and ",-24," in lines_csv

    with page.expect_download() as packet_event:
        page.get_by_role("button", name="Print-ready packet").click()
    packet = RUNTIME / "verified-packet.html"
    packet_event.value.save_as(packet)
    print_page = browser.new_page(viewport={"width": 1080, "height": 900})
    print_page.goto(packet.as_uri())
    expect(print_page.get_by_role("heading", name="Stock evidence packet")).to_be_visible()
    expect(print_page.get_by_role("heading", name="Salvage and damage schedule (quantities only)")).to_be_visible()
    expect(print_page.get_by_text("Water-damaged lower shelf cartons", exact=True)).to_be_visible()
    expect(print_page.get_by_text("0 + 120 - 36 - 24 = 60", exact=True)).to_be_visible()
    expect(print_page.get_by_text(REVIEW_NOTE, exact=False)).to_be_visible()
    expect(print_page.get_by_text(export["documents"][0]["hash"], exact=True)).to_be_visible()
    expect(print_page.get_by_role("heading", name="Outside period (1)")).to_be_visible()
    expect(print_page.get_by_role("heading", name="Surveyor readiness checklist")).to_be_visible()
    assert print_page.locator("script, iframe, img").count() == 0
    assert "&lt;script&gt;readable text&lt;/script&gt;" in page.evaluate("""() => {
      const report = structuredClone(state.report);
      report.stock[0].evidence[0].source.text = '<script>readable text</script>';
      return printablePacket(report, 'Test');
    }""")
    print_page.screenshot(path=RUNTIME / "packet-preview.png")
    packet_pdf = RUNTIME / "packet-print-check.pdf"
    print_page.pdf(path=packet_pdf, prefer_css_page_size=True, print_background=True)
    printed = "\n".join(p.extract_text() for p in PdfReader(packet_pdf).pages)
    assert "Stock evidence packet" in printed and "Source register" in printed
    print_page.close()

    page.locator("#coverage").uncheck()
    expect(page.get_by_role("button", name="Export evidence")).to_be_disabled()
    expect(page.get_by_role("button", name="Print-ready packet")).to_be_disabled()
    page.get_by_role("button", name="New case").click()
    expect(page.get_by_text("Add source documents or load the sample case.")).to_be_visible()
    page.get_by_label("Add documents").set_input_files([str(FIXTURES / name) for name in (
        "opening-count.csv", "supplier-invoice.pdf", "sales-register.csv", "supplier-return.png")])
    expect(page.get_by_text("4 files", exact=True)).to_be_visible()
    expect(page.locator("#files")).to_contain_text("Type detected from content:")
    expect(page.locator("#files")).to_contain_text("(date 2026-11-03)")
    expect(page.locator("#start")).to_have_value("2026-11-01")
    expect(page.locator("#end")).to_have_value("2026-11-17")
    page.locator("details.catalog summary").click()
    with page.expect_download() as cat_dl:
        page.get_by_role("button", name="Download catalog CSV").click()
    assert "TEA-250,Cardamom Tea 250 g,pack," in cat_dl.value.path().read_text(encoding="utf-8")
    page.locator("#import-catalog-file").set_input_files(str(FIXTURES / "catalog.csv"))
    expect(page.get_by_text("Loaded product catalog from catalog.csv.")).to_be_visible()
    page.locator("#start").fill("2026-11-01")
    page.locator("#end").fill("2026-11-16")
    page.locator("#coverage").check()
    page.locator("#gstr2b-panel summary").click()
    page.locator("#gstr2b-file").set_input_files(str(FIXTURES / "gstr2b-sample.csv"))
    expect(page.locator("#gstr2b-status")).to_contain_text("Attached: gstr2b-sample.csv")
    page.get_by_role("button", name="Reconcile stock").click()
    expect(page.get_by_role("button", name="Cardamom Tea 250 g")).to_be_visible(timeout=15_000)
    expect(page.locator("#gstr2b-coverage")).to_contain_text("1 matched / 1 not uploaded / 0 not in GSTR-2B")
    expect(page.locator("#gstr2b-coverage")).to_contain_text("KD-9012")
    expect(page.locator("#readiness-checklist")).to_contain_text("GSTR-2B invoice(s) not uploaded")
    page.get_by_role("button", name="Cardamom Tea 250 g").click()
    expect(page.locator(".equation")).to_contain_text("= 60")
    assert not errors, errors
    page.close()


def verify_vault(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    verify_initial(page, url)
    expect(page.get_by_text("0 cases", exact=True)).to_be_visible()
    pick_review(page)
    save = page.get_by_role("button", name="Save sealed version")
    save.click()
    expect(page.get_by_text("Version 1 sealed and saved.")).to_be_visible(timeout=20_000)
    expect(page.locator("#vault-health")).to_contain_text("Vault intact")
    expect(page.locator("#seal-line")).to_contain_text("Version 1 sealed")
    expect(page.get_by_text("1 case", exact=True)).to_be_visible()
    save.click()
    expect(page.get_by_text("No changes since version 1.", exact=False)).to_be_visible(timeout=20_000)

    with page.expect_download() as event:
        page.get_by_role("button", name="Export evidence").click()
    sealed = RUNTIME / "sealed-export.json"
    event.value.save_as(sealed)
    export = json.loads(sealed.read_bytes())
    assert export["seal"]["version"] == 1 and len(export["seal"]["seal"]) == 64
    assert [file["name"] for file in export["seal"]["inputs"]["files"]][0] == "opening-count.csv"
    page.get_by_label("Check an exported evidence file").set_input_files(str(sealed))
    expect(page.locator("#verify-result")).to_contain_text("matches a sealed version in this vault")
    export["stock"][0]["balance"] += 100
    tampered = RUNTIME / "tampered-export.json"
    tampered.write_text(json.dumps(export), encoding="utf-8")
    page.get_by_label("Check an exported evidence file").set_input_files(str(tampered))
    expect(page.locator("#verify-result")).to_contain_text("changed after it was sealed")
    page.get_by_label("Check an exported evidence file").set_input_files(str(FIXTURES / "catalog.csv"))
    expect(page.locator("#verify-result")).to_contain_text("not a StockProof JSON export")

    page.locator("#coverage").uncheck()
    expect(save).to_be_disabled()
    expect(page.locator("#seal-line")).to_be_hidden()
    page.get_by_role("button", name="Reconcile stock").click()
    expect(page.get_by_text("Provisional", exact=True)).to_be_visible(timeout=20_000)
    save.click()
    expect(page.get_by_text("Version 2 sealed and saved.")).to_be_visible(timeout=20_000)

    page.reload(wait_until="domcontentloaded")
    verify_initial(page, url)
    case_search = page.get_by_label("Filter saved cases")
    case_search.fill("no-match-xyz")
    expect(page.get_by_text("No saved cases match that filter.", exact=True)).to_be_visible()
    case_search.fill("flood")
    expect(page.get_by_role("button", name="Open Synthetic shop flood example")).to_be_visible()
    case_search.fill("")
    page.get_by_role("button", name="Open Synthetic shop flood example").click()
    expect(page.get_by_text("Opened version 2 of this case.")).to_be_visible(timeout=20_000)
    expect(page.locator("#seal-line")).to_contain_text("Version 2 sealed")
    expect(page.locator("#coverage")).not_to_be_checked()
    expect(page.get_by_role("button", name="Needs review (0)")).to_be_visible()
    history = page.get_by_role("table", name="Version history")
    expect(history.locator("tbody tr")).to_have_count(2)
    with page.expect_download() as v1_dl:
        history.get_by_role("button", name="Download version 1 JSON").click()
    v1_export = json.loads(v1_dl.value.path().read_bytes())
    assert v1_export["seal"]["version"] == 1
    with page.expect_download() as bundle_dl:
        history.get_by_role("link", name="Download version 1 bundle").click()
    bundle_zip = RUNTIME / "verified-v1-bundle.zip"
    bundle_dl.value.save_as(bundle_zip)
    with zipfile.ZipFile(bundle_zip, "r") as zf:
        assert {"evidence.json", "stock-schedule.csv", "SHA256SUMS.txt"} <= set(zf.namelist())
        assert zf.read("originals/supplier-return.png") == (FIXTURES / "supplier-return.png").read_bytes()
    page.get_by_label("Check an exported evidence file").set_input_files(str(bundle_zip))
    expect(page.locator("#verify-result")).to_contain_text("4 original(s) checked")
    page.get_by_role("button", name="Compare v1 to v2").click()
    expect(page.locator("#version-diff")).to_contain_text("Status: reconciled -> provisional")
    audit_box = page.locator("#case-audit-trail")
    expect(audit_box).to_contain_text("Audit trail (3 hash-chained entries)")
    audit_box.locator("summary").click()
    expect(audit_box.get_by_role("table", name="Case audit trail")).to_contain_text("version_sealed")
    with page.expect_download() as audit_dl:
        audit_box.get_by_role("button", name="Download audit JSON").click()
    audit_json = json.loads(audit_dl.value.path().read_bytes())
    assert len(audit_json["audit"]) == 3 and audit_json["audit"][0]["action"] == "case_created"
    page.get_by_role("button", name="Cardamom Tea 250 g").click()
    expect(page.locator(".equation")).to_contain_text("0 + 120 - 36 - 24 = 60")
    page.locator("summary", has_text="Supplier return / RET-982").click()
    page.locator("details", has_text="Supplier return / RET-982").get_by_role("button", name="Inspect source").click()
    dialog = page.get_by_role("dialog", name="Original source")
    with page.expect_download() as original_event:
        dialog.get_by_role("button", name="Download original").click()
    assert original_event.value.path().read_bytes() == (FIXTURES / "supplier-return.png").read_bytes()
    page.keyboard.press("Escape")
    with page.expect_download() as packet_event:
        page.get_by_role("button", name="Print-ready packet").click()
    assert "Sealed version 2 /" in packet_event.value.path().read_text(encoding="utf-8")
    page.locator("#vault").screenshot(path=RUNTIME / "vault.png")

    with page.expect_download() as backup_dl:
        page.get_by_role("link", name="Backup vault (.sqlite3)").click()
    backup_path = RUNTIME / "verified-vault-backup.sqlite3"
    backup_dl.value.save_as(backup_path)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from stockproof.store import Vault
    backup_check = Vault(backup_path).integrity_check()
    assert backup_check["ok"] is True and backup_check["cases"] == 1 and backup_check["versions_checked"] == 2

    page.get_by_role("button", name="Delete Synthetic shop flood example").click()
    expect(page.get_by_text("0 cases", exact=True)).to_be_visible(timeout=10_000)
    expect(page.locator("#seal-line")).to_be_hidden()
    page.get_by_label("Check an exported evidence file").set_input_files(str(sealed))
    expect(page.locator("#verify-result")).to_contain_text("this vault has no record of it")

    # Cross-device recovery: verify & re-import the v1 ZIP bundle after deletion from this vault
    page.get_by_label("Check an exported evidence file").set_input_files(str(bundle_zip))
    expect(page.locator("#verify-result")).to_contain_text("this vault has no record of it")
    expect(page.locator("#verify-result")).to_contain_text("4 original(s) checked")
    import_btn = page.get_by_role("button", name="Open verified bundle in workspace")
    expect(import_btn).to_be_visible()
    import_btn.click()
    expect(page.get_by_text("Imported bundle", exact=False)).to_be_visible(timeout=20_000)
    expect(page.get_by_text("not registered in this vault", exact=False)).to_be_visible()
    expect(page.locator("#report").get_by_text("Reconciled", exact=True)).to_be_visible()
    page.get_by_role("button", name="Cardamom Tea 250 g").click()
    expect(page.locator(".equation")).to_contain_text("0 + 120 - 36 - 24 = 60")
    assert not errors, errors
    page.close()


def launch_browser(playwright):
    try:
        return playwright.chromium.launch()
    except Exception:
        return playwright.chromium.launch(channel="chrome")


def verify_ledger(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    verify_initial(page, url)

    dash = page.locator("#dashboard")
    dash.get_by_role("button", name="Load demo shop").click()
    expect(dash.get_by_text("Demo shop loaded", exact=False)).to_be_visible(timeout=20_000)
    expect(dash.get_by_text("Verma General Store", exact=True).first).to_be_visible()
    expect(dash.get_by_text("invoice-week3.csv", exact=True)).to_be_visible()

    dash.get_by_role("button", name="View position").click()
    expect(dash.get_by_text("Stock position as of 2026-11-22", exact=True)).to_be_visible(timeout=15_000)
    expect(dash.locator("#d-pos-checklist")).to_contain_text("Surveyor readiness checklist")
    expect(dash.locator("tr", has_text="TEA-250")).to_contain_text("232")
    dash.get_by_role("button", name="Inspect ledger evidence for TEA-250").click()
    expect(dash.locator("#d-pos-evidence")).to_contain_text("Ledger evidence: Cardamom Tea 250 g (TEA-250)")
    expect(dash.locator("#d-pos-evidence")).to_contain_text("= 232 pack")
    with page.expect_download() as pos_csv_dl:
        dash.get_by_role("button", name="Export position CSV").click()
    pos_csv = pos_csv_dl.value.path().read_text(encoding="utf-8")
    assert "TEA-250,Cardamom Tea 250 g,pack," in pos_csv and ",232," in pos_csv

    dash.get_by_role("button", name="Cover check").click()
    expect(dash.get_by_text("Cover check as of 2026-11-22", exact=True)).to_be_visible(timeout=15_000)
    expect(dash.get_by_text("42,880", exact=False)).to_be_visible()
    expect(dash.get_by_text("Partial valuation", exact=True)).to_be_visible()
    expect(dash.get_by_text("INV-W3", exact=False).first).to_be_visible()
    expect(dash.get_by_text("not insurance advice", exact=False)).to_be_visible()

    # Update sum insured to trigger underinsured signal and test remembered alias
    dash.get_by_role("button", name="Verma General Store").click()
    dash.get_by_label("Sum insured (INR)").fill("35000")
    dash.get_by_role("button", name="Save policy").click()
    expect(dash.get_by_text("Policy details updated.", exact=True)).to_be_visible(timeout=10_000)

    dash.get_by_label("Shorthand name").fill("JH-BDL")
    dash.get_by_label("Catalog SKU").select_option("BROOM-01")
    dash.get_by_label("Reason").fill("Shelf shorthand checked.")
    dash.get_by_role("button", name="Remember alias").click()
    expect(dash.get_by_text('Remembered "JH-BDL" as BROOM-01', exact=False)).to_be_visible(timeout=10_000)
    dash.get_by_role("button", name="Remove alias JH-BDL").click()
    expect(dash.get_by_text('Removed remembered alias "JH-BDL".', exact=True)).to_be_visible(timeout=10_000)

    # Edit shop catalog to add a new SKU without recreating the shop
    cat_box = dash.locator("#d-shop-catalog")
    cat_box.locator("summary").click()
    existing_cat = cat_box.get_by_label("Shop catalog CSV").input_value()
    cat_box.get_by_label("Shop catalog CSV").fill(existing_cat.strip() + "\nSUGAR-1KG,Refined Sugar 1 kg,bag,Chini 1kg")
    cat_box.get_by_role("button", name="Save catalog").click()
    expect(dash.get_by_text("Shop catalog updated.", exact=True)).to_be_visible(timeout=10_000)
    expect(dash.locator("#d-shop-catalog")).to_contain_text("7 SKUs")

    dash.get_by_role("button", name="Run cover check").click()
    expect(dash.get_by_text("Underinsured", exact=True)).to_be_visible(timeout=15_000)
    with page.expect_download() as cc_dl:
        dash.get_by_role("button", name="Print-ready cover report").click()
    cc_html = cc_dl.value.path().read_text(encoding="utf-8")
    assert "default-src 'none'" in cc_html and "Verma General Store" in cc_html
    assert "Underinsured" in cc_html and "INV-W3" in cc_html and "not insurance advice" in cc_html
    with page.expect_download() as cc_csv_dl:
        dash.get_by_role("button", name="Export cover CSV").click()
    cc_csv = cc_csv_dl.value.path().read_text(encoding="utf-8")
    assert "shop_name,policy_number,as_of,cover_signal,sum_insured,sku" in cc_csv
    assert "Verma General Store,PIB-2026-VGS-001," in cc_csv and ",underinsured,35000,TEA-250," in cc_csv and ",INV-W3," in cc_csv

    # Verify Broker overview tab aggregates readiness and underinsurance across shops + CSV export
    dash.get_by_role("button", name="Broker overview").click()
    expect(dash.get_by_role("heading", name="Broker portfolio readiness")).to_be_visible(timeout=10_000)
    expect(dash.locator("tr", has_text="Verma General Store")).to_contain_text("underinsured")
    with page.expect_download() as brk_csv_dl:
        dash.get_by_role("button", name="Export broker CSV").click()
    brk_csv = brk_csv_dl.value.path().read_text(encoding="utf-8")
    assert "shop_name,policy_number,as_of,readiness_score" in brk_csv
    assert "Verma General Store,PIB-2026-VGS-001," in brk_csv and ",42880,35000,underinsured" in brk_csv
    dash.get_by_role("button", name="Verma General Store").click()

    # Open ledger files straight into the Claim Pack workspace
    dash.get_by_role("button", name="Open in claim pack").click()
    expect(page.get_by_text("7 files", exact=True)).to_be_visible(timeout=15_000)
    expect(page.locator("#report-body")).to_contain_text("Cardamom Tea 250 g", timeout=20_000)

    # Verify New shop form renders, creates a shop, and supports multi-file auto-dated batch upload
    dash.get_by_role("button", name="Shops").click()
    dash.get_by_role("button", name="New shop").click()
    expect(dash.get_by_role("heading", name="Create a new shop")).to_be_visible()
    dash.get_by_label("Shop name").fill("Corner Grocery")
    dash.get_by_role("button", name="Create shop").click()
    expect(dash.get_by_text('Shop "Corner Grocery" created.', exact=True)).to_be_visible(timeout=10_000)

    dash.get_by_label("Source file(s)").set_input_files([
        str(FIXTURES / "opening-count.csv"),
        str(FIXTURES / "supplier-invoice.pdf"),
    ])
    dash.get_by_role("button", name="Upload").click()
    expect(dash.get_by_text("Added 2 documents to the ledger.", exact=True)).to_be_visible(timeout=15_000)
    expect(dash.locator("tr", has_text="opening-count.csv")).to_contain_text("2026-11-01")
    expect(dash.locator("tr", has_text="supplier-invoice.pdf")).to_contain_text("2026-11-03")

    # Re-uploading an already present file skips cleanly without adding duplicate ledger entries
    dash.get_by_label("Source file(s)").set_input_files([
        str(FIXTURES / "opening-count.csv"),
        str(FIXTURES / "sales-register.csv"),
    ])
    dash.get_by_role("button", name="Upload").click()
    expect(dash.get_by_text("Added 1 document to the ledger (1 already in ledger skipped).", exact=True)).to_be_visible(timeout=15_000)

    # Clean up both shops
    dash.get_by_role("button", name="Shops").click()
    dash.get_by_role("button", name="Delete shop Corner Grocery").click()
    expect(dash.get_by_text("Corner Grocery")).to_be_hidden(timeout=10_000)
    dash.get_by_role("button", name="Delete shop Verma General Store").click()
    expect(dash.get_by_text("No shops yet.", exact=False)).to_be_visible(timeout=10_000)

    assert not errors, errors
    page.close()


def verify_surveyor(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    verify_initial(page, url)
    pick_review(page)
    page.get_by_role("button", name="Save sealed version").click()
    expect(page.get_by_text("Version 1 sealed and saved.")).to_be_visible(timeout=20_000)

    vault_box = page.locator("#vault")
    vault_box.get_by_label("Recipient label (optional)").fill("Surveyor Priya Nair")
    vault_box.get_by_role("button", name="Create surveyor link").click()
    expect(vault_box.get_by_role("link", name="Open review page")).to_be_visible(timeout=10_000)
    expect(vault_box.get_by_role("button", name="Copy surveyor link")).to_be_visible()
    share_href = vault_box.get_by_role("link", name="Open review page").get_attribute("href")
    assert share_href and share_href.startswith("/share/")

    review_page = browser.new_page(viewport={"width": 1440, "height": 960}, accept_downloads=True)
    review_page.on("pageerror", lambda error: errors.append(str(error)))
    review_page.goto(url + share_href, wait_until="domcontentloaded")
    expect(review_page.get_by_text("Seal registered in vault", exact=True)).to_be_visible(timeout=15_000)
    expect(review_page.locator("#surveyor-checklist")).to_contain_text("Ready for sealing and surveyor review")
    review_page.get_by_role("button", name="Cardamom Tea 250 g").click()
    expect(review_page.locator(".equation")).to_contain_text("0 + 120 - 36 - 24 = 60")

    # Inspect original return PNG with OCR highlight box and download bytes from the read-only surveyor page
    ret_card = review_page.locator("details", has_text="Supplier return / RET-982")
    ret_card.get_by_role("button", name="Inspect source").click()
    s_dialog = review_page.get_by_role("dialog", name="Original source")
    expect(s_dialog.get_by_role("img")).to_be_visible(timeout=10_000)
    assert s_dialog.get_by_role("img").evaluate("image => image.decode().then(() => image.naturalWidth > 0)")
    expect(s_dialog.locator(".ocr-highlight-box")).to_be_visible()
    expect(s_dialog.locator(".reader-trace")).to_have_text("Reader trace: RapidOCR two passes agree")
    review_page.keyboard.press("Escape")
    expect(s_dialog).to_be_hidden()

    with review_page.expect_download() as dl_event:
        ret_card.get_by_role("link", name="Download original (supplier-return.png)").click()
    assert dl_event.value.path().read_bytes() == (FIXTURES / "supplier-return.png").read_bytes()

    # Submit an Accept and a Query on lines
    ret_card.get_by_label("Note (required for a query)").fill("Confirm vehicle slip number for 2 cartons.")
    ret_card.get_by_role("button", name="Raise query").click()
    expect(review_page.get_by_text("Query recorded on this line.", exact=True)).to_be_visible(timeout=10_000)
    expect(review_page.get_by_text("Confirm vehicle slip number for 2 cartons.", exact=True)).to_be_visible()

    inv_card = review_page.locator("details", has_text="Purchase invoice / VG-2048")
    inv_card.get_by_role("button", name="Accept line").click()
    expect(review_page.get_by_text("Line marked accepted.", exact=True)).to_be_visible(timeout=10_000)
    expect(review_page.get_by_text("1 accepted / 1 queried", exact=True)).to_be_visible()
    with review_page.expect_download() as rev_dl:
        review_page.get_by_role("button", name="Export review record").click()
    rev_record = json.loads(rev_dl.value.path().read_bytes())
    assert rev_record["registry_check"]["registered"] is True and len(rev_record["comments"]) == 2
    with review_page.expect_download() as rev_pkt_dl:
        review_page.get_by_role("button", name="Print-ready packet").click()
    rev_pkt_html = rev_pkt_dl.value.path().read_text(encoding="utf-8")
    assert "Surveyor review notes (2)" in rev_pkt_html and "Confirm vehicle slip number for 2 cartons." in rev_pkt_html
    with review_page.expect_download() as rev_csv_dl:
        review_page.get_by_role("button", name="Export CSV").click()
    rev_csv = rev_csv_dl.value.path().read_text(encoding="utf-8")
    assert "TEA-250,Cardamom Tea 250 g,pack,0,120,36,24,60,60," in rev_csv
    assert ",reconciled,1," in rev_csv
    with review_page.expect_download() as rev_lines_dl:
        review_page.get_by_role("button", name="Evidence lines CSV").click()
    rev_lines_csv = rev_lines_dl.value.path().read_text(encoding="utf-8")
    assert "RET-982" in rev_lines_csv and ",-24," in rev_lines_csv and "VG-2048" in rev_lines_csv
    with review_page.expect_download() as rev_zip_dl:
        review_page.get_by_role("link", name="Download bundle (.zip)").click()
    with zipfile.ZipFile(rev_zip_dl.value.path(), "r") as zf:
        assert {"evidence.json", "surveyor-review.json", "originals/supplier-return.png"} <= set(zf.namelist())
    review_page.screenshot(path=RUNTIME / "surveyor.png", full_page=True)

    # Back on owner workspace: reopen case to see surveyor notes and inline row flag, then withdraw DPDP consent
    vault_box.get_by_role("button", name="Open Synthetic shop flood example").click()
    expect(vault_box.get_by_text("1 accepted, 1 queried", exact=False)).to_be_visible(timeout=15_000)
    expect(vault_box.locator("#case-surveyor-notes")).to_contain_text("Confirm vehicle slip number for 2 cartons.")
    page.get_by_role("button", name="Cardamom Tea 250 g").click()
    expect(page.locator("#evidence-body")).to_contain_text("Surveyor queried")
    vault_box.get_by_role("button", name="Withdraw consent").click()
    expect(page.get_by_text("Consent withdrawn (1 active share link(s) revoked).", exact=True)).to_be_visible(timeout=10_000)

    review_page.reload(wait_until="domcontentloaded")
    expect(review_page.get_by_text("This surveyor review link has been revoked.", exact=True).first).to_be_visible(timeout=10_000)
    review_page.close()

    vault_box.get_by_role("button", name="Delete Synthetic shop flood example").click()
    expect(page.get_by_text("0 cases", exact=True)).to_be_visible(timeout=10_000)
    assert not errors, errors
    page.close()


def verify_mobile(browser, url):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    verify_initial(page, url)
    assert page.evaluate("innerWidth === document.documentElement.scrollWidth")
    # Verify mobile bottom navigation switches sections cleanly without horizontal overflow
    expect(page.locator("#mobile-bottom-nav")).to_be_visible()
    page.locator("#mobile-bottom-nav button[data-view='scans']").tap()
    expect(page.locator("#ai-scans")).to_be_visible()
    expect(page.locator("#documents")).to_be_hidden()
    assert page.evaluate("innerWidth === document.documentElement.scrollWidth")
    page.locator("#mobile-bottom-nav button[data-view='history']").tap()
    expect(page.locator("#history-rag")).to_be_visible()
    assert page.evaluate("innerWidth === document.documentElement.scrollWidth")
    page.locator("#mobile-bottom-nav button[data-view='all']").tap()
    expect(page.locator("#documents")).to_be_visible()
    page.screenshot(path=RUNTIME / "mobile.png", full_page=True)
    page.get_by_role("button", name="Needs review (1)").tap()
    expect(page.get_by_role("heading", name="JH-BDL")).to_be_visible()
    page.close()


def verify_app_shell_and_scans(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    verify_initial(page, url)

    # 1. Top menu bar section switching
    for view_key, visible_sel, hidden_sel in [
        ("claim", "#claim-section", "#vault"),
        ("vault", "#vault", "#claim-section"),
        ("ledger", "#dashboard", "#claim-section"),
        ("scans", "#ai-scans", "#claim-section"),
        ("history", "#history-rag", "#claim-section"),
        ("privacy", "#privacy-dpdp", "#claim-section"),
    ]:
        page.locator(f".app-menubar button[data-view='{view_key}']").click()
        expect(page.locator(visible_sel)).to_be_visible()
        expect(page.locator(hidden_sel)).to_be_hidden()

    # 2. Options dialog: pause LLM (fast deterministic local OCR test), compact density, subbar toggle
    page.locator("#options-menu-btn").click()
    opt_dlg = page.locator("#options-dialog")
    expect(opt_dlg).to_be_visible()
    opt_dlg.locator("#opt-allow-llm").uncheck()
    opt_dlg.locator("#opt-auto-save").uncheck()
    opt_dlg.locator("#opt-table-density").select_option("compact")
    assert page.evaluate("document.body.classList.contains('density-compact')") is True
    opt_dlg.locator("#opt-show-subbar").uncheck()
    expect(page.locator("#app-subbar")).to_be_hidden()
    opt_dlg.locator("#opt-show-subbar").check()
    expect(page.locator("#app-subbar")).to_be_visible()
    opt_dlg.get_by_role("button", name="Close").click()
    expect(page.locator("#ai-engine-pill")).to_contain_text("Local OCR")

    # 3. Subbar quick commands: Blank case + Audit vault
    page.locator("#cmd-start-blank").click()
    expect(page.locator("#file-count")).to_have_text("0 files")
    page.locator("#cmd-audit-vault").click()
    expect(page.locator("#op-progress")).to_contain_text("Intact:", timeout=10_000)

    # 4. Simulate camera scan via #camera-capture-input -> archives in SQLite (Vault auto-save stays off!) -> inspect, stage & delete in Scans & AI
    page.locator("#camera-capture-input").set_input_files(str(FIXTURES / "supplier-return.png"))
    expect(page.locator("#op-progress")).to_contain_text("Saved scan", timeout=25_000)
    expect(page.locator("#case-count")).to_have_text("0 cases")

    page.locator(".app-menubar button[data-view='scans']").click()
    expect(page.locator("#scan-archive-count")).to_have_text("1 stored scan", timeout=10_000)
    page.locator("#scan-archive-body").get_by_role("button", name="Inspect scan supplier-return.png").click()
    expect(page.locator("#source-dialog")).to_be_visible()
    expect(page.locator("#source-dialog-body")).to_contain_text("RET-982")
    with page.expect_download() as scan_dl:
        page.locator("#source-download").click()
    assert scan_dl.value.path().read_bytes() == (FIXTURES / "supplier-return.png").read_bytes()
    page.keyboard.press("Escape")

    # Blank case -> go to Scans & AI -> click Add to case -> switches to Claim pack with 1 file staged!
    page.locator("#cmd-start-blank").click()
    expect(page.locator("#file-count")).to_have_text("0 files")
    page.locator(".app-menubar button[data-view='scans']").click()
    page.locator("#scan-archive-body").get_by_role("button", name="Add scan supplier-return.png to case").click()
    expect(page.locator("#claim-section")).to_be_visible()
    expect(page.locator("#file-count")).to_have_text("1 file")

    # Verify Unified Invoice & Photo History + Hybrid RAG Explorer + Menu section cards before deleting scan
    page.locator("#options-menu-btn").click()
    expect(page.locator("#options-dialog")).to_be_visible()
    page.locator("#menu-section-grid [data-menu-view='history']").click()
    expect(page.locator("#options-dialog")).to_be_hidden()
    expect(page.locator("#history-rag")).to_be_visible()
    expect(page.locator("#hist-stat-photos")).to_have_text("1", timeout=10_000)
    photo_img = page.locator("#history-photo-gallery img").first
    expect(photo_img).to_be_visible(timeout=10_000)
    assert photo_img.evaluate("image => image.decode().then(() => image.naturalWidth > 0)")

    page.locator("#rag-query-input").fill("RET-982 return photo")
    page.locator("#rag-submit-btn").click()
    expect(page.locator("#rag-answer-box")).to_be_visible(timeout=15_000)
    expect(page.locator("#rag-answer-brief")).to_contain_text("RET-982", timeout=15_000)
    expect(page.locator("#rag-citations-grid .rag-cite-card").first).to_contain_text("RET-982")

    page.locator("#cmd-start-blank").click()
    expect(page.locator("#file-count")).to_have_text("0 files")
    page.locator(".app-menubar button[data-view='history']").click()
    page.locator("#rag-citations-grid").get_by_role("button", name="Add historical record supplier-return.png to case").click()
    expect(page.locator("#claim-section")).to_be_visible()
    expect(page.locator("#file-count")).to_have_text("1 file")

    # Delete archived scan
    page.locator(".app-menubar button[data-view='scans']").click()
    page.locator("#scan-archive-body").get_by_role("button", name="Delete scan supplier-return.png").click()
    expect(page.locator("#scan-archive-count")).to_have_text("0 stored scans", timeout=10_000)

    # 5. Privacy and DPDP Center: live server PII redaction, seal-registry zero-leak probe, LLM consent, DPDP register export & erasure guard
    page.locator("#cmd-privacy-center").click()
    expect(page.locator("#privacy-dpdp")).to_be_visible()
    expect(page.locator("#claim-section")).to_be_hidden()
    page.locator("#dpdp-redact-run-btn").click()
    expect(page.locator("#dpdp-redact-output")).to_be_visible()
    expect(page.locator("#dpdp-redact-output")).to_contain_text("[REDACTED-GSTIN]")
    expect(page.locator("#dpdp-redact-output")).to_contain_text("[REDACTED-ID]")
    expect(page.locator("#dpdp-redact-output")).to_contain_text("[REDACTED-UPI]")
    expect(page.locator("#dpdp-redact-output")).to_contain_text("TEA-250")

    page.locator("#dpdp-seal-probe-btn").click()
    expect(page.locator("#dpdp-seal-output")).to_be_visible()
    expect(page.locator("#dpdp-seal-output")).to_contain_text('"registered":')

    page.locator("#dpdp-withdraw-llm-btn").click()
    expect(page.locator("#dpdp-llm-consent-pill")).to_contain_text("Withdrawn", timeout=10_000)
    page.locator("#dpdp-grant-llm-btn").click()
    expect(page.locator("#dpdp-llm-consent-pill")).to_contain_text("Consent active", timeout=10_000)
    expect(page.locator("#dpdp-consents-body")).to_contain_text("cloud_llm_extraction")

    with page.expect_download() as dpdp_dl:
        page.locator("#dpdp-export-register-btn").click()
    dpdp_json = json.loads(dpdp_dl.value.path().read_bytes())
    assert dpdp_json["overview"]["residency"]["cloud_vault_storage"] is False

    expect(page.locator("#dpdp-erase-vault-btn")).to_be_disabled()
    page.locator("#dpdp-erase-confirm-input").fill("ERASE LOCAL VAULT")
    expect(page.locator("#dpdp-erase-vault-btn")).to_be_enabled()
    page.locator("#dpdp-erase-confirm-input").fill("")
    expect(page.locator("#dpdp-erase-vault-btn")).to_be_disabled()

    # 6. Multilingual UI (13 Indian languages), Hands-Free Voice/Chat Copilot & Inline LLM Integrations
    page.locator("#options-menu-btn").click()
    page.locator("#opt-allow-llm").uncheck()
    page.locator("#options-dialog").get_by_role("button", name="Close").click()

    page.locator("#cmd-sample-case").click()
    expect(page.get_by_role("button", name="Cardamom Tea 250 g")).to_be_visible(timeout=20_000)
    expect(page.locator("#lang-select option")).to_have_count(13)
    page.locator("#lang-select").select_option("hi-IN")
    expect(page.locator("h1[data-i18n='hero_title']")).to_have_text("स्टॉक रिकंसिलिएशन")
    expect(page.locator(".app-menubar button[data-view='claim']")).to_have_text("क्लेम पैक")

    # Inline AI report summary + SKU formula explanation + AI suggest SKU on held review card
    page.locator("#ai-explain-report-btn").click()
    expect(page.locator("#ai-report-brief")).to_be_visible(timeout=15_000)
    expect(page.locator("#ai-report-brief")).to_contain_text("TEA-250", timeout=20_000)
    page.get_by_role("button", name="Cardamom Tea 250 g").click()
    page.locator("button[data-i18n='ai_sku_btn']").click()
    expect(page.locator("#ai-sku-brief")).to_be_visible(timeout=15_000)
    expect(page.locator("#ai-sku-brief")).to_contain_text("TEA-250", timeout=20_000)

    page.locator("button[data-tab='review']").click()
    rev_card = page.locator(".issue-list .review-card").first
    rev_card.locator("button[data-i18n='ai_suggest_btn']").click()
    expect(rev_card).to_contain_text("AI suggestion", timeout=15_000)
    assert rev_card.locator("select").input_value() == "BROOM-01"

    # Quick-fetch chip opens Multilingual AI Chat Copilot with grounded Hindi reply & action chips
    page.locator("#chip-fetch-stock").click()
    expect(page.locator("#ai-chat-dialog")).to_be_visible()
    expect(page.locator("#chat-messages")).to_contain_text("TEA-250", timeout=15_000)
    # Simulate Android/Web voice transcript delivery without typing
    page.evaluate("() => window.StockProofApp.askAi('Show items needing review', { fromVoice: true, forceOpen: true })")
    expect(page.locator("#chat-messages")).to_contain_text("JH-BDL", timeout=15_000)
    page.keyboard.press("Escape")
    expect(page.locator("#ai-chat-dialog")).to_be_hidden()

    # Urdu RTL layout check -> reset preferences restores English LTR cleanly
    page.locator("#lang-select").select_option("ur-IN")
    assert page.evaluate("document.documentElement.getAttribute('dir')") == "rtl"

    page.locator("#options-menu-btn").click()
    page.locator("#opt-reset-prefs").click()
    assert page.evaluate("document.body.dataset.activeView") == "all"
    assert page.evaluate("document.documentElement.getAttribute('dir')") == "ltr"
    expect(page.locator("h1[data-i18n='hero_title']")).to_have_text("Stock reconciliation")
    page.locator("#options-dialog").get_by_role("button", name="Close").click()
    assert not errors, errors
    page.close()


def export_pitch(browser):
    pdf_path = OUTPUT / "pdf" / "stockproof-one-page-pitch.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    page = browser.new_page()
    page.goto((ROOT / "submission" / "stockproof-pitch.html").as_uri())
    page.pdf(path=pdf_path, prefer_css_page_size=True, print_background=True)
    page.close()
    pages = PdfReader(pdf_path).pages
    assert len(pages) == 1, f"Expected 1 page pitch, got {len(pages)}"
    text = pages[0].extract_text()
    assert all(item in text for item in ("StockProof", "60 supported packs", "100% row precision", "45 days", "at least 50%", "Team and theme"))
    print(f"Verified a one-page pitch at {pdf_path}", flush=True)


def caption(page, heading, text, top=False):
    page.evaluate('''({heading, text, top}) => {
      document.getElementById('demo-caption')?.remove();
      const caption = document.createElement('div');
      caption.id = 'demo-caption';
      caption.style.cssText = 'position:fixed;z-index:9;left:4%;right:4%;bottom:14px;pointer-events:none;padding:10px 14px;border-radius:9px;background:#14263a;color:white;font:15px Segoe UI,sans-serif;box-shadow:0 2px 8px #10223866';
      if (top) { caption.style.top = '14px'; caption.style.bottom = 'auto'; }
      const title = document.createElement('strong');
      title.textContent = heading + ' / ';
      title.style.color = '#f8dda8';
      caption.append(title, document.createTextNode(text));
      (document.querySelector('dialog[open]') || document.body).append(caption);
    }''', {"heading": heading, "text": text, "top": top})


def _run_demo_walkthrough(page, url):
    start = monotonic()
    verify_initial(page, url)
    loading = max(0, monotonic() - start - 0.8)
    caption(page, "1. Claim pack", "Reconstruct pre-incident stock from an opening CSV, supplier invoice PDF, POS sales export and photographed return slip.")
    page.wait_for_timeout(4500)

    page.locator("summary", has_text="Purchase invoice / VG-2048").click()
    page.locator("#evidence").scroll_into_view_if_needed()
    caption(page, "AI matching and OCR", "AI matches misspelled Cardamom Tee 250g to the 250 g SKU (+120). On-device OCR reads the return slip (-24) for 60 supported packs.")
    page.wait_for_timeout(4500)

    page.locator("summary", has_text="Supplier return / RET-982").click()
    page.locator("details", has_text="Supplier return / RET-982").get_by_role("button", name="Inspect source").click()
    expect(page.get_by_role("dialog").get_by_role("img")).to_be_visible()
    expect(page.get_by_role("dialog").locator(".ocr-highlight-box")).to_be_visible()
    caption(page, "Visual OCR proof", "Inspect source highlights the exact OCR bounding box on the photographed return slip alongside its SHA-256 checksum.", top=True)
    page.wait_for_timeout(4200)
    page.get_by_role("dialog").get_by_role("button", name="Close").click()

    page.get_by_role("button", name="Outside period (1)").click()
    caption(page, "Cutoff protection", "A post-incident sale on 17 November stays visible in Outside period without changing the 16 November balance.")
    page.wait_for_timeout(3200)

    page.get_by_role("button", name="Needs review (1)").click()
    caption(page, "Human review and readiness", "Ambiguous shorthand JH-BDL is held until confirmed with a reason, flipping the Surveyor readiness checklist to Ready.")
    page.wait_for_timeout(2800)
    confirm_sample_broom(page)
    page.wait_for_timeout(2200)

    page.get_by_role("button", name="Save sealed version").click()
    expect(page.get_by_text("Version 1 sealed and saved.")).to_be_visible(timeout=20_000)
    page.locator("#vault").scroll_into_view_if_needed()
    page.locator("#case-audit-trail summary").click()
    caption(page, "2. Sealed vault and audit trail", "Server-recomputed SHA-256 seal, live Vault intact integrity badge, hash-chained audit trail and downloadable ZIP bundles.")
    page.wait_for_timeout(4000)

    vault_box = page.locator("#vault")
    vault_box.get_by_label("Recipient label (optional)").fill("Surveyor Priya Nair")
    vault_box.get_by_role("button", name="Create surveyor link").click()
    expect(vault_box.get_by_role("link", name="Open review page")).to_be_visible(timeout=10_000)
    expect(vault_box.get_by_role("button", name="Copy surveyor link")).to_be_visible()
    share_href = vault_box.get_by_role("link", name="Open review page").get_attribute("href")
    page.goto(url + share_href, wait_until="domcontentloaded")
    expect(page.get_by_text("Seal registered in vault", exact=True)).to_be_visible(timeout=15_000)
    page.get_by_role("button", name="Cardamom Tea 250 g").click()
    ret_card = page.locator("details", has_text="Supplier return / RET-982")
    ret_card.scroll_into_view_if_needed()
    ret_card.get_by_label("Note (required for a query)").fill("Confirm carrier slip number for 2 cartons.")
    ret_card.get_by_role("button", name="Raise query").click()
    expect(page.get_by_text("Query recorded on this line.", exact=True)).to_be_visible(timeout=10_000)
    caption(page, "3. Surveyor review link", "DPDP-consented read-only link verifies the seal, inspects OCR originals, logs per-line queries and exports ZIP, CSV or packet.")
    page.wait_for_timeout(4500)

    page.goto(url, wait_until="domcontentloaded")
    expect(page.locator("#dashboard").get_by_role("button", name="Load demo shop")).to_be_visible(timeout=20_000)
    dash = page.locator("#dashboard")
    dash.scroll_into_view_if_needed()
    dash.get_by_role("button", name="Load demo shop").click()
    expect(dash.get_by_text("Demo shop loaded", exact=False)).to_be_visible(timeout=20_000)
    dash.get_by_role("button", name="View position").click()
    expect(dash.get_by_text("Stock position as of 2026-11-22", exact=True)).to_be_visible(timeout=15_000)
    dash.scroll_into_view_if_needed()
    caption(page, "4. Weekly stock ledger", "Track running stock position as of any date across weekly uploads with gap detection, alias memory and readiness.")
    page.wait_for_timeout(3800)

    dash.get_by_role("button", name="Cover check").click()
    expect(dash.get_by_text("Cover check as of 2026-11-22", exact=True)).to_be_visible(timeout=15_000)
    dash.scroll_into_view_if_needed()
    caption(page, "5. Cover check and broker overview", "Compare supported stock at documented invoice cost against sum insured, with print-ready reports and portfolio readiness.")
    page.wait_for_timeout(3800)

    dash.get_by_role("button", name="Broker overview").click()
    expect(dash.get_by_role("heading", name="Broker portfolio readiness")).to_be_visible(timeout=10_000)
    dash.scroll_into_view_if_needed()
    page.wait_for_timeout(3200)
    return loading


def record_demo(browser, url):
    import base64
    import shutil

    viewport = {"width": 1440, "height": 1000}
    output = OUTPUT / "stockproof-demo.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        context = browser.new_context(viewport=viewport, record_video_size=viewport, record_video_dir=RUNTIME,
                                      accept_downloads=True)
        page = context.new_page()
        loading = _run_demo_walkthrough(page, url)
        video = page.video
        context.close()
        source = Path(video.path())
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{loading:.2f}", "-i", str(source),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)], check=True)
        source.unlink()
        print(f"Recorded a captioned demo at {output}", flush=True)
        return
    except Exception as exc:
        if "ffmpeg" not in str(exc).lower():
            raise

    # Fallback when Playwright's bundled ffmpeg is absent: capture real Chrome frames via CDP screencast.
    frames_dir = RUNTIME / "cdp-frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport=viewport, accept_downloads=True)
    page = context.new_page()
    cdp = context.new_cdp_session(page)
    recorded = []

    def on_frame(event):
        ts = monotonic()
        idx = len(recorded)
        frame_path = frames_dir / f"frame-{idx:05d}.jpg"
        frame_path.write_bytes(base64.b64decode(event["data"]))
        recorded.append((ts, frame_path))
        cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    cdp.on("Page.screencastFrame", on_frame)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 88, "maxWidth": 1440, "maxHeight": 1000})
    t_start = monotonic()
    loading = _run_demo_walkthrough(page, url)
    t_end = monotonic()
    cdp.send("Page.stopScreencast")
    context.close()

    cutoff = t_start + loading
    kept = [(ts, path) for ts, path in recorded if ts >= cutoff] or recorded
    concat_file = frames_dir / "frames.txt"
    lines = []
    for i, (ts, path) in enumerate(kept):
        nxt = kept[i + 1][0] if i + 1 < len(kept) else t_end
        dur = max(0.04, nxt - ts)
        lines.append(f"file '{path.resolve().as_posix()}'")
        lines.append(f"duration {dur:.4f}")
    lines.append(f"file '{kept[-1][1].resolve().as_posix()}'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-vf", "fps=15,scale=1440:1000:force_original_aspect_ratio=decrease,pad=1440:1000:(ow-iw)/2:(oh-ih)/2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output),
    ], check=True)
    shutil.rmtree(frames_dir, ignore_errors=True)
    print(f"Recorded a captioned demo at {output} ({len(kept)} frames)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--artifacts", action="store_true")
    mode.add_argument("--record-only", action="store_true")
    args = parser.parse_args()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = launch_browser(playwright)
        try:
            if not args.record_only:
                with serve() as url:
                    verify_desktop(browser, url)
                    verify_vault(browser, url)
                    verify_ledger(browser, url)
                    verify_surveyor(browser, url)
                    verify_mobile(browser, url)
                    verify_app_shell_and_scans(browser, url)
                print("Desktop, vault, ledger, surveyor, mobile and production shell checks passed.", flush=True)
            if args.artifacts:
                export_pitch(browser)
            if args.artifacts or args.record_only:
                with serve() as url:
                    record_demo(browser, url)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
