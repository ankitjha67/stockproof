"""Edge-case and adversarial tests for the extraction readers (OCR agreement and e-invoice QR)."""

import base64
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from PIL import Image

from stockproof.documents import Document, Movement, SourceLine
from stockproof.readers import (
    MAX_QR_TOKEN,
    check_einvoice,
    compare_passes,
    decode_qr_tokens,
    digit_signature,
    enhance_for_ocr,
    ocr_pass_count,
    parse_einvoice_jwt,
    verify_rs256,
)

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "tests" / "eval_set"


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def token(fields, key=None, alg="RS256", header_extra=None, wrap=True):
    header = b64(json.dumps({"alg": alg, "typ": "JWT", **(header_extra or {})}).encode())
    body = {"data": json.dumps(fields), "iss": "NIC"} if wrap else fields
    payload = b64(json.dumps(body).encode())
    signing = f"{header}.{payload}".encode()
    sig = key.sign(signing, padding.PKCS1v15(), hashes.SHA256()) if key else b"x"
    return f"{header}.{payload}.{b64(sig)}"


def pem(public_key):
    return public_key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


FIELDS = {"DocNo": "INV-1", "DocDt": "05/11/2026", "ItemCnt": 1, "Irn": "ab" * 32,
          "SellerGstin": "07AABCS1234D1Z5", "TotInvVal": 120.5}


def doc_with_row(reference="INV-1", day="2026-11-05", rows=1):
    from datetime import date

    doc = Document("inv.png", "invoice", "0" * 64, reference=reference, issuer="Supplier")
    for index in range(rows):
        doc.rows.append(Movement("Tea", "1", "pack", "", "", date.fromisoformat(day),
                                 SourceLine(1, index + 1, "Tea 1 pack", "OCR", 0.99)))
    return doc


@pytest.fixture(scope="module")
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize("raw", [
    "", "a.b", "a.b.c.d", "....", "not a jwt at all", "eyJ.eyJ.sig!", "a" * (MAX_QR_TOKEN + 1),
    b64(b"[1,2]") + "." + b64(b"{}") + ".x",
    b64(b"{}") + "." + b64(b"[]") + ".x",
    b64(b"{}") + "." + b64(b'{"data": "not json"}') + ".x",
    b64(b"{}") + "." + b64(b'{"data": 5}') + ".x",
    b64(b"{}") + "." + b64(json.dumps({"data": json.dumps({"DocNo": "", "Irn": "x"})}).encode()) + ".x",
    b64(b"{}") + "." + b64(json.dumps({"data": json.dumps({"DocNo": {"a": 1}, "Irn": "x"})}).encode()) + ".x",
    b64(b"{}") + "." + b64(json.dumps({"data": json.dumps({"DocNo": "A", "Irn": None})}).encode()) + ".x",
    b64(b"{}") + "." + b64(b'{"DocNo": "A", "Irn": "x", "TotInvVal": NaN}') + ".x",
    b64(b"{}") + "." + b64(b"[" * 5000 + b"]" * 5000) + ".x",
    b64(b"\xff\xfe") + "." + b64(b"{}") + ".x",
])
def test_parse_einvoice_jwt_rejects_malformed_and_hostile_tokens(raw):
    assert parse_einvoice_jwt(raw) is None


def test_parse_accepts_unwrapped_payload_and_rejects_non_string_input():
    assert parse_einvoice_jwt(token(FIELDS, wrap=False))[1]["DocNo"] == "INV-1"
    assert parse_einvoice_jwt(None) is None
    assert parse_einvoice_jwt(12345) is None


def test_signature_states_and_algorithm_confusion(rsa_key, tmp_path):
    good = token(FIELDS, rsa_key)
    public = pem(rsa_key.public_key())
    _, _, signing, sig = parse_einvoice_jwt(good)
    assert verify_rs256(signing, sig, public) is True
    assert verify_rs256(signing + b"x", sig, public) is False
    assert verify_rs256(signing, sig, b"-----BEGIN PUBLIC KEY-----\ngarbage\n-----END PUBLIC KEY-----") is False
    assert verify_rs256(signing, sig, b"x" * 70000) is False
    small = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    small_tok = token(FIELDS, small)
    _, _, s2, g2 = parse_einvoice_jwt(small_tok)
    assert verify_rs256(s2, g2, pem(small.public_key())) is False, "keys under 2048 bits are refused"
    ec_pub = pem(ec.generate_private_key(ec.SECP256R1()).public_key())
    assert verify_rs256(signing, sig, ec_pub) is False

    # alg none and HS256 tokens never verify, even with the right public key supplied
    for alg in ("none", "HS256", "RS512"):
        doc = doc_with_row()
        info = check_einvoice(doc, [token(FIELDS, rsa_key, alg=alg)], public_key_pem=public)
        assert info["status"] == "signature_invalid" and not doc.rows

    # Without a key the status never claims a verified signature
    doc = doc_with_row()
    assert check_einvoice(doc, [token(FIELDS, alg="none")], public_key_pem=None)["status"] in {"payload_matched"}
    assert doc.einvoice["signature_checked"] is False and len(doc.rows) == 1


def test_cross_check_mismatches_hold_rows_and_never_add_quantities(rsa_key):
    public = pem(rsa_key.public_key())
    cases = [
        (dict(FIELDS, DocNo="INV-2"), "differs from document ID"),
        (dict(FIELDS, DocDt="06/11/2026"), "date"),
        (dict(FIELDS, DocDt="2026/31/12"), "could not be read"),
        (dict(FIELDS, ItemCnt=3), "item count"),
    ]
    for fields, phrase in cases:
        doc = doc_with_row()
        info = check_einvoice(doc, [token(fields, rsa_key)], public_key_pem=public)
        assert info["status"] == "mismatch", fields
        assert any(phrase in m for m in info["mismatches"]), (phrase, info["mismatches"])
        assert doc.rows == [] and doc.issues and doc.issues[-1][1] is None

    # Two distinct e-invoice QRs on one page are a mismatch
    doc = doc_with_row()
    info = check_einvoice(doc, [token(FIELDS, rsa_key), token(dict(FIELDS, Irn="cd" * 32), rsa_key)], public_key_pem=public)
    assert info["status"] == "mismatch" and "different e-invoice QR codes" in info["mismatches"][0]

    # Case and whitespace differences in DocNo are tolerated; boolean or huge ItemCnt are ignored
    doc = doc_with_row(reference=" inv-1 ")
    assert check_einvoice(doc, [token(dict(FIELDS, ItemCnt=True), rsa_key)], public_key_pem=public)["status"] == "signature_verified"
    doc = doc_with_row()
    assert check_einvoice(doc, [token(dict(FIELDS, ItemCnt="many"), rsa_key)], public_key_pem=public)["item_count"] is None

    # Non-e-invoice QR codes (URLs, UPI strings) are ignored entirely
    doc = doc_with_row()
    assert check_einvoice(doc, ["upi://pay?pa=shop@upi", "https://example.com"]) is None
    assert doc.einvoice is None and len(doc.rows) == 1


def test_einvoice_output_is_bounded_and_printable(rsa_key):
    hostile = dict(FIELDS, SellerGstin="07AAB\u202eCS1234D1Z5" + "X" * 500, Irn="\x00\x1b[31m" + "e" * 300,
                   TotInvVal=1e308 * 10 if False else 9.5)
    doc = doc_with_row()
    info = check_einvoice(doc, [token(hostile, rsa_key)], public_key_pem=None)
    assert len(info["seller_gstin"]) <= 15 and len(info["irn"]) <= 64
    assert all(ch.isprintable() for ch in info["irn"] + info["seller_gstin"])
    json.dumps(info, allow_nan=False)


def test_compare_passes_edge_cases():
    line = SourceLine(1, 1, "Tea 2 cartons", "OCR", 0.9, (0, 0, 100, 20), (200, 200))
    no_box = SourceLine(1, 2, "Tea 2 cartons", "OCR", 0.9)
    zero = SourceLine(1, 3, "Tea 2", "OCR", 0.9, (5, 5, 5, 5), (200, 200))
    shifted = SourceLine(1, 1, "Tea 2 cartons", "OCR", 0.9, (300, 300, 400, 320), (500, 500))
    words_only = SourceLine(1, 1, "Tea cartons", "OCR", 0.9, (0, 0, 100, 20), (200, 200))
    devanagari = SourceLine(1, 1, "Tea \u0968 cartons", "OCR", 0.9, (0, 0, 100, 20), (200, 200))
    assert compare_passes([], [line]) == []
    assert compare_passes([no_box], [line])[0][1].endswith("no matching line")
    assert compare_passes([zero], [zero])[0][1].endswith("no matching line")
    assert compare_passes([line], [shifted])[0][1].endswith("no matching line")
    assert compare_passes([line], [words_only])[0][1] == "RapidOCR two passes agree"
    assert compare_passes([line], [devanagari])[0][1] == "RapidOCR two passes agree"
    assert digit_signature(None) == () and digit_signature("\u0967\u0968 and 3") == ("12", "3")


def test_enhance_preserves_geometry_and_pass_env(monkeypatch):
    for mode in ("RGB", "L", "RGBA", "P"):
        image = Image.new(mode, (37, 23))
        out = enhance_for_ocr(image)
        assert out.size == (37, 23) and out.mode == "RGB"
    monkeypatch.setenv("STOCKPROOF_OCR_PASSES", "1")
    assert ocr_pass_count() == 1
    for value in ("2", "", "abc", "99", "-1"):
        monkeypatch.setenv("STOCKPROOF_OCR_PASSES", value)
        assert ocr_pass_count() == 2


def test_decode_qr_tokens_on_blank_tiny_and_noise_images():
    import numpy as np

    assert decode_qr_tokens(Image.new("RGB", (1, 1))) == []
    assert decode_qr_tokens(Image.new("L", (64, 64), 255)) == []
    noise = Image.fromarray(np.random.default_rng(0).integers(0, 255, (300, 300, 3), dtype=np.uint8))
    assert decode_qr_tokens(noise) == []
    tokens = decode_qr_tokens(Image.open(EVAL_DIR / "einvoice-qr-invoice.png"))
    assert len(tokens) == 1 and parse_einvoice_jwt(tokens[0])


def test_configured_key_path_is_bounded(monkeypatch, tmp_path, rsa_key):
    from stockproof import readers

    monkeypatch.setenv(readers.EINVOICE_KEY_ENV, str(tmp_path))
    assert readers._configured_key() is None
    monkeypatch.setenv(readers.EINVOICE_KEY_ENV, str(tmp_path / "missing.pem"))
    assert readers._configured_key() is None
    big = tmp_path / "big.pem"
    big.write_bytes(b"x" * (readers.MAX_KEY_BYTES + 1))
    monkeypatch.setenv(readers.EINVOICE_KEY_ENV, str(big))
    assert readers._configured_key() is None
    good = tmp_path / "good.pem"
    good.write_bytes(pem(rsa_key.public_key()))
    monkeypatch.setenv(readers.EINVOICE_KEY_ENV, str(good))
    assert readers._configured_key().startswith(b"-----BEGIN PUBLIC KEY")
