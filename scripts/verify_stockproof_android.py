"""Comprehensive end-to-end on-device verification for StockProof Android on an ADB-connected phone.

Covers first-run onboarding, all user stories (US-01 to US-12), M3 Stock Ledger, M4 Cover Check,
M5 Surveyor Review + DPDP consent withdrawal, SP-45 Salvage, SP-46 GSTR-2B, native Android exports
and dialogs, security/path-traversal/unsafe-URL guards, offline recovery, rotation, and logcat audit.
"""

import base64
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stockproof.__main__ import FIXTURES, Handler, StockProofServer  # noqa: E402
from stockproof.store import Vault  # noqa: E402

RUNTIME = ROOT / ".runtime" / "stockproof"
SCREENS = RUNTIME / "android-screens"
PKG = "com.stockproof.app"
ACTIVITY = f"{PKG}/.MainActivity"
APK = ROOT / "android" / "build" / "stockproof-debug.apk"
DEVICE_DOWNLOADS = f"/sdcard/Android/data/{PKG}/files/Download"


def adb(serial, *args, check=True, text=True):
    cmd = ["adb", "-s", serial, *args]
    res = subprocess.run(cmd, capture_output=True, text=text, check=False)
    if check and res.returncode != 0:
        err = res.stderr if text else res.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"adb {' '.join(args)} failed ({res.returncode}): {err.strip()}")
    return res


def pick_device():
    res = subprocess.run(["adb", "devices"], capture_output=True, text=True, check=True)
    for line in res.stdout.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    raise RuntimeError("No authorized ADB device found. Connect an Android device with USB debugging enabled.")


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def capture_screen(serial, name):
    SCREENS.mkdir(parents=True, exist_ok=True)
    raw = adb(serial, "exec-out", "screencap", "-p", text=False).stdout
    out = SCREENS / f"{name}.png"
    out.write_bytes(raw)
    return out


def dump_ui_xml(serial):
    for _ in range(6):
        adb(serial, "shell", "rm", "-f", "/sdcard/sp_ui.xml", check=False)
        adb(serial, "shell", "uiautomator", "dump", "--compressed", "/sdcard/sp_ui.xml", check=False)
        res = adb(serial, "shell", "cat", "/sdcard/sp_ui.xml", check=False)
        if res.returncode == 0 and res.stdout.strip():
            adb(serial, "shell", "rm", "-f", "/sdcard/sp_ui.xml", check=False)
            return res.stdout
        time.sleep(0.6)
    raise RuntimeError("uiautomator dump could not capture idle UI hierarchy after 6 attempts.")


def find_node_center(xml, text_match):
    pattern = rf'text="{re.escape(text_match)}"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
    m = re.search(pattern, xml, flags=re.IGNORECASE)
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def tap_text(serial, label, retries=4):
    for _ in range(retries):
        xml = dump_ui_xml(serial)
        pos = find_node_center(xml, label)
        if pos is not None:
            adb(serial, "shell", "input", "tap", str(pos[0]), str(pos[1]))
            time.sleep(0.5)
            return xml
        time.sleep(0.5)
    raise AssertionError(f"Native UI node with text '{label}' not found on screen.")


def wait_for_pid(serial, timeout=15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = adb(serial, "shell", "pidof", PKG, check=False)
        pid = res.stdout.strip().split()
        if pid:
            return pid[0]
        time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for {PKG} process to start.")


def wait_for_cdp(cdp_port, timeout=20.0):
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{cdp_port}/json/list"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                pages = json.loads(resp.read().decode("utf-8"))
                if any(p.get("type") == "page" for p in pages):
                    return pages
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for WebView CDP on port {cdp_port}.")


def run_android_e2e():
    serial = pick_device()
    model = adb(serial, "shell", "getprop", "ro.product.model").stdout.strip()
    sdk = adb(serial, "shell", "getprop", "ro.build.version.sdk").stdout.strip()
    print(f"Target Android device: {serial} ({model}, API {sdk})")

    if not APK.is_file():
        raise RuntimeError(f"APK not found at {APK}. Run android/build_apk.ps1 first.")
    adb(serial, "install", "-r", str(APK))

    adb(serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP", check=False)
    adb(serial, "shell", "wm", "dismiss-keyguard", check=False)
    adb(serial, "shell", "rm", "-rf", DEVICE_DOWNLOADS, check=False)
    adb(serial, "shell", "am", "force-stop", PKG, check=False)
    adb(serial, "logcat", "-c", check=False)

    RUNTIME.mkdir(parents=True, exist_ok=True)
    db_path = RUNTIME / "verify-android.sqlite3"
    if db_path.exists():
        db_path.unlink()

    httpd = StockProofServer(("127.0.0.1", 0), Handler)
    httpd.vault = Vault(db_path)
    server_port = httpd.server_port
    server_thread = Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    cdp_port = free_port()
    base_url = f"http://127.0.0.1:{server_port}"
    try:
        adb(serial, "reverse", f"tcp:{server_port}", f"tcp:{server_port}")
        adb(serial, "shell", "am", "start", "-n", ACTIVITY, "--es", "server_url", base_url, "--ez", "force_onboarding", "true")
        pid = wait_for_pid(serial)
        time.sleep(1.0)

        # TC-01: First-run 4-step Onboarding Wizard (Step 1 -> 2 -> Back -> 1 -> 2 -> 3 -> 4 live probe -> Start)
        ob1 = dump_ui_xml(serial)
        assert "STEP 1 OF 4" in ob1 and "Rebuild stock evidence you can prove" in ob1, "Onboarding Step 1 did not appear on fresh launch"
        capture_screen(serial, "00-onboarding-step1")
        tap_text(serial, "Next")
        ob2 = dump_ui_xml(serial)
        assert "STEP 2 OF 4" in ob2 and "Three stages on one evidence engine" in ob2
        tap_text(serial, "Back")
        assert "STEP 1 OF 4" in dump_ui_xml(serial)
        tap_text(serial, "Next")
        tap_text(serial, "Next")
        ob3 = dump_ui_xml(serial)
        assert "STEP 3 OF 4" in ob3 and "Capture invoices, counts and returns" in ob3
        tap_text(serial, "Next")
        time.sleep(1.0)
        ob4 = dump_ui_xml(serial)
        assert "STEP 4 OF 4" in ob4 and f"Engine reachable at 127.0.0.1:{server_port}" in ob4, "Live engine probe in onboarding failed"
        capture_screen(serial, "01-onboarding-step4-live")
        tap_text(serial, "Start StockProof")
        time.sleep(1.2)
        print("[PASS] TC-01 First-run 4-step onboarding wizard & live engine probe")

        # Re-open onboarding via Guide toolbar button and test Skip
        tap_text(serial, "Guide")
        assert "STEP 1 OF 4" in dump_ui_xml(serial), "Guide button did not reopen onboarding"
        tap_text(serial, "Skip")
        time.sleep(0.8)

        adb(serial, "forward", f"tcp:{cdp_port}", f"localabstract:webview_devtools_remote_{pid}")
        wait_for_cdp(cdp_port)

        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{cdp_port}")
            context = browser.contexts[0]
            page = context.pages[0]
            js_errors = []
            page.on("pageerror", lambda err: js_errors.append(str(err)))

            # TC-02: US-01 / US-02 / US-03 / US-06 Workspace load, balances, cutoff exclusion & viewport sanity
            expect(page.get_by_role("heading", name="Stock reconciliation")).to_be_visible(timeout=20_000)
            expect(page.get_by_role("button", name="Cardamom Tea 250 g")).to_be_visible(timeout=25_000)
            app_info = json.loads(page.evaluate("() => window.StockProofAndroid.getAppInfo()"))
            assert app_info["app"] == "StockProof Android" and app_info["version"] == "2.7.0", app_info
            assert str(app_info["sdk"]) == sdk and app_info["server_url"] == base_url
            overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            assert overflow <= 2, f"Unexpected horizontal overflow on mobile: {overflow}px"
            expect(page.locator(".equation")).to_contain_text("0 + 120 - 36 - 24 = 60")
            page.locator('button[data-tab="excluded"]').click()
            expect(page.locator("#report-body")).to_contain_text("2026-11-17")
            page.locator('button[data-tab="stock"]').click()
            capture_screen(serial, "02-home-reconciliation")
            print("[PASS] TC-02 US-01/02/03/06 Reconciliation, 60-pack tea, cutoff exclusion & mobile layout")

            # TC-03: US-07 Original source inspection + OCR bounding-box highlight + reader trace
            page.locator("summary", has_text="RET-982").click()
            page.locator("details[open] button", has_text="Inspect source").click()
            expect(page.locator("#source-dialog")).to_be_visible()
            expect(page.locator(".ocr-highlight-box")).to_be_visible()
            expect(page.locator("#source-dialog-body")).to_contain_text("RapidOCR two passes agree")
            capture_screen(serial, "03-source-ocr-highlight")
            page.locator("#source-dialog button", has_text="Close").click()
            print("[PASS] TC-03 US-07 Source inspection, OCR highlight box & reader trace")

            # TC-04: US-04 / US-05 / US-08 Held line review, undo, re-apply & stale export blocking
            page.locator('button[data-tab="review"]').click()
            form = page.locator(".review-card form.review-form").first
            form.locator("select").select_option("BROOM-01")
            form.locator("input").fill("Checked broom shorthand on shelf.")
            form.get_by_role("button", name="Confirm match").click()
            expect(page.get_by_text("Reconciled", exact=True)).to_be_visible(timeout=15_000)
            page.locator('button[data-tab="stock"]').click()
            page.locator('button.stock-choice[data-sku="BROOM-01"]').click()
            page.locator("#evidence-body details summary", has_text="Sale").click()
            page.locator("#evidence-body details[open] button", has_text="Undo review").click()
            expect(page.get_by_text("Provisional", exact=True)).to_be_visible(timeout=15_000)
            page.locator('button[data-tab="review"]').click()
            form2 = page.locator(".review-card form.review-form").first
            form2.locator("select").select_option("BROOM-01")
            form2.locator("input").fill("Re-confirmed broom shorthand on mobile.")
            form2.get_by_role("button", name="Confirm match").click()
            expect(page.get_by_text("Reconciled", exact=True)).to_be_visible(timeout=15_000)
            # Stale export blocking edge case
            page.locator("#coverage").uncheck()
            expect(page.get_by_role("button", name="Export evidence")).to_be_disabled()
            expect(page.get_by_role("button", name="Save sealed version")).to_be_disabled()
            page.locator("#coverage").check()
            page.get_by_role("button", name="Reconcile stock").click()
            expect(page.get_by_text("Reconciled", exact=True)).to_be_visible(timeout=15_000)
            print("[PASS] TC-04 US-04/05/08 Held line review, undo, re-apply & stale export blocking")

            # TC-05: SP-45 Salvage & damage schedule (invalid sum rejection + valid 35/15/10 save)
            page.locator('button[data-tab="stock"]').click()
            page.get_by_role("button", name="Cardamom Tea 250 g").click()
            page.locator("#salvage-split summary").click()
            s_inputs = page.locator("#salvage-split input[type='number']")
            s_inputs.nth(0).fill("50")
            s_inputs.nth(1).fill("15")
            s_inputs.nth(2).fill("10")
            page.locator("#salvage-split button[type='submit']").click()
            expect(page.locator("#notice")).to_contain_text("must add up to the supported balance (60)")
            s_inputs.nth(0).fill("35")
            s_inputs.nth(1).fill("15")
            s_inputs.nth(2).fill("10")
            page.locator("#salvage-split input[type='text']").fill("Water-damaged cartons on lower shelf")
            page.locator("#salvage-split button[type='submit']").click()
            expect(page.locator("#salvage-split summary")).to_contain_text("Damaged 35 / Salvageable 15 / Undamaged 10", timeout=15_000)
            print("[PASS] TC-05 SP-45 Salvage split validation & 35/15/10 save")

            # TC-06: SP-46 GSTR-2B purchase coverage check
            gstr2b_b64 = base64.b64encode((FIXTURES / "gstr2b-sample.csv").read_bytes()).decode("ascii")
            page.evaluate("""(b64) => {
                state.gstr2b = { name: 'gstr2b-sample.csv', content: b64 };
                changed(false);
                renderGstr2bStatus();
            }""", gstr2b_b64)
            page.get_by_role("button", name="Reconcile stock").click()
            expect(page.locator("#gstr2b-coverage")).to_be_visible(timeout=15_000)
            expect(page.locator("#gstr2b-coverage")).to_contain_text("1 matched / 1 not uploaded / 0 not in GSTR-2B")
            expect(page.locator("#gstr2b-coverage")).to_contain_text("KD-9012")
            expect(page.locator("#readiness-checklist")).to_contain_text("GSTR-2B invoice(s) not uploaded")
            capture_screen(serial, "04-gstr2b-coverage")
            print("[PASS] TC-06 SP-46 GSTR-2B purchase coverage check")

            # TC-07: US-09 / US-10 / US-11 Vault v1/v2, Diff, Audit Trail, Native Exports & Tamper Verification
            page.get_by_role("button", name="Save sealed version").click()
            expect(page.get_by_text("Version 1 sealed and saved.")).to_be_visible(timeout=20_000)
            page.locator("#coverage").uncheck()
            page.get_by_role("button", name="Reconcile stock").click()
            expect(page.get_by_text("Provisional", exact=True)).to_be_visible(timeout=15_000)
            page.get_by_role("button", name="Save sealed version").click()
            expect(page.get_by_text("Version 2 sealed and saved.")).to_be_visible(timeout=20_000)
            page.get_by_role("button", name="Compare v1 to v2").click()
            expect(page.locator("#version-diff")).to_contain_text("Status: reconciled -> provisional", timeout=10_000)
            expect(page.locator("#case-audit-trail")).to_contain_text("Audit trail")

            # Native Android blob exports + path traversal & empty payload defense
            page.get_by_role("button", name="Export evidence").click()
            page.get_by_role("button", name="Export CSV").click()
            page.get_by_role("button", name="Evidence lines CSV").click()
            page.get_by_role("button", name="Print-ready packet").click()
            time.sleep(1.2)
            exports = json.loads(page.evaluate("() => window.StockProofAndroid.listExports()"))
            export_names = {e["name"] for e in exports}
            assert any(n.endswith(".json") for n in export_names), export_names
            assert any(n.endswith(".csv") and "-lines-" not in n for n in export_names), export_names
            assert any("-lines-" in n and n.endswith(".csv") for n in export_names), export_names
            assert any(n.endswith(".html") for n in export_names), export_names
            trav_res = json.loads(page.evaluate(
                "() => window.StockProofAndroid.saveExport('../../evil\\u202e.txt', 'text/plain', btoa('safe'))"
            ))
            assert trav_res["ok"] is True and trav_res["name"] == "evil.txt", trav_res
            empty_res = json.loads(page.evaluate(
                "() => window.StockProofAndroid.saveExport('empty.txt', 'text/plain', '')"
            ))
            assert empty_res["ok"] is False

            # US-11 Verify intact vs tampered export via /api/verify
            sealed_json_name = next(n for n in export_names if n.endswith(".json"))
            raw_sealed = adb(serial, "shell", "cat", f"{DEVICE_DOWNLOADS}/{sealed_json_name}").stdout
            sealed_obj = json.loads(raw_sealed)
            v_ok = page.evaluate("""async (obj) => {
                const r = await fetch('/api/verify', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(obj)});
                return r.json();
            }""", sealed_obj)
            assert v_ok["intact"] is True and v_ok["registered"] is True, v_ok
            tampered_obj = json.loads(raw_sealed)
            tampered_obj["stock"][0]["balance"] = 9999
            v_bad = page.evaluate("""async (obj) => {
                const r = await fetch('/api/verify', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(obj)});
                return r.json();
            }""", tampered_obj)
            assert v_bad["intact"] is False and v_bad["registered"] is False, v_bad
            print("[PASS] TC-07 US-09/10/11 Vault v1/v2, diff, native exports, path-traversal defense & tamper verify")

            # TC-08: M5 Surveyor Review + PII-masked Share + Line Query + DPDP Consent Withdrawal
            case_id = sealed_obj["seal"]["case_id"]
            # Create PII-masked share via API and confirm GSTIN masking + 400 bundle withholding
            masked_share = page.evaluate("""async (cid) => {
                const r = await fetch(`/api/cases/${cid}/shares`, {
                    method:'POST', headers:{'Content-Type':'application/json'},
                    body: JSON.stringify({version: 2, expires_hours: 24, label: 'Masked', consent_confirmed: true, redact_pii: true})
                });
                return r.json();
            }""", case_id)
            masked_tok = masked_share["token"]
            masked_data = page.evaluate("""async (tok) => (await fetch(`/api/shares/${tok}`)).json()""", masked_tok)
            assert masked_data["export"]["gstr2b"]["matched"][0]["supplier_gstin"] == "[REDACTED-GSTIN]"
            bundle_status = page.evaluate("""async (tok) => (await fetch(`/api/shares/${tok}/bundle`)).status""", masked_tok)
            assert bundle_status == 400, f"Expected 400 on masked share bundle, got {bundle_status}"

            # Standard surveyor link via UI -> open -> check GSTR-2B, Salvage, Checklist -> Raise query -> Back
            page.locator("#history button", has_text="Create surveyor link").click()
            share_link = page.locator("#history a[href^='/share/']").first
            expect(share_link).to_be_visible(timeout=10_000)
            share_href = share_link.get_attribute("href")
            page.goto(f"{base_url}{share_href}")
            expect(page.locator("#surveyor-gstr2b")).to_be_visible(timeout=15_000)
            expect(page.locator("#surveyor-checklist")).to_be_visible()
            page.get_by_role("button", name="Cardamom Tea 250 g").click()
            expect(page.locator("#surveyor-salvage")).to_be_visible()
            # Raise a surveyor query on the first evidence line
            q_form = page.locator(".surveyor-comment-form").first
            q_form.locator("input[placeholder*='query']").fill("Please confirm batch date on mobile.")
            q_form.get_by_role("button", name="Raise query").click()
            expect(page.locator(".surveyor-comment.queried")).to_be_visible(timeout=10_000)
            capture_screen(serial, "05-surveyor-review-query")
            # Native Android Back button returns to main workspace
            adb(serial, "shell", "input", "keyevent", "KEYCODE_BACK")
            expect(page.get_by_role("heading", name="Stock reconciliation")).to_be_visible(timeout=15_000)

            # Withdraw DPDP sharing consent and confirm share link is atomically revoked (404)
            consents = page.evaluate("""async (cid) => (await fetch(`/api/cases/${cid}/consents`)).json()""", case_id)["consents"]
            active_consent = next(c for c in consents if c["purpose"] == "claim_evidence_share" and not c.get("withdrawn_at"))
            page.evaluate("""async ([cid, conId]) => {
                await fetch(`/api/cases/${cid}/consents/${conId}`, {method:'DELETE'});
            }""", [case_id, active_consent["id"]])
            revoked_status = page.evaluate("""async (tok) => (await fetch(`/api/shares/${tok}`)).status""", masked_tok)
            assert revoked_status == 404, f"Expected 404 after consent withdrawal, got {revoked_status}"
            print("[PASS] TC-08 M5 Surveyor review, PII-masked share, line query, Back nav & DPDP revocation")

            # TC-09: US-12 Case deletion & erasure verification
            page.once("dialog", lambda dialog: dialog.accept())
            page.locator("#cases button", has_text="Delete").first.click()
            expect(page.get_by_text("0 cases", exact=True)).to_be_visible(timeout=10_000)
            v_deleted = page.evaluate("""async (obj) => {
                const r = await fetch('/api/verify', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(obj)});
                return r.json();
            }""", sealed_obj)
            assert v_deleted["intact"] is True and v_deleted["registered"] is False
            print("[PASS] TC-09 US-12 Case deletion & erasure verified")

            # TC-10: M3 Stock Ledger + M4 Cover Check (Underinsured flip) + Remembered Alias + Broker Overview
            dash = page.locator("#dashboard")
            dash.get_by_role("button", name="Load demo shop").click()
            expect(dash.get_by_text("Demo shop loaded", exact=False)).to_be_visible(timeout=20_000)
            dash.get_by_role("button", name="View position", exact=True).click()
            expect(dash.locator("#d-pos-checklist")).to_be_visible(timeout=15_000)
            dash.get_by_role("button", name="Cover check", exact=True).click()
            expect(dash.get_by_text("42,880", exact=False)).to_be_visible(timeout=15_000)
            # Lower sum insured to 35000 to verify Underinsured signal
            dash.get_by_role("button", name="Verma General Store").click()
            dash.get_by_label("Sum insured (INR)").fill("35000")
            dash.get_by_role("button", name="Save policy").click()
            expect(dash.get_by_text("Policy details updated.", exact=True)).to_be_visible(timeout=10_000)
            dash.get_by_role("button", name="Cover check", exact=True).click()
            expect(dash.get_by_text("Underinsured", exact=True)).to_be_visible(timeout=15_000)
            capture_screen(serial, "06-cover-check-underinsured")
            dash.get_by_role("button", name="Broker overview", exact=True).click()
            expect(dash.get_by_text("Verma General Store", exact=False).first).to_be_visible(timeout=15_000)
            print("[PASS] TC-10 M3/M4 Stock Ledger, Position checklist, Cover Check underinsured flip & Broker Overview")

            # TC-12: Production App Shell - Mobile Bottom Nav, Subbar Quick Commands, Scans & AI Center, and Options Dialog
            expect(page.locator("#mobile-bottom-nav")).to_be_visible()
            page.locator("#mobile-bottom-nav button[data-view='scans']").click()
            expect(page.locator("#ai-scans")).to_be_visible()
            expect(page.locator("#claim-section")).to_be_hidden()
            overflow_scans = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            assert overflow_scans <= 2, f"Overflow on Scans & AI view: {overflow_scans}px"

            # Open Options dialog, pause LLM for deterministic offline scan test, verify compact density & subbar toggle
            page.locator("#options-menu-btn").click()
            expect(page.locator("#options-dialog")).to_be_visible()
            page.locator("#opt-allow-llm").uncheck()
            page.locator("#opt-auto-save").uncheck()
            page.locator("#opt-table-density").select_option("compact")
            assert page.evaluate("() => document.body.classList.contains('density-compact')") is True
            capture_screen(serial, "09-mobile-options-dialog")
            page.locator("#options-dialog").get_by_role("button", name="Close").click()

            # Subbar quick command: Blank case + Audit vault
            page.locator("#cmd-start-blank").click()
            expect(page.locator("#file-count")).to_have_text("0 files")
            page.locator("#cmd-audit-vault").click()
            expect(page.locator("#op-progress")).to_contain_text("Intact:", timeout=15_000)

            # Ingest simulated camera photo via window.__spOnCameraScan -> inspect, stage & delete from Scans & AI archive
            ret_b64 = base64.b64encode((FIXTURES / "supplier-return.png").read_bytes()).decode("ascii")
            page.evaluate("(b64) => window.__spOnCameraScan('mobile-return-scan.png', b64, 'claim')", ret_b64)
            expect(page.locator("#op-progress")).to_contain_text("Saved scan", timeout=25_000)
            page.locator("#mobile-bottom-nav button[data-view='scans']").click()
            expect(page.locator("#scan-archive-count")).to_have_text("1 stored scan", timeout=10_000)
            page.locator("#scan-archive-card").scroll_into_view_if_needed()
            capture_screen(serial, "10-mobile-scans-ai-center")
            page.locator("#scan-archive-body").get_by_role("button", name="Inspect scan mobile-return-scan.png").click()
            expect(page.locator("#source-dialog")).to_be_visible()
            expect(page.locator("#source-dialog-body")).to_contain_text("RET-982")
            page.locator("#source-dialog button", has_text="Close").click()

            page.locator("#cmd-start-blank").click()
            expect(page.locator("#file-count")).to_have_text("0 files")
            page.locator("#mobile-bottom-nav button[data-view='scans']").click()
            page.locator("#scan-archive-body").get_by_role("button", name="Add scan mobile-return-scan.png to case").click()
            expect(page.locator("#claim-section")).to_be_visible()
            expect(page.locator("#file-count")).to_have_text("1 file")

            # Verify Invoice & Photo History + Hybrid RAG tab on mobile bottom nav (photo thumbnail decode + RAG citations + 0px overflow)
            page.locator("#mobile-bottom-nav button[data-view='history']").click()
            expect(page.locator("#history-rag")).to_be_visible()
            overflow_hist = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            assert overflow_hist <= 2, f"Overflow on History & RAG mobile view: {overflow_hist}px"
            expect(page.locator("#hist-stat-photos")).to_have_text("1", timeout=10_000)
            mob_photo = page.locator("#history-photo-gallery img").first
            expect(mob_photo).to_be_visible(timeout=10_000)
            assert mob_photo.evaluate("image => image.decode().then(() => image.naturalWidth > 0)")
            page.locator("#rag-search-card .rag-sample-chip").first.click()
            expect(page.locator("#rag-answer-box")).to_be_visible(timeout=15_000)
            expect(page.locator("#rag-citations-grid .rag-cite-card").first).to_contain_text("RET-982", timeout=15_000)
            overflow_after_rag = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            assert overflow_after_rag <= 2, f"Overflow after opening RAG answer box on mobile: {overflow_after_rag}px"
            page.evaluate("() => { document.querySelector('#toast-stack')?.replaceChildren(); window.StockProofProgress?.hide(); window.scrollTo(0, 0); }")
            time.sleep(0.4)
            capture_screen(serial, "16-mobile-history-photos-rag")

            page.locator("#mobile-bottom-nav button[data-view='scans']").click()
            page.once("dialog", lambda dialog: dialog.accept())
            page.locator("#scan-archive-body").get_by_role("button", name="Delete scan mobile-return-scan.png").click()
            expect(page.locator("#scan-archive-count")).to_have_text("0 stored scans", timeout=10_000)

            # Verify dedicated Privacy and DPDP tab on mobile bottom nav (live redaction + seal probe + LLM consent + zero overflow)
            page.locator("#mobile-bottom-nav button[data-view='privacy']").click()
            expect(page.locator("#privacy-dpdp")).to_be_visible()
            expect(page.locator("#claim-section")).to_be_hidden()
            overflow_dpdp = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            assert overflow_dpdp <= 2, f"Overflow on Privacy & DPDP view: {overflow_dpdp}px"
            page.locator("#dpdp-redact-run-btn").click()
            expect(page.locator("#dpdp-redact-output")).to_contain_text("[REDACTED-GSTIN]", timeout=10_000)
            expect(page.locator("#dpdp-redact-output")).to_contain_text("[REDACTED-ID]")
            page.locator("#dpdp-seal-probe-btn").click()
            expect(page.locator("#dpdp-seal-output")).to_contain_text('"registered":', timeout=10_000)
            page.locator("#dpdp-withdraw-llm-btn").click()
            expect(page.locator("#dpdp-llm-consent-pill")).to_contain_text("Withdrawn", timeout=10_000)
            page.locator("#dpdp-grant-llm-btn").click()
            expect(page.locator("#dpdp-llm-consent-pill")).to_contain_text("Consent active", timeout=10_000)
            page.evaluate("() => { document.querySelector('#toast-stack')?.replaceChildren(); window.StockProofProgress?.hide(); window.scrollTo(0, 0); }")
            time.sleep(0.4)
            capture_screen(serial, "14-mobile-privacy-dpdp-center")

            # Verify 13-language Indian UI, Native Android Voice TTS/STT bridge, Hands-free quick chip & AI Chat Copilot on OnePlus 9
            app_bridge_caps = json.loads(page.evaluate("() => window.StockProofAndroid.getAppInfo()"))
            assert app_bridge_caps.get("voice_tts") is True and app_bridge_caps.get("voice_stt") is True
            assert app_bridge_caps.get("languages") == 13

            page.locator("#options-menu-btn").click()
            page.locator("#opt-allow-llm").uncheck()
            page.locator("#options-dialog").get_by_role("button", name="Close").click()

            page.locator("#mobile-bottom-nav button[data-view='all']").click()
            page.locator("#load-demo").click()
            expect(page.get_by_role("button", name="Cardamom Tea 250 g")).to_be_visible(timeout=25_000)
            page.locator("#lang-select").select_option("hi-IN")
            expect(page.locator("h1[data-i18n='hero_title']")).to_have_text("स्टॉक रिकंसिलिएशन")
            overflow_hi = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            assert overflow_hi <= 2, f"Overflow on Hindi mobile layout: {overflow_hi}px"

            page.locator("#chip-fetch-stock").click()
            expect(page.locator("#ai-chat-dialog")).to_be_visible()
            expect(page.locator("#chat-messages")).to_contain_text("TEA-250", timeout=15_000)
            # Simulate hands-free speech query + native Android TTS speak + clean stop via StockProofVoice
            page.evaluate("() => window.StockProofApp.askAi('Show items needing review', { fromVoice: true, forceOpen: true })")
            expect(page.locator("#chat-messages")).to_contain_text("JH-BDL", timeout=15_000)
            spoke_ok = page.evaluate("() => window.StockProofVoice.speak('स्टॉक संतुलन तैयार है', 'hi-IN')")
            assert spoke_ok is True
            time.sleep(0.4)
            capture_screen(serial, "15-mobile-hindi-ai-chat-copilot")
            page.evaluate("() => window.StockProofVoice.stopSpeaking()")
            page.locator("#ai-chat-dialog").get_by_role("button", name="Close").click()
            expect(page.locator("#ai-chat-dialog")).to_be_hidden()

            page.locator("#options-menu-btn").click()
            page.locator("#opt-reset-prefs").click()
            page.locator("#options-dialog").get_by_role("button", name="Close").click()
            assert page.evaluate("() => document.body.dataset.activeView") == "all"
            expect(page.locator("h1[data-i18n='hero_title']")).to_have_text("Stock reconciliation")
            print("[PASS] TC-12 Production App Shell: Mobile Nav, Scans & AI, Privacy & DPDP, 13-Language Voice & AI Chat Copilot")

            assert not js_errors, f"Uncaught JS page errors on Android WebView: {js_errors}"
            browser.close()

        # TC-11: Native Android Menu + Exports + Share/Delete dialog, unsafe URLs, offline recovery, rotation, resume & logcat
        tap_text(serial, "Menu")
        menu_xml = dump_ui_xml(serial)
        assert (
            "StockProof menu" in menu_xml
            and "Section: Scans and AI center" in menu_xml
            and "Section: History and RAG archive" in menu_xml
            and "Section: Privacy and DPDP center" in menu_xml
            and "AI Assistant (Voice and Chat)" in menu_xml
            and "Language (13 Indian languages)" in menu_xml
        ), "Native dark-cobalt Menu sheet did not open with History & RAG, AI Assistant & 13-language switcher"
        capture_screen(serial, "11-native-app-menu")
        tap_text(serial, "Section: Overview (All modules)")
        time.sleep(0.5)

        tap_text(serial, "Exports")
        exp_xml = dump_ui_xml(serial)
        assert "Saved exports" in exp_xml, "Exports dialog did not open"
        capture_screen(serial, "07-native-exports-dialog")
        # Tap evil.txt to open single-export Share / Delete action menu
        tap_text(serial, "evil.txt (4 bytes)")
        act_xml = dump_ui_xml(serial)
        assert "share file" in act_xml.lower() and "delete" in act_xml.lower(), "Single export Share/Delete menu did not open"
        tap_text(serial, "Delete")
        time.sleep(0.5)

        # Unsafe server URL rejection via intent
        for bad_url in ("javascript:alert(1)", "file:///etc/passwd", "http://example.com"):
            adb(serial, "shell", f"am start -n {ACTIVITY} --es server_url '{bad_url}'")
            time.sleep(0.5)
        assert f"Connected (127.0.0.1:{server_port})" in dump_ui_xml(serial), "App accepted an unsafe server URL!"

        # Offline recovery overlay
        adb(serial, "shell", "am", "start", "-n", ACTIVITY, "--es", "server_url", "http://127.0.0.1:1")
        time.sleep(2.0)
        off_xml = dump_ui_xml(serial)
        assert "StockProof engine unreachable" in off_xml and "Retry" in off_xml, "Offline overlay did not appear"
        capture_screen(serial, "08-offline-recovery-overlay")
        adb(serial, "shell", "am", "start", "-n", ACTIVITY, "--es", "server_url", base_url)
        time.sleep(2.0)
        assert f"Connected (127.0.0.1:{server_port})" in dump_ui_xml(serial), "App did not recover after restoring server URL"

        # Rotation + Home background -> Resume (verify onboarding stays completed & PID stays intact)
        adb(serial, "shell", "wm", "user-rotation", "lock", "1", check=False)
        time.sleep(0.8)
        adb(serial, "shell", "wm", "user-rotation", "free", check=False)
        time.sleep(0.6)
        adb(serial, "shell", "input", "keyevent", "KEYCODE_HOME")
        time.sleep(0.8)
        adb(serial, "shell", "am", "start", "-n", ACTIVITY)
        time.sleep(1.0)
        final_pid = wait_for_pid(serial)
        assert final_pid == pid, f"App crashed/restarted during rotation or resume ({pid} -> {final_pid})"
        assert "STEP 1 OF 4" not in dump_ui_xml(serial), "Onboarding reappeared after already completed!"

        # Logcat crash audit
        logs = adb(serial, "logcat", "-d", "-v", "brief").stdout
        crash_lines = [
            line for line in logs.splitlines()
            if ("FATAL EXCEPTION" in line or "AndroidRuntime" in line) and PKG in line
        ]
        assert not crash_lines, f"Crash detected in logcat: {crash_lines[:5]}"
        print("[PASS] TC-11 Native Exports Share/Delete, unsafe URLs, offline overlay, rotation, resume & zero logcat crashes")
        print(f"All 11 comprehensive on-device E2E suites passed on {model} (API {sdk}). Screenshots in {SCREENS}")
    finally:
        adb(serial, "forward", "--remove", f"tcp:{cdp_port}", check=False)
        adb(serial, "reverse", "--remove", f"tcp:{server_port}", check=False)
        adb(serial, "shell", "am", "start", "-n", ACTIVITY, "--es", "server_url", "http://127.0.0.1:8780", check=False)
        httpd.shutdown()
        server_thread.join(timeout=5)
        if db_path.exists():
            try:
                db_path.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    run_android_e2e()
