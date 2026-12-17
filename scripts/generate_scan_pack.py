"""Generate 10 realistic, distinct synthetic Indian vendor invoices (all shapes, sizes, layouts and formats)."""

import base64
import io
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "scan-pack"


def load_font(size, style="sans"):
    paths = {
        "sans": ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"],
        "sans_bold": ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"],
        "mono": ["C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/cour.ttf"],
        "mono_bold": ["C:/Windows/Fonts/consolab.ttf", "C:/Windows/Fonts/courbd.ttf"],
        "serif": ["C:/Windows/Fonts/georgia.ttf", "C:/Windows/Fonts/times.ttf"],
        "serif_bold": ["C:/Windows/Fonts/georgiab.ttf", "C:/Windows/Fonts/timesbd.ttf"],
        "hi": ["C:/Windows/Fonts/Nirmala.ttf", "C:/Windows/Fonts/mangal.ttf", "C:/Windows/Fonts/arial.ttf"],
        "hi_bold": ["C:/Windows/Fonts/NirmalaB.ttf", "C:/Windows/Fonts/Nirmala.ttf", "C:/Windows/Fonts/arialbd.ttf"],
    }
    for path in paths.get(style, paths["sans"]):
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def make_qr_image(payload_str, target_px=280):
    enc = cv2.QRCodeEncoder.create()
    raw = enc.encode(payload_str)
    if raw is None or raw.size == 0:
        raise RuntimeError("QRCodeEncoder returned empty matrix")
    padded = cv2.copyMakeBorder(raw, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
    scale = max(4, target_px // padded.shape[0])
    qr = cv2.resize(padded, (padded.shape[1] * scale, padded.shape[0] * scale), interpolation=cv2.INTER_NEAREST)
    return Image.fromarray(qr).convert("RGB")


def make_einvoice_jwt(doc_no, doc_dt, seller_gstin, item_cnt, tot_val):
    header = base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode()).rstrip(b"=").decode()
    inner = json.dumps({
        "SellerGstin": seller_gstin,
        "BuyerGstin": "27AABCV4321K1Z9",
        "DocNo": doc_no,
        "DocTyp": "INV",
        "DocDt": doc_dt,
        "TotInvVal": tot_val,
        "ItemCnt": item_cnt,
        "MainHsnCode": "0902",
        "Irn": "a" * 64,
        "IrnDt": "2026-11-09 10:15:00",
    }, separators=(",", ":"))
    body = base64.urlsafe_b64encode(json.dumps({"data": inner}, separators=(",", ":")).encode()).rstrip(b"=").decode()
    sig = base64.urlsafe_b64encode(b"synthetic-demo-signature-bytes-0001").rstrip(b"=").decode()
    return f"{header}.{body}.{sig}"


def draw_stamp(base_img, text_top, text_bottom, center, color=(28, 78, 168), angle=-12):
    stamp = Image.new("RGBA", (320, 150), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    sd.rounded_rectangle([8, 8, 312, 142], radius=16, outline=(*color, 185), width=5)
    sd.rounded_rectangle([16, 16, 304, 134], radius=12, outline=(*color, 150), width=2)
    f1 = load_font(22, "sans_bold")
    f2 = load_font(17, "mono_bold")
    sd.text((160, 52), text_top, fill=(*color, 195), font=f1, anchor="mm")
    sd.text((160, 96), text_bottom, fill=(*color, 180), font=f2, anchor="mm")
    rot = stamp.rotate(angle, resample=Image.BICUBIC, expand=True)
    x = int(center[0] - rot.width / 2)
    y = int(center[1] - rot.height / 2)
    base_img.paste(rot, (x, y), rot)


def draw_table_grid(draw, x, y, col_widths, headers, rows, header_bg, header_fg, row_alt_bg, font_h, font_r, row_h=54):
    total_w = sum(col_widths)
    # Header
    draw.rectangle([x, y, x + total_w, y + row_h], fill=header_bg, outline=(120, 130, 145), width=1)
    cx = x
    for w, h_text in zip(col_widths, headers):
        draw.text((cx + 12, y + 14), h_text, fill=header_fg, font=font_h)
        cx += w
    y += row_h
    # Rows
    for idx, row in enumerate(rows):
        bg = row_alt_bg if idx % 2 == 1 else (255, 255, 255)
        draw.rectangle([x, y, x + total_w, y + row_h], fill=bg, outline=(195, 202, 212), width=1)
        cx = x
        for w, val in zip(col_widths, row):
            draw.text((cx + 12, y + 14), val, fill=(24, 30, 42), font=font_r)
            cx += w
        y += row_h
    # Vertical dividers
    cx = x
    top_y = y - row_h * (len(rows) + 1)
    for w in col_widths[:-1]:
        cx += w
        draw.line([(cx, top_y), (cx, y)], fill=(195, 202, 212), width=1)
    return y


def gen_01_a4_gst_wholesale():
    img = Image.new("RGB", (1240, 1754), (255, 255, 255))
    d = ImageDraw.Draw(img)
    navy = (20, 42, 82)
    accent = (37, 99, 235)
    # Outer A4 print frame
    d.rectangle([42, 42, 1198, 1712], outline=navy, width=3)
    # Top brand header banner
    d.rectangle([42, 42, 1198, 210], fill=navy)
    d.rounded_rectangle([72, 72, 152, 152], radius=12, fill=accent)
    d.text((112, 112), "GL", fill=(255, 255, 255), font=load_font(34, "sans_bold"), anchor="mm")
    d.text((178, 70), "GREENLEAF WHOLESALE DISTRIBUTORS PVT. LTD.", fill=(255, 255, 255), font=load_font(30, "sans_bold"))
    d.text((178, 114), "Plot 14, Market Yard, Gultekdi, Pune - 411037, Maharashtra", fill=(203, 213, 225), font=load_font(19, "sans"))
    d.text((178, 144), "GSTIN: 27AABCG1234F1Z5  |  FSSAI: 11524034000918  |  State: Maharashtra (27)", fill=(191, 219, 254), font=load_font(18, "mono"))
    d.text((1165, 175), "TAX INVOICE (ORIGINAL FOR RECIPIENT)", fill=(255, 255, 255), font=load_font(17, "sans_bold"), anchor="rm")

    # Metadata two-column box
    d.rectangle([68, 234, 620, 412], fill=(248, 250, 252), outline=(195, 205, 220), width=1)
    d.rectangle([636, 234, 1172, 412], fill=(248, 250, 252), outline=(195, 205, 220), width=1)
    f_lbl = load_font(18, "sans_bold")
    f_val = load_font(20, "sans")
    d.text((86, 248), "BILLED TO", fill=navy, font=f_lbl)
    d.text((86, 280), "Verma General Store", fill=(15, 23, 42), font=load_font(22, "sans_bold"))
    d.text((86, 314), "Shop 7, Laxmi Road, Pune - 411030", fill=(51, 65, 85), font=f_val)
    d.text((86, 346), "Buyer GSTIN: 27AABCV4321K1Z9", fill=(51, 65, 85), font=load_font(18, "mono"))
    d.text((86, 376), "Place of Supply: Maharashtra (27)", fill=(51, 65, 85), font=load_font(18, "sans"))

    d.text((656, 248), "INVOICE DETAILS", fill=navy, font=f_lbl)
    d.text((656, 282), "Document ID: GL-2026-881", fill=(15, 23, 42), font=load_font(21, "mono_bold"))
    d.text((656, 316), "Issuer: Greenleaf Wholesale", fill=(15, 23, 42), font=f_val)
    d.text((656, 348), "Date: 08/11/2026", fill=(15, 23, 42), font=load_font(21, "mono_bold"))
    d.text((656, 380), "Dispatch: MH-12-TR-4402 / Credit 15 Days", fill=(71, 85, 105), font=load_font(17, "sans"))

    # Clean OCR-friendly item table with HSN, pack factor, and rate
    y = 445
    headers = ["S.No", "Product", "HSN", "Qty", "Unit", "Units per pack", "Rate", "Amount"]
    widths = [64, 326, 92, 74, 118, 168, 126, 136]
    rows = [
        ["1", "Cardamom Tea 250g", "0902", "6", "cartons", "12", "Rs. 125", "9,000.00"],
        ["2", "Lemon Soap 100g", "3401", "5", "boxes", "10", "Rs. 32", "1,600.00"],
        ["3", "Mustard Oil 1L", "1514", "18", "bottles", "1", "Rs. 170", "3,060.00"],
        ["4", "Basmati Rice 1kg", "1006", "24", "bags", "1", "Rs. 115", "2,760.00"],
    ]
    y = draw_table_grid(d, 68, y, widths, headers, rows, navy, (255, 255, 255), (244, 247, 252),
                        load_font(19, "sans_bold"), load_font(20, "mono"), row_h=62)

    # Tax summary & bank details
    y += 38
    d.rectangle([68, y, 680, y + 230], fill=(248, 250, 252), outline=(195, 205, 220), width=1)
    d.text((88, y + 16), "BANK & REMITTANCE DETAILS", fill=navy, font=f_lbl)
    d.text((88, y + 50), "Bank: State Bank of India, Market Yard Branch", fill=(51, 65, 85), font=load_font(18, "sans"))
    d.text((88, y + 82), "A/c No: 309812345678  |  IFSC: SBIN0004120", fill=(51, 65, 85), font=load_font(18, "mono"))
    d.text((88, y + 118), "Amount in Words:", fill=navy, font=load_font(17, "sans_bold"))
    d.text((88, y + 148), "Rupees Seventeen Thousand Two Hundred Forty One Only", fill=(30, 41, 59), font=load_font(18, "sans"))
    d.text((88, y + 190), "Terms: Goods once sold will be taken back only on physical return challan.", fill=(100, 116, 139), font=load_font(15, "sans"))

    d.rectangle([700, y, 1172, y + 230], fill=(248, 250, 252), outline=(195, 205, 220), width=1)
    d.text((720, y + 22), "Taxable Value:", fill=(51, 65, 85), font=f_val)
    d.text((1150, y + 22), "INR 16,420.00", fill=(15, 23, 42), font=load_font(20, "mono"), anchor="ra")
    d.text((720, y + 62), "CGST @ 2.5%:", fill=(51, 65, 85), font=f_val)
    d.text((1150, y + 62), "INR 410.50", fill=(15, 23, 42), font=load_font(20, "mono"), anchor="ra")
    d.text((720, y + 102), "SGST @ 2.5%:", fill=(51, 65, 85), font=f_val)
    d.text((1150, y + 102), "INR 410.50", fill=(15, 23, 42), font=load_font(20, "mono"), anchor="ra")
    d.line([(720, y + 148), (1150, y + 148)], fill=navy, width=2)
    d.text((720, y + 168), "GRAND TOTAL:", fill=navy, font=load_font(22, "sans_bold"))
    d.text((1150, y + 168), "INR 17,241.00", fill=navy, font=load_font(23, "mono_bold"), anchor="ra")

    # Signature & rubber stamp
    sig_y = y + 320
    d.line([(820, sig_y + 90), (1150, sig_y + 90)], fill=(71, 85, 105), width=2)
    d.text((985, sig_y + 106), "For Greenleaf Wholesale Distributors", fill=navy, font=load_font(17, "sans_bold"), anchor="mt")
    d.text((985, sig_y + 132), "Authorised Signatory", fill=(100, 116, 139), font=load_font(16, "sans"), anchor="mt")
    draw_stamp(img, "GREENLEAF FMCG", "DISPATCHED 08-11-26", (610, sig_y + 60), color=(25, 80, 175), angle=-11)

    d.text((620, 1676), "This is a computer-generated synthetic GST tax invoice for StockProof demonstration.", fill=(100, 116, 139), font=load_font(16, "sans"), anchor="mm")
    path = OUT / "01-a4-gst-wholesale-invoice.png"
    img.save(path)
    return path, "Greenleaf Wholesale Pvt Ltd - Corporate A4 GST Tax Invoice (1240x1754 PNG)"


def gen_02_landscape_distributor():
    img = Image.new("RGB", (1600, 940), (250, 253, 251))
    d = ImageDraw.Draw(img)
    green = (12, 92, 62)
    light_g = (232, 246, 239)
    d.rectangle([32, 32, 1568, 908], outline=green, width=4)
    d.rectangle([32, 32, 1568, 152], fill=green)
    d.ellipse([60, 52, 140, 132], fill=(255, 255, 255))
    d.text((100, 92), "KA", fill=green, font=load_font(34, "serif_bold"), anchor="mm")
    d.text((164, 52), "KAVERI AGRO & FMCG AGENCIES", fill=(255, 255, 255), font=load_font(32, "serif_bold"))
    d.text((164, 98), "Gala 22, APMC Wholesale Market, Nashik - 422003  |  GSTIN: 27AABCK5678L1Z2", fill=(209, 250, 229), font=load_font(19, "sans"))
    d.text((1535, 92), "WHOLESALE TAX INVOICE", fill=(255, 255, 255), font=load_font(22, "sans_bold"), anchor="rm")

    # Meta strip
    d.rectangle([58, 174, 1542, 272], fill=light_g, outline=(167, 215, 190), width=1)
    d.text((80, 190), "Document ID: KD-9012", fill=(15, 23, 42), font=load_font(22, "mono_bold"))
    d.text((480, 190), "Issuer: Kaveri Distributors", fill=(15, 23, 42), font=load_font(21, "sans_bold"))
    d.text((1040, 190), "Date: 10/11/2026", fill=(15, 23, 42), font=load_font(22, "mono_bold"))
    d.text((80, 230), "Buyer: Verma General Store (27AABCV4321K1Z9)  |  Route: Nashik-Pune Express  |  Matches GSTR-2B KD-9012", fill=(45, 70, 58), font=load_font(18, "sans"))

    headers = ["S.No", "Product", "HSN", "Qty", "Unit", "Units per pack", "Rate", "Taxable Amt"]
    widths = [70, 440, 110, 90, 140, 210, 190, 234]
    rows = [
        ["1", "Cardamom Tea 250g", "0902", "4", "cartons", "12", "Rs. 125", "6,000.00"],
        ["2", "Glucose Biscuits 200g", "1905", "6", "boxes", "10", "Rs. 24", "1,440.00"],
        ["3", "Lemon Soap 100g", "3401", "40", "packs", "1", "Rs. 32", "1,280.00"],
        ["4", "Small Coconut Broom", "9603", "12", "pieces", "1", "Rs. 65", "780.00"],
    ]
    y = draw_table_grid(d, 58, 298, widths, headers, rows, green, (255, 255, 255), (242, 250, 246),
                        load_font(20, "sans_bold"), load_font(21, "mono"), row_h=66)

    d.rectangle([58, y + 26, 980, y + 170], fill=(248, 250, 252), outline=(185, 200, 192), width=1)
    d.text((78, y + 42), "Declaration: We declare that this invoice shows the actual price of goods described", fill=(51, 65, 85), font=load_font(18, "sans"))
    d.text((78, y + 72), "and that all particulars are true and correct. Subject to Nashik jurisdiction.", fill=(51, 65, 85), font=load_font(18, "sans"))
    d.text((78, y + 118), "Receiver Signature: ______________________    Checked By: R. Deshmukh", fill=(30, 41, 59), font=load_font(19, "sans_bold"))

    d.rectangle([1008, y + 26, 1542, y + 170], fill=light_g, outline=green, width=2)
    d.text((1030, y + 42), "Sub Total:  INR 9,500.00", fill=(30, 41, 59), font=load_font(20, "mono"))
    d.text((1030, y + 78), "GST (5%):   INR 475.00", fill=(30, 41, 59), font=load_font(20, "mono"))
    d.text((1030, y + 120), "NET PAYABLE: INR 9,975.00", fill=green, font=load_font(24, "mono_bold"))
    draw_stamp(img, "KAVERI AGENCIES", "VERIFIED STOCK", (820, y + 95), color=(12, 115, 72), angle=-9)

    path = OUT / "02-landscape-distributor-bill.png"
    img.save(path)
    return path, "Kaveri Agro & FMCG Agencies - Wide Landscape Distributor Bill (1600x940 PNG, matches GSTR-2B KD-9012)"


def gen_03_narrow_thermal_receipt():
    w, h = 620, 1380
    img = Image.new("RGB", (w, h), (235, 236, 238))
    # Paper grain on thermal roll
    arr = np.full((h, w, 3), 245, dtype=np.int16)
    rng = np.random.default_rng(77)
    arr += rng.integers(-5, 6, size=arr.shape, dtype=np.int16)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    # Jagged tear edges top and bottom
    tooth = 20
    for x in range(0, w, tooth):
        d.polygon([(x, 0), (x + tooth // 2, 16), (x + tooth, 0)], fill=(45, 50, 60))
        d.polygon([(x, h), (x + tooth // 2, h - 16), (x + tooth, h)], fill=(45, 50, 60))

    f_big = load_font(26, "mono_bold")
    f_b = load_font(20, "mono_bold")
    f_m = load_font(19, "mono")
    ink = (28, 30, 34)
    y = 44
    d.text((w // 2, y), "METRO CASH & CARRY", fill=ink, font=f_big, anchor="mt")
    y += 38
    d.text((w // 2, y), "WHOLESALE DEPOT - THANE WEST", fill=ink, font=f_m, anchor="mt")
    y += 28
    d.text((w // 2, y), "GSTIN: 27AABCM9090D1Z8", fill=ink, font=f_m, anchor="mt")
    y += 34
    d.text((34, y), "========================================", fill=ink, font=f_m)
    y += 34
    for ln in [
        "PURCHASE CASH MEMO (TAX INVOICE)",
        "Issuer: Metro Wholesale Depot",
        "Document ID: MC-4419",
        "Date: 11/11/2026   Time: 11:42 IST",
        "Member: Verma General Store (#8821)",
        "----------------------------------------",
        "Product               Qty   Unit   Rate",
        "----------------------------------------",
        "Cardamom Tea 250g      15   pkts   125",
        "Lemon Soap 100g        20   pkts    32",
        "Mustard Oil 1L          8   btls   170",
        "Basmati Rice 1kg       10   bags   115",
        "----------------------------------------",
        "TOTAL ITEMS : 4       TOTAL QTY : 53",
        "SUBTOTAL               INR   5,025.00",
        "CGST 2.5% + SGST 2.5%  INR     251.25",
        "========================================",
        "NET AMOUNT PAID        INR   5,276.25",
        "MODE: UPI / CORPORATE CARD",
        "========================================",
    ]:
        font_use = f_b if ("NET AMOUNT" in ln or "Document ID" in ln or "PURCHASE" in ln) else f_m
        d.text((34, y), ln, fill=ink, font=font_use)
        y += 42

    # Simulated thermal barcode at bottom
    y += 18
    bx = 90
    for i in range(52):
        bw = 3 if (i * 7 + 3) % 4 else 6
        if i % 2 == 0:
            d.rectangle([bx, y, bx + bw, y + 72], fill=ink)
        bx += bw + 4
    d.text((w // 2, y + 86), "* MC-4419-20261111-THANE *", fill=ink, font=f_m, anchor="mt")
    d.text((w // 2, y + 122), "*** THANK YOU - CUSTOMER COPY ***", fill=ink, font=f_b, anchor="mt")

    path = OUT / "03-narrow-thermal-pos-slip.png"
    img.save(path)
    return path, "Metro Cash & Carry - 80mm Thermal POS Receipt (620x1380 PNG, jagged edges + barcode + pkts/btls)"


def gen_04_einvoice_qr():
    img = Image.new("RGB", (1200, 1640), (255, 255, 255))
    d = ImageDraw.Draw(img)
    slate = (15, 23, 42)
    indigo = (49, 46, 129)
    d.rectangle([38, 38, 1162, 1602], outline=slate, width=3)
    d.rectangle([38, 38, 1162, 130], fill=slate)
    d.text((68, 66), "e-INVOICE  /  TAX INVOICE (FORM GST INV-01)", fill=(255, 255, 255), font=load_font(28, "sans_bold"))
    d.text((1134, 82), "NIC IRP SCHEMA v1.1", fill=(165, 180, 252), font=load_font(17, "mono"), anchor="rm")

    # Left: Seller & IRN details; Right: real scannable IRP QR code
    jwt_token = make_einvoice_jwt("EINV-2026-309", "09/11/2026", "27AABCS8821M1Z4", 2, 11880.0)
    qr_img = make_qr_image(jwt_token, target_px=310)
    d.rectangle([800, 152, 1138, 512], fill=(255, 255, 255), outline=(148, 163, 184), width=2)
    img.paste(qr_img, (814, 164))
    d.text((969, 488), "Signed IRP QR Code", fill=indigo, font=load_font(16, "sans_bold"), anchor="mm")

    d.rectangle([64, 152, 778, 512], fill=(248, 250, 252), outline=(203, 213, 225), width=1)
    y = 168
    for text, fnt, col in [
        ("SAHYADRI CONSUMER PRODUCTS LLP", load_font(24, "sans_bold"), slate),
        ("Unit 9, MIDC Industrial Area, Navi Mumbai - 400705", load_font(18, "sans"), (51, 65, 85)),
        ("Issuer: Sahyadri Consumer Products", load_font(20, "sans_bold"), slate),
        ("GSTIN: 27AABCS8821M1Z4  |  PAN: AABCS8821M", load_font(18, "mono"), indigo),
        ("Document ID: EINV-2026-309", load_font(21, "mono_bold"), slate),
        ("Date: 09/11/2026", load_font(21, "mono_bold"), slate),
        ("Ack No: 112619842031944  |  Ack Dt: 09-11-2026 10:15", load_font(17, "mono"), (71, 85, 105)),
        ("IRN: aaaaaaaaaaaaaaaa...aaaaaaaaaaaaaaaa (64-hex)", load_font(16, "mono"), (71, 85, 105)),
    ]:
        d.text((84, y), text, fill=col, font=fnt)
        y += 40

    # Buyer strip
    d.rectangle([64, 534, 1138, 622], fill=(238, 242, 255), outline=(165, 180, 252), width=1)
    d.text((84, 548), "Buyer: Verma General Store  |  Buyer GSTIN: 27AABCV4321K1Z9  |  State: Maharashtra (27)", fill=slate, font=load_font(19, "sans_bold"))
    d.text((84, 582), "Supply Type: B2B Regular  |  Reverse Charge: No  |  Item Count: 2", fill=(55, 65, 81), font=load_font(18, "sans"))

    headers = ["S.No", "Product", "HSN", "Qty", "Unit", "Units per pack", "Rate", "Total"]
    widths = [64, 330, 92, 74, 120, 168, 116, 110]
    rows = [
        ["1", "Cardamom Tea 250g", "0902", "5", "cartons", "12", "Rs. 125", "7,500.00"],
        ["2", "Mustard Oil 1L", "1514", "24", "bottles", "1", "Rs. 170", "4,080.00"],
    ]
    y = draw_table_grid(d, 64, 650, widths, headers, rows, indigo, (255, 255, 255), (245, 247, 255),
                        load_font(19, "sans_bold"), load_font(20, "mono"), row_h=64)

    y += 40
    d.rectangle([64, y, 1138, y + 170], fill=(248, 250, 252), outline=(203, 213, 225), width=1)
    d.text((88, y + 24), "Taxable Value: INR 11,580.00   |   IGST/CGST+SGST: INR 300.00", fill=(51, 65, 85), font=load_font(20, "mono"))
    d.text((88, y + 66), "Total Invoice Value: INR 11,880.00", fill=slate, font=load_font(24, "mono_bold"))
    d.text((88, y + 116), "QR Payload Cross-Check: DocNo=EINV-2026-309, DocDt=09/11/2026, ItemCnt=2", fill=indigo, font=load_font(18, "mono"))

    draw_stamp(img, "SAHYADRI LLP", "E-INVOICE ISSUED", (940, y + 290), color=(49, 46, 129), angle=-8)
    d.text((600, 1565), "Digitally generated GST e-Invoice (Synthetic demo for StockProof QR verification)", fill=(100, 116, 139), font=load_font(16, "sans"), anchor="mm")

    path = OUT / "04-einvoice-qr-tax-invoice.png"
    img.save(path)
    return path, "Sahyadri Consumer Products LLP - Official GST e-Invoice with Scannable IRP QR (1200x1640 PNG)"


def gen_05_mobile_photo_tilted_shadow():
    # Wooden shop counter background + slightly tilted warm-paper printed bill + red PAID stamp
    paper = Image.new("RGB", (1060, 1340), (250, 246, 236))
    d = ImageDraw.Draw(paper)
    maroon = (128, 28, 36)
    d.rectangle([28, 28, 1032, 1312], outline=maroon, width=4)
    d.rectangle([36, 36, 1024, 1304], outline=(185, 150, 145), width=1)
    d.text((530, 62), "SHREE BALAJI KIRANA & GENERAL TRADERS", fill=maroon, font=load_font(30, "serif_bold"), anchor="mt")
    d.text((530, 104), "Wholesale Grain, Tea & Provision Merchants - Itwari Bazaar, Nagpur", fill=(72, 58, 52), font=load_font(18, "serif"), anchor="mt")
    d.text((530, 132), "Phone: 0712-2760000  |  GSTIN: 27AADCS5541H1Z1  |  CASH / CREDIT MEMO", fill=(90, 74, 68), font=load_font(17, "sans"), anchor="mt")
    d.line([(56, 170), (1004, 170)], fill=maroon, width=3)

    d.text((68, 192), "Document ID: SB-7741", fill=(30, 26, 24), font=load_font(22, "mono_bold"))
    d.text((680, 192), "Date: 12/11/2026", fill=(30, 26, 24), font=load_font(22, "mono_bold"))
    d.text((68, 232), "Issuer: Shree Balaji Traders", fill=(30, 26, 24), font=load_font(21, "sans_bold"))
    d.text((68, 268), "M/s: Verma General Store", fill=(55, 48, 44), font=load_font(20, "sans"))

    headers = ["Product", "Qty", "Unit", "Units per pack", "Rate"]
    widths = [410, 95, 140, 190, 110]
    rows = [
        ["Cardamom Tea 250g", "3", "cartons", "12", "Rs. 125"],
        ["Lemon Soap 100g", "25", "packs", "1", "Rs. 32"],
        ["Glucose Biscuits 200g", "4", "boxes", "10", "Rs. 24"],
    ]
    y = draw_table_grid(d, 60, 320, widths, headers, rows, maroon, (255, 255, 255), (252, 246, 240),
                        load_font(20, "sans_bold"), load_font(21, "mono"), row_h=68)

    d.text((68, y + 40), "Total Payable: INR 6,260.00 (Inclusive of GST)", fill=maroon, font=load_font(24, "sans_bold"))
    d.text((68, y + 88), "E. & O.E.  Goods delivered at counter in good condition.", fill=(85, 72, 65), font=load_font(18, "serif"))
    d.line([(680, y + 230), (980, y + 230)], fill=(60, 50, 45), width=2)
    d.text((830, y + 244), "For Shree Balaji Traders", fill=maroon, font=load_font(18, "serif_bold"), anchor="mt")
    draw_stamp(paper, "PAID / CASH", "SHREE BALAJI", (290, y + 220), color=(180, 32, 32), angle=-14)

    # Place tilted on a warm wooden countertop with realistic shadow gradient
    canvas = Image.new("RGB", (1220, 1500), (146, 118, 92))
    # Subtle wood grain streaks
    carr = np.array(canvas, dtype=np.int16)
    rng = np.random.default_rng(19)
    streaks = rng.integers(-8, 9, size=(1500, 1, 1), dtype=np.int16)
    carr = np.clip(carr + streaks, 0, 255).astype(np.uint8)
    canvas = Image.fromarray(carr)
    rot_paper = paper.convert("RGBA").rotate(2.1, resample=Image.BICUBIC, expand=True)
    px = (1220 - rot_paper.width) // 2
    py = (1500 - rot_paper.height) // 2
    canvas.paste(rot_paper, (px, py), rot_paper)

    # Soft directional lamp shadow across bottom-right
    arr = np.array(canvas, dtype=np.float32)
    h, w, _ = arr.shape
    yy, xx = np.mgrid[0:h, 0:w]
    light = 1.0 - 0.18 * (((xx - w * 0.3) / w) ** 2 + ((yy - h * 0.25) / h) ** 2)
    final = Image.fromarray(np.clip(arr * light[..., None], 0, 255).astype(np.uint8))
    final = final.filter(ImageFilter.GaussianBlur(radius=0.45))

    path = OUT / "05-mobile-photo-tilted-shadow.jpg"
    final.save(path, format="JPEG", quality=80)
    return path, "Shree Balaji Traders - Tilted Countertop Camera Photo with Red PAID Stamp (1220x1500 JPEG)"


def gen_06_compact_return_challan():
    # Authentic Indian pink duplicate carbon-copy supplier return challan with perforated stub
    img = Image.new("RGB", (1220, 740), (253, 236, 236))
    d = ImageDraw.Draw(img)
    crimson = (145, 32, 42)
    # Left perforated tear stub
    d.rectangle([0, 0, 56, 740], fill=(246, 218, 218))
    for py in range(18, 740, 28):
        d.ellipse([48, py, 64, py + 12], fill=(220, 195, 195))
    d.rectangle([78, 32, 1184, 708], outline=crimson, width=3)
    d.rectangle([78, 32, 1184, 116], fill=crimson)
    d.text((106, 56), "SUPPLIER RETURN CHALLAN - DUPLICATE COPY (PINK)", fill=(255, 255, 255), font=load_font(27, "sans_bold"))
    d.text((1156, 74), "PHYSICAL GOODS RETURN", fill=(254, 202, 202), font=load_font(17, "mono_bold"), anchor="rm")

    d.text((106, 138), "Document ID: RET-504", fill=(30, 20, 20), font=load_font(22, "mono_bold"))
    d.text((480, 138), "Issuer: Greenleaf Wholesale", fill=(30, 20, 20), font=load_font(21, "sans_bold"))
    d.text((920, 138), "Date: 14/11/2026", fill=(30, 20, 20), font=load_font(22, "mono_bold"))
    d.text((106, 178), "Returned By: Verma General Store  |  Van No: MH-12-GQ-8814  |  Reason: Transit Water Damage", fill=(90, 45, 48), font=load_font(18, "sans"))

    headers = ["S.No", "Product", "Qty", "Unit", "Units per pack", "Condition"]
    widths = [70, 390, 86, 136, 186, 192]
    rows = [
        ["1", "Cardamom Tea 250g", "1", "cartons", "12", "Outer box wet"],
        ["2", "Lemon Soap 100g", "2", "boxes", "10", "Seals crushed"],
    ]
    y = draw_table_grid(d, 102, 224, widths, headers, rows, crimson, (255, 255, 255), (255, 245, 245),
                        load_font(19, "sans_bold"), load_font(20, "mono"), row_h=62)

    d.text((106, y + 36), "Notes: Physical goods collected by supplier delivery executive for replacement / credit.", fill=(60, 30, 32), font=load_font(19, "sans"))
    d.line([(106, 650), (420, 650)], fill=crimson, width=2)
    d.text((106, 660), "Store Owner Signature", fill=crimson, font=load_font(17, "sans_bold"))
    d.line([(820, 650), (1140, 650)], fill=crimson, width=2)
    d.text((820, 660), "Driver / Supplier Receiver", fill=crimson, font=load_font(17, "sans_bold"))
    draw_stamp(img, "GOODS COLLECTED", "RET-504 VERIFIED", (630, 620), color=(155, 30, 40), angle=-7)

    path = OUT / "06-compact-challan-return-slip.png"
    img.save(path)
    return path, "Greenleaf Wholesale - Pink Carbon-Copy Physical Return Challan (1220x740 PNG)"


def gen_07_bilingual_hindi_bill():
    img = Image.new("RGB", (1180, 1440), (255, 252, 245))
    d = ImageDraw.Draw(img)
    saffron = (180, 83, 9)
    deep_o = (124, 45, 18)
    d.rectangle([38, 38, 1142, 1402], outline=saffron, width=4)
    d.rectangle([48, 48, 1132, 1392], outline=(251, 191, 36), width=2)
    d.text((590, 66), "|| श्री गणेशाय नमः ||", fill=saffron, font=load_font(22, "hi_bold"), anchor="mt")
    d.text((590, 106), "नवरंग किराना थोक भंडार", fill=deep_o, font=load_font(38, "hi_bold"), anchor="mt")
    d.text((590, 158), "NAVRANG KIRANA WHOLESALE - SIYAGANJ MANDI, INDORE (M.P.)", fill=(78, 52, 34), font=load_font(20, "sans_bold"), anchor="mt")
    d.text((590, 192), "GSTIN: 23AABCN7721Q1Z6  |  थोक खरीद बिल / WHOLESALE PURCHASE INVOICE", fill=(100, 64, 38), font=load_font(18, "hi"), anchor="mt")
    d.line([(68, 232), (1112, 232)], fill=saffron, width=3)

    d.text((76, 252), "Issuer: Navrang Kirana Wholesale", fill=(28, 25, 23), font=load_font(21, "sans_bold"))
    d.text((76, 290), "Document ID: NK-2026-118", fill=(28, 25, 23), font=load_font(22, "mono_bold"))
    d.text((760, 290), "Date: 13.11.2026", fill=(28, 25, 23), font=load_font(22, "mono_bold"))
    d.text((76, 330), "खरीदार / Buyer: वर्मा जनरल स्टोर (Verma General Store)", fill=(68, 64, 60), font=load_font(20, "hi"))

    headers = ["S.No", "Product", "Qty", "Unit", "Units per pack", "Rate"]
    widths = [72, 430, 94, 118, 186, 136]
    rows = [
        ["1", "Cardamom Tea 250g", "2", "ctns", "12", "Rs. 125"],
        ["2", "Lemon Soap 100g", "30", "pkts", "1", "Rs. 32"],
        ["3", "Mustard Oil 1L", "12", "btls", "1", "Rs. 170"],
        ["4", "Small Coconut Broom", "6", "nos", "1", "Rs. 65"],
    ]
    y = draw_table_grid(d, 72, 382, widths, headers, rows, saffron, (255, 255, 255), (255, 247, 237),
                        load_font(20, "sans_bold"), load_font(21, "mono"), row_h=66)

    d.rectangle([72, y + 34, 1108, y + 170], fill=(255, 247, 237), outline=(245, 158, 11), width=2)
    d.text((94, y + 52), "कुल देय राशि / Total Invoice Value:  INR 6,390.00", fill=deep_o, font=load_font(24, "hi_bold"))
    d.text((94, y + 102), "नोट: सभी सामान भौतिक रूप से प्राप्त हुए। भूल-चूक लेनी-देनी (E. & O.E.)", fill=(87, 62, 42), font=load_font(20, "hi"))
    draw_stamp(img, "NAVRANG MANDI", "INDORE WHOLESALE", (860, y + 290), color=(180, 83, 9), angle=-10)

    path = OUT / "07-hindi-devanagari-bill.png"
    img.save(path)
    return path, "Navrang Kirana Wholesale (Indore) - Saffron Bilingual Hindi/English Mandi Bill (1180x1440 PNG)"


def gen_08_multipage_pdf():
    def make_text_pdf_page(lines):
        escaped = [ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for ln in lines]
        cmds = ["BT", "/F1 11 Tf", "48 770 Td", "18 TL"]
        for i, ln in enumerate(escaped):
            cmds.append(f"({ln}) Tj" if i == 0 else f"T* ({ln}) Tj")
        cmds.append("ET")
        stream = "\n".join(cmds).encode("latin-1")
        objs = [
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
            b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Courier >> endobj\n",
            f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        ]
        out = bytearray(b"%PDF-1.4\n")
        offsets = []
        for obj in objs:
            offsets.append(len(out))
            out.extend(obj)
        xref = len(out)
        out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
        for off in offsets:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
        return bytes(out)

    p1 = make_text_pdf_page([
        "==============================================================",
        "           DECCAN WHOLESALE MART PVT. LTD. (HYDERABAD)        ",
        "      GSTIN: 36AABCD4410P1Z2  |  TAX INVOICE (PAGE 1 OF 2)    ",
        "==============================================================",
        "Document ID: DW-2026-550",
        "Issuer: Deccan Wholesale Mart",
        "Date: 06-Nov-2026",
        "Buyer: Verma General Store (27AABCV4321K1Z9)",
        "Page 1 of 2",
        "--------------------------------------------------------------",
        "Product | Qty | Unit | Units per pack | Rate",
        "--------------------------------------------------------------",
        "Cardamom Tea 250g | 8 | cartons | 12 | Rs. 125",
        "Lemon Soap 100g | 40 | packs | 1 | Rs. 32",
        "--------------------------------------------------------------",
        "Continued on page 2",
    ])
    p2 = make_text_pdf_page([
        "==============================================================",
        "           DECCAN WHOLESALE MART PVT. LTD. (CONTINUED)        ",
        "==============================================================",
        "Page 2 of 2",
        "--------------------------------------------------------------",
        "Mustard Oil 1L | 16 | bottles | 1 | Rs. 170",
        "Basmati Rice 1kg | 20 | bags | 1 | Rs. 115",
        "--------------------------------------------------------------",
        "Taxable Value: INR 18,300.00  |  IGST 5%: INR 915.00",
        "Grand Total:   INR 19,215.00  (Synthetic 2-page PDF invoice)",
    ])
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(p1)))
    writer.append(PdfReader(io.BytesIO(p2)))
    path = OUT / "08-multipage-text-invoice.pdf"
    with path.open("wb") as f:
        writer.write(f)
    return path, "Deccan Wholesale Mart (Hyderabad) - 2-Page Corporate Text PDF Invoice"


def gen_09_tally_csv():
    content = (
        "Voucher No,Party Name,Voucher Date,Particulars,Billed Qty,UOM,Pack Size,Rate\n"
        "TALLY-INV-612,Sunrise FMCG Agencies,07/11/2026,Cardamom Tea 250g,4,cartons,12,125\n"
        "TALLY-INV-612,Sunrise FMCG Agencies,07/11/2026,Lemon Soap 100g,35,packs,1,32\n"
        "TALLY-INV-612,Sunrise FMCG Agencies,07/11/2026,Mustard Oil 1L,10,bottles,1,170\n"
    )
    path = OUT / "09-tally-purchase-export.csv"
    path.write_text(content, encoding="utf-8")
    return path, "Sunrise FMCG Agencies - TallyPrime Accounting Purchase Voucher Export (CSV)"


def gen_10_adversarial_edge_case():
    # Authentic pale-yellow local trader memo pad with shorthand item + missing carton factor
    img = Image.new("RGB", (1180, 1380), (254, 252, 232))
    d = ImageDraw.Draw(img)
    teal = (15, 118, 110)
    d.rectangle([38, 38, 1142, 1342], outline=teal, width=4)
    d.rectangle([38, 38, 1142, 162], fill=teal)
    d.text((70, 60), "SHAKTI LOCAL TRADERS & SUPPLY HOUSE", fill=(255, 255, 255), font=load_font(30, "sans_bold"))
    d.text((70, 108), "Shop 3, Shahupuri Market, Kolhapur - 416001  |  ESTIMATE / PURCHASE BILL", fill=(204, 251, 241), font=load_font(18, "sans"))

    d.text((70, 190), "Issuer: Shakti Local Traders", fill=(19, 78, 74), font=load_font(22, "sans_bold"))
    d.text((70, 230), "Document ID: SLT-909", fill=(15, 23, 42), font=load_font(22, "mono_bold"))
    d.text((760, 230), "Date: 15/11/2026", fill=(15, 23, 42), font=load_font(22, "mono_bold"))
    d.text((70, 270), "Party: Verma General Store  |  Terms: Cash on Delivery", fill=(51, 65, 85), font=load_font(19, "sans"))

    headers = ["S.No", "Product", "Qty", "Unit", "Units per pack", "Rate"]
    widths = [72, 430, 94, 130, 186, 128]
    rows = [
        ["1", "Cardamom Tea 250g", "2", "cartons", "12", "Rs. 125"],
        ["2", "JH-BDL", "5", "pieces", "1", "Rs. 65"],
        ["3", "Lemon Soap 100g", "3", "cartons", "", "Rs. 32"],
    ]
    y = draw_table_grid(d, 70, 324, widths, headers, rows, teal, (255, 255, 255), (254, 249, 195),
                        load_font(20, "sans_bold"), load_font(21, "mono"), row_h=68)

    d.rectangle([70, y + 36, 1110, y + 210], fill=(254, 249, 195), outline=teal, width=2)
    d.text((92, y + 56), "REMARKS / EDGE-CASE TEST NOTES:", fill=teal, font=load_font(19, "sans_bold"))
    d.text((92, y + 92), "- Line 1: Clean carton row (2 cartons x 12 = 24 packs).", fill=(30, 41, 59), font=load_font(19, "sans"))
    d.text((92, y + 124), "- Line 2: Unfamiliar shop shorthand 'JH-BDL' (must abstain for manual SKU review).", fill=(30, 41, 59), font=load_font(19, "sans"))
    d.text((92, y + 156), "- Line 3: Carton unit with blank pack factor (must be held, never guessed).", fill=(30, 41, 59), font=load_font(19, "sans"))
    draw_stamp(img, "SHAKTI TRADERS", "COUNTER MEMO", (870, y + 330), color=(15, 118, 110), angle=-9)

    path = OUT / "10-adversarial-missing-factor-and-shorthand.png"
    img.save(path)
    return path, "Shakti Local Traders (Kolhapur) - Yellow Memo Pad with Shorthand + Missing Pack Factor (1180x1380 PNG)"


def build_gallery_html(entries):
    cards = []
    for path, desc in entries:
        is_img = path.suffix.lower() in {".png", ".jpg", ".jpeg"}
        preview = (
            f'<img src="{path.name}" alt="{path.name}" loading="lazy">'
            if is_img
            else f'<div class="doc-box">{path.suffix.upper().lstrip(".")} file - <a href="{path.name}" download>{path.name}</a></div>'
        )
        cards.append(
            f'<article class="card">'
            f'<div class="head"><strong>{path.name}</strong><a href="{path.name}" target="_blank">Open full size</a></div>'
            f'<p>{desc}</p>'
            f'{preview}'
            f'</article>'
        )
    html = f"""<!doctype html>
<html lang="en-IN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>StockProof 10-Vendor Mobile Scan Pack</title>
<style>
  body {{ margin: 0; padding: 24px; background: #0A0E1A; color: #F1F5F9; font-family: system-ui, -apple-system, sans-serif; }}
  h1 {{ margin: 0 0 8px; font-size: 24px; }}
  p.sub {{ margin: 0 0 24px; color: #94A3B8; font-size: 14px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 18px; }}
  .card {{ background: #111728; border: 1px solid #1E293B; border-radius: 10px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }}
  .head {{ display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }}
  .head a {{ color: #42A5F5; font-size: 13px; text-decoration: none; }}
  .card p {{ margin: 0; font-size: 13px; color: #CBD5E1; }}
  .card img {{ width: 100%; height: auto; border-radius: 6px; border: 1px solid #334155; background: #fff; }}
  .doc-box {{ padding: 28px 16px; border-radius: 6px; background: #1E293B; text-align: center; font-size: 14px; }}
  .doc-box a {{ color: #42A5F5; }}
</style>
</head>
<body>
  <h1>StockProof 10-Vendor Mobile Scan Pack</h1>
  <p class="sub">10 distinct vendor invoice templates (all shapes, colors, stamps and formats). Open any image full-screen to scan with your phone camera, or upload directly from Download/StockProof-Invoices on your OnePlus 9.</p>
  <div class="grid">{''.join(cards)}</div>
</body>
</html>
"""
    gallery = OUT / "index.html"
    gallery.write_text(html, encoding="utf-8")
    return gallery


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    entries = [
        gen_01_a4_gst_wholesale(),
        gen_02_landscape_distributor(),
        gen_03_narrow_thermal_receipt(),
        gen_04_einvoice_qr(),
        gen_05_mobile_photo_tilted_shadow(),
        gen_06_compact_return_challan(),
        gen_07_bilingual_hindi_bill(),
        gen_08_multipage_pdf(),
        gen_09_tally_csv(),
        gen_10_adversarial_edge_case(),
    ]
    gallery = build_gallery_html(entries)
    print(f"Generated {len(entries)} realistic vendor invoices + gallery at {gallery}")
    for path, desc in entries:
        size_kb = math.ceil(path.stat().st_size / 1024)
        print(f" - {path.name} ({size_kb} KB): {desc}")


if __name__ == "__main__":
    main()
