"""Second-reader agreement and GST e-invoice QR checks for the extraction engine.

This module is part of the evidence engine. It never imports storage or web layers.
A reader may only lower trust in a line or hold a document. It never adds or changes a quantity.
"""

import base64
import json
import math
import os
import re
from datetime import datetime
from pathlib import Path

import numpy as np

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
IOU_MATCH = 0.5
EINVOICE_KEY_ENV = "STOCKPROOF_IRP_PUBLIC_KEY"
OCR_PASSES_ENV = "STOCKPROOF_OCR_PASSES"
MAX_QR_TOKEN = 8192
MAX_KEY_BYTES = 65536


def ocr_pass_count():
    """Return 1 or 2 OCR passes. Two passes enable the agreement check (default)."""
    value = os.environ.get(OCR_PASSES_ENV, "2").strip()
    return 1 if value == "1" else 2


def enhance_for_ocr(image):
    """Return a photometrically enhanced copy with identical geometry so OCR boxes stay aligned."""
    import cv2
    from PIL import Image

    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    boosted = clahe.apply(cv2.medianBlur(gray, 3))
    return Image.fromarray(cv2.cvtColor(boosted, cv2.COLOR_GRAY2RGB))


def digit_signature(text):
    return tuple(re.findall(r"\d+", (text or "").translate(DEVANAGARI_DIGITS)))


def _iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1, ix2, iy2 = max(ax1, bx1), max(ay1, by1), min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union > 0 else 0.0


def compare_passes(primary, secondary):
    """Label each primary OCR line as confirmed, disagreeing or single-pass against a second read.

    Returns a list of (line, reader_label). Lines are matched by box overlap. Two reads of the same
    region that produce different digit sequences are labelled "disagree" so the parser holds them.
    """
    labelled = []
    for line in primary:
        best, best_iou = None, 0.0
        if line.bounds:
            for other in secondary:
                if other.bounds:
                    score = _iou(line.bounds, other.bounds)
                    if score > best_iou:
                        best, best_iou = other, score
        if best is None or best_iou < IOU_MATCH:
            labelled.append((line, "RapidOCR, second pass found no matching line"))
            continue
        mine, theirs = digit_signature(line.text), digit_signature(best.text)
        if mine and theirs and mine != theirs:
            labelled.append((line, "RapidOCR two passes disagree"))
        else:
            labelled.append((line, "RapidOCR two passes agree"))
    return labelled


def _decode_once(detector, bgr):
    import cv2

    found = []
    try:
        ok, decoded, _, _ = detector.detectAndDecodeMulti(bgr)
        if ok:
            found.extend(value for value in decoded if value)
    except cv2.error:
        pass
    if not found:
        try:
            value, _, _ = detector.detectAndDecode(bgr)
            if value:
                found.append(value)
        except cv2.error:
            pass
    return found


def _decode_zbar(image):
    """Decode QR codes with ZBar when pyzbar and its library are available. Returns strings."""
    try:
        from pyzbar.pyzbar import ZBarSymbol, decode
    except (ImportError, OSError):
        return []
    try:
        results = decode(image.convert("L"), symbols=[ZBarSymbol.QRCODE])
    except (OSError, ValueError, TypeError):
        return []
    tokens = []
    for item in results:
        try:
            value = item.data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if value and value not in tokens and len(value) <= MAX_QR_TOKEN:
            tokens.append(value)
    return tokens


def decode_qr_tokens(image):
    """Decode QR payloads from a PIL image, trying ZBar first and then several OpenCV strategies.

    OpenCV strategies: original, Otsu binarised, upscaled and downscaled copies, each with the
    standard and the ArUco-based detector. Returns a de-duplicated list of strings.
    """
    import cv2

    tokens = _decode_zbar(image)
    if tokens:
        return tokens
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants = [gray, binary]
    longest = max(gray.shape)
    if longest < 1600:
        variants.append(cv2.resize(binary, None, fx=1.6, fy=1.6, interpolation=cv2.INTER_NEAREST))
    if longest > 1200:
        scale = 1100 / longest
        variants.append(cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))
    detectors = [cv2.QRCodeDetector()]
    if hasattr(cv2, "QRCodeDetectorAruco"):
        detectors.append(cv2.QRCodeDetectorAruco())
    tokens = []
    for detector in detectors:
        for variant in variants:
            bgr = cv2.cvtColor(variant, cv2.COLOR_GRAY2BGR)
            for value in _decode_once(detector, bgr):
                if value not in tokens and len(value) <= MAX_QR_TOKEN:
                    tokens.append(value)
            if tokens:
                return tokens
    return tokens


def _b64url(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _strict_json(raw):
    def reject(constant):
        raise ValueError(f"Non-finite JSON number {constant} is not allowed")

    return json.loads(raw, parse_constant=reject)


def parse_einvoice_jwt(token):
    """Return (header, fields, signing_input, signature) for a GST e-invoice JWT, or None.

    Attacker-controlled input: size-bounded, every decode error returns None.
    """
    if not isinstance(token, str) or not 0 < len(token) <= MAX_QR_TOKEN:
        return None
    parts = token.strip().split(".")
    if len(parts) != 3 or not all(re.fullmatch(r"[A-Za-z0-9_-]*", part) for part in parts):
        return None
    try:
        header = _strict_json(_b64url(parts[0]))
        payload = _strict_json(_b64url(parts[1]))
        signature = _b64url(parts[2])
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(header, dict) or not isinstance(payload, dict):
        return None
    data = payload.get("data", payload)
    if isinstance(data, str):
        try:
            data = _strict_json(data)
        except (ValueError, RecursionError):
            return None
    if not isinstance(data, dict):
        return None
    doc_no, irn = data.get("DocNo"), data.get("Irn")
    if not isinstance(doc_no, str) or not doc_no.strip() or not isinstance(irn, str) or not irn.strip():
        return None
    return header, data, f"{parts[0]}.{parts[1]}".encode("ascii"), signature


def verify_rs256(signing_input, signature, pem_bytes):
    """Verify an RS256 signature with a PEM public key or certificate. Returns True or False."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        if len(pem_bytes) > MAX_KEY_BYTES:
            return False
        if b"BEGIN CERTIFICATE" in pem_bytes:
            key = x509.load_pem_x509_certificate(pem_bytes).public_key()
        else:
            key = serialization.load_pem_public_key(pem_bytes)
        from cryptography.hazmat.primitives.asymmetric import rsa

        if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
            return False
        key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def _configured_key():
    path = os.environ.get(EINVOICE_KEY_ENV, "").strip()
    if not path:
        return None
    try:
        key_path = Path(path)
        if not key_path.is_file() or key_path.stat().st_size > MAX_KEY_BYTES:
            return None
        return key_path.read_bytes()
    except OSError:
        return None


def _qr_date(value):
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    return None


def check_einvoice(document, tokens, public_key_pem=None):
    """Cross-check GST e-invoice QR payloads against the extracted document.

    Sets document.einvoice. A mismatch or a failed signature holds every row of the document,
    because the page and its government-registered QR disagree about what the invoice says.
    """
    parsed = [result for result in (parse_einvoice_jwt(token) for token in tokens) if result]
    if not parsed:
        return None
    header, fields, signing_input, signature = parsed[0]
    key = public_key_pem if public_key_pem is not None else _configured_key()
    mismatches = []
    distinct = {(str(p[1].get("Irn")), str(p[1].get("DocNo"))) for p in parsed}
    if len(distinct) > 1:
        mismatches.append(f"{len(distinct)} different e-invoice QR codes appear on this document")
    if document.reference and str(fields.get("DocNo", "")).strip().casefold() != document.reference.strip().casefold():
        mismatches.append(f"QR invoice number {fields.get('DocNo')} differs from document ID {document.reference}")
    qr_day = _qr_date(fields.get("DocDt", ""))
    row_days = {row.day for row in document.rows}
    if qr_day is None:
        mismatches.append("QR invoice date could not be read")
    elif row_days and row_days != {qr_day}:
        mismatches.append(f"QR invoice date {qr_day.isoformat()} differs from the document date")
    raw_count = fields.get("ItemCnt")
    try:
        item_count = None if isinstance(raw_count, bool) else int(raw_count)
    except (TypeError, ValueError, OverflowError):
        item_count = None
    if item_count is not None and document.rows and item_count != len(document.rows):
        mismatches.append(f"QR item count {item_count} differs from {len(document.rows)} extracted item rows")
    signature_ok = None
    if key is not None:
        signature_ok = header.get("alg") == "RS256" and verify_rs256(signing_input, signature, key)
    if mismatches:
        status = "mismatch"
    elif signature_ok is False:
        status = "signature_invalid"
    elif signature_ok:
        status = "signature_verified"
    else:
        status = "payload_matched"
    def clip(value, limit=64):
        text = "".join(ch for ch in str(value if value is not None else "") if ch.isprintable())
        return text[:limit]

    total = fields.get("TotInvVal")
    document.einvoice = {
        "status": status,
        "irn": clip(fields.get("Irn")),
        "doc_no": clip(fields.get("DocNo")),
        "doc_date": qr_day.isoformat() if qr_day else None,
        "seller_gstin": clip(fields.get("SellerGstin"), 15),
        "item_count": item_count,
        "total_value": total if isinstance(total, (int, float)) and not isinstance(total, bool) and math.isfinite(total) else None,
        "signature_checked": key is not None,
        "mismatches": [clip(m, 200) for m in mismatches],
    }
    if status in {"mismatch", "signature_invalid"}:
        held = len(document.rows)
        document.rows.clear()
        reason = "; ".join(mismatches) if mismatches else "The e-invoice QR signature did not verify with the supplied IRP key"
        document.issues.append((f"E-invoice QR check failed: {reason}. {held} item row(s) are held until a matching original is supplied.", None))
    return document.einvoice
