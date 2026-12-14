"""Generate hard synthetic extraction fixtures: GST e-invoice QR invoices and degraded photos.

The RSA key used here is a throwaway test key. Only its public half is saved, as
tests/eval_set/test-irp-public.pem, and it is not the government IRP key.
Run: .\\.venv\\Scripts\\python.exe scripts\\create_extraction_samples.py
"""

import base64
import json
from pathlib import Path

import cv2
import numpy as np
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "eval_set"
FIXTURES = ROOT / "stockproof" / "fixtures"

INVOICE_LINES = [
    "TAX INVOICE",
    "Invoice No: EINV-7781",
    "Supplier: Shree Ganesh Traders",
    "Date: 12/11/2026",
    "Product                     Qty   Unit      Units per pack",
    "Cardamom Tea 250g             4   cartons   12",
    "Mustard Oil 1L               10   bottles",
    "Notes: Synthetic e-invoice sample for StockProof.",
]


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def make_jwt(private_key, fields):
    header = b64url(json.dumps({"alg": "RS256", "typ": "JWT", "kid": "STOCKPROOF-TEST"}).encode())
    payload = b64url(json.dumps({"data": json.dumps(fields), "iss": "NIC"}).encode())
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{payload}.{b64url(signature)}"


def qr_image(text, module=5):
    matrix = cv2.QRCodeEncoder.create().encode(text)
    matrix = cv2.resize(matrix, None, fx=module, fy=module, interpolation=cv2.INTER_NEAREST)
    matrix = cv2.copyMakeBorder(matrix, 4 * module, 4 * module, 4 * module, 4 * module,
                                cv2.BORDER_CONSTANT, value=255)
    return Image.fromarray(matrix).convert("RGB")


def invoice_with_qr(token, path):
    qr = qr_image(token)
    width = 1240 + qr.width
    height = max(700, qr.height + 80)
    picture = Image.new("RGB", (width, height), "#e9e6dd")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((24, 24, width - 24, height - 24), fill="#fffdf4", outline="#9a9586", width=3)
    regular = ImageFont.truetype("consola.ttf", 29)
    title = ImageFont.truetype("consolab.ttf", 44)
    for index, line in enumerate(INVOICE_LINES):
        draw.text((60, 60 + index * 72), line, font=title if index == 0 else regular, fill="#1d2622")
    picture.paste(qr, (width - qr.width - 50, 50))
    picture.save(path)


def fields(doc_no="EINV-7781", doc_date="12/11/2026", item_count=2):
    return {
        "SellerGstin": "07AABCS1234D1Z5", "BuyerGstin": "09AAACV5678K1Z2",
        "DocNo": doc_no, "DocTyp": "INV", "DocDt": doc_date, "TotInvVal": 4000.0,
        "ItemCnt": item_count, "MainHsnCode": "090240",
        "Irn": "a3f1" * 16, "IrnDt": "2026-11-12 10:15:00",
    }


def signed_token(private_key, base_fields):
    """Sign the payload, padding a note field until the encoded QR decodes back cleanly.

    The OpenCV encoder emits some QR versions that common decoders cannot read, so each
    candidate is round-tripped through the same decoder StockProof uses.
    """
    import sys

    sys.path.insert(0, str(ROOT))
    from stockproof.readers import decode_qr_tokens

    for pad in range(0, 120, 3):
        candidate = dict(base_fields, Note="x" * pad) if pad else base_fields
        token = make_jwt(private_key, candidate)
        if decode_qr_tokens(qr_image(token)) == [token]:
            return token
    raise SystemExit("Could not produce a decodable QR for the synthetic e-invoice.")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (OUT / "test-irp-public.pem").write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    invoice_with_qr(signed_token(key, fields()), OUT / "einvoice-qr-invoice.png")
    invoice_with_qr(signed_token(key, fields(doc_no="EINV-9999")), OUT / "einvoice-qr-tampered.png")

    base = Image.open(FIXTURES / "supplier-return.png").convert("L")
    low = base.point(lambda v: 150 + int(v * 50 / 255)).convert("RGB")
    low.save(OUT / "lowcontrast-return.png")

    noisy = np.asarray(Image.open(FIXTURES / "supplier-return.png").convert("RGB")).astype(np.int16)
    rng = np.random.default_rng(7)
    noisy = np.clip(noisy + rng.normal(0, 14, noisy.shape), 0, 255).astype(np.uint8)
    Image.fromarray(noisy).filter(ImageFilter.GaussianBlur(0.8)).save(
        OUT / "compressed-return.jpg", quality=22)
    print("Wrote e-invoice QR and degraded photo fixtures to", OUT)


if __name__ == "__main__":
    main()
