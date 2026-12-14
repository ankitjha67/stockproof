"""Regenerate the synthetic invoice PDF and photographed slip used in the demo."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright


OUT = Path(__file__).resolve().parents[1] / "stockproof" / "fixtures"

INVOICE = """<!doctype html><html lang="en"><meta charset="utf-8">
<style>body{font:15px Consolas,monospace;margin:42px;color:#192b42}h1{font:700 29px 'Segoe UI';margin:0 0 24px}pre{font:inherit;line-height:1.8}</style>
<h1>Purchase Invoice</h1><pre>Document ID: VG-2048
Issuer: Greenleaf Wholesale
Date: 2026-11-03

Product                          Qty      Unit       Units per pack
--------------------------------------------------------------------
Cardamom Tee 250g               10       cartons    12
Lemon Soap 100g                   5       cartons     6
--------------------------------------------------------------------
Notes: Synthetic sample for StockProof.</pre></html>"""

RETURN_TEXT = ["SUPPLIER RETURN", "Document ID: RET-982", "Issuer: Greenleaf Wholesale", "Date: 2026-11-15",
               "Product                       Qty   Unit      Units per pack",
               "Cardamom Tea 250g               2   cartons    12", "Notes: Physical goods collected."]


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_content(INVOICE)
        page.pdf(path=OUT / "supplier-invoice.pdf", format="A4", print_background=True)
        browser.close()

    picture = Image.new("RGB", (1260, 610), "#e7e3d9")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((28, 30, 1230, 580), fill="#fffcf0", outline="#9a9586", width=3)
    regular = ImageFont.truetype("consola.ttf", 31)
    title = ImageFont.truetype("consolab.ttf", 46)
    for i, line in enumerate(RETURN_TEXT):
        draw.text((65, 66 + i * 64), line, font=title if i == 0 else regular, fill="#202925")
    picture.save(OUT / "supplier-return.png")


if __name__ == "__main__":
    main()
