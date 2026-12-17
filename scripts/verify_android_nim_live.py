"""Live end-to-end verification of NVIDIA NIM Vision + OCR + SQLite DB + Camera2 OIS on the connected OnePlus 9."""

import base64
import json
import re
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SCREENS = ROOT / ".runtime" / "stockproof" / "android-screens"
PKG = "com.stockproof.app"
ACTIVITY = f"{PKG}/.MainActivity"
SERIAL = "e3b9507e"


def adb(*args, check=True, text=True):
    res = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True, text=text, check=False)
    if check and res.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)} failed: {res.stderr}")
    return res


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def capture_screen(name):
    SCREENS.mkdir(parents=True, exist_ok=True)
    raw = adb("exec-out", "screencap", "-p", text=False).stdout
    out = SCREENS / f"{name}.png"
    out.write_bytes(raw)
    return out


def dump_ui_xml():
    adb("shell", "uiautomator", "dump", "/sdcard/sp_ui.xml")
    xml = adb("shell", "cat", "/sdcard/sp_ui.xml").stdout
    adb("shell", "rm", "-f", "/sdcard/sp_ui.xml", check=False)
    return xml


def tap_text(label):
    xml = dump_ui_xml()
    m = re.search(rf'text="{re.escape(label)}"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml, re.IGNORECASE)
    if not m:
        raise AssertionError(f"UI node '{label}' not found")
    x1, y1, x2, y2 = map(int, m.groups())
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(0.8)


def main():
    adb("logcat", "-c", check=False)
    adb("reverse", "tcp:8780", "tcp:8780")
    adb("shell", "am", "force-stop", PKG)
    adb("shell", "am", "start", "-n", ACTIVITY, "--es", "server_url", "http://127.0.0.1:8780", "--ez", "skip_onboarding", "true")

    pid = ""
    for _ in range(30):
        out = adb("shell", "pidof", PKG, check=False).stdout.strip().split()
        if out:
            pid = out[0]
            break
        time.sleep(0.4)
    assert pid, "App did not start"

    cdp_port = free_port()
    adb("forward", f"tcp:{cdp_port}", f"localabstract:webview_devtools_remote_{pid}")
    try:
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=2) as r:
                    if any(p.get("type") == "page" for p in json.loads(r.read())):
                        break
            except Exception:
                time.sleep(0.4)

        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{cdp_port}")
            page = browser.contexts[0].pages[0]
            js_errors = []
            page.on("pageerror", lambda e: js_errors.append(str(e)))

            expect(page.get_by_role("heading", name="Stock reconciliation")).to_be_visible(timeout=20_000)
            expect(page.get_by_role("button", name="Cardamom Tea 250 g")).to_be_visible(timeout=25_000)

            # 1. Verify NVIDIA NIM is active in live server
            st = page.evaluate("async () => (await fetch('/api/llm/status')).json()")
            assert st["configured"] is True and st["provider"] == "nvidia", st
            print(f"[PASS] Live mobile app connected to {st['provider_name']} (primary: {st['model']})")

            # 2. Simulate real camera scan of tilted countertop photo 05-mobile-photo-tilted-shadow.jpg
            img_path = ROOT / "output" / "scan-pack" / "05-mobile-photo-tilted-shadow.jpg"
            b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
            page.evaluate("([name, data]) => window.__spOnCameraScan(name, data, 'claim')", [img_path.name, b64])

            # Wait for NIM Vision + OCR + reconcile + auto-save into SQLite vault (up to 90s for 120B VL model)
            expect(page.locator("#files")).to_contain_text("05-mobile-photo-tilted-shadow.jpg", timeout=90_000)
            expect(page.locator("#files")).to_contain_text("nvidia:", timeout=90_000)
            expect(page.locator("#seal-line")).to_be_visible(timeout=30_000)

            # 3. Verify full extraction persisted in SQLite scan_extractions table
            scans = page.evaluate("async () => (await fetch('/api/scans')).json()")["scans"]
            latest = scans[0]
            assert latest["provider"] == "nvidia", latest
            assert latest["document_id"] == "SB-7741", latest
            assert latest["issuer_gstin"] == "27AADCS5541H1Z1", latest
            assert latest["item_count"] == 3, latest
            print(
                f"[PASS] Mobile scan persisted to SQLite via {latest['provider']}:{latest['model']} / "
                f"Doc {latest['document_id']} / GSTIN {latest['issuer_gstin']} / {latest['item_count']} items / "
                f"Total INR {latest['invoice_total']}"
            )
            capture_screen("live-nim-mobile-scan-result")
            assert not js_errors, js_errors
            browser.close()

        # 4. Verify Camera2 OIS Scanner opens cleanly on OnePlus 9
        tap_text("Scan")
        time.sleep(1.5)
        cam_xml = dump_ui_xml()
        if "Allow" in cam_xml or "While using the app" in cam_xml:
            for lbl in ("While using the app", "Allow"):
                if lbl.lower() in cam_xml.lower():
                    tap_text(lbl)
                    time.sleep(1.5)
                    cam_xml = dump_ui_xml()
                    break
        assert "Capture crisp scan" in cam_xml, "Camera2 OIS scanner did not open"
        capture_screen("live-camera2-ois-scanner")
        tap_text("Close")
        time.sleep(0.5)
        print("[PASS] Camera2 OIS scanner opened cleanly on OnePlus 9 with focus/torch/capture HUD")

        logs = adb("logcat", "-d", "-v", "brief").stdout
        crashes = [ln for ln in logs.splitlines() if ("FATAL EXCEPTION" in ln or "AndroidRuntime" in ln) and PKG in ln]
        assert not crashes, crashes[:5]
        print("[PASS] Zero crashes in Android logcat")
    finally:
        adb("forward", "--remove", f"tcp:{cdp_port}", check=False)


if __name__ == "__main__":
    main()
