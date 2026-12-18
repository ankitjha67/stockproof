"""Mask personal contact, tax, identity and bank tokens in text excerpts without altering stock figures."""

import re

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
UPI_RE = re.compile(r"\b[A-Za-z0-9._-]{2,}@[A-Za-z]{2,}\b")
# Standard 15-char Indian GSTIN (including TDS/TCS/UN bodies and camera-moire pos-14 Z/2 slips)
GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z][A-Z0-9][0-9A-Z]\b", re.I)
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)
IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.I)
ACCOUNT_RE = re.compile(
    r"(?:\ba/?c\b|\bacct\b|\baccount)(?:\s*(?:no|number|#)\.?)?\s*[:#-]?\s*(\d[\d\s-]{7,22}\d)",
    re.I,
)
# 16-digit UIDAI Aadhaar Virtual ID (VID) or 16-digit payment card number (4-4-4-4)
VID_OR_CARD_RE = re.compile(r"(?<![A-Za-z0-9])\d{4}[\s-]\d{4}[\s-]\d{4}[\s-]\d{4}(?![A-Za-z0-9])")
VID_CONTIGUOUS_RE = re.compile(r"(?:\bvid\b|\baadhaar\b|\buid\b|\bcard\b)\s*[:#-]?\s*(\d{16})(?![A-Za-z0-9])", re.I)
# 12-digit Aadhaar / national ID (grouped or contiguous, bounded so hashes/quantities stay untouched)
AADHAAR_RE = re.compile(r"(?<![A-Za-z0-9])\d{4}[\s-]?\d{4}[\s-]?\d{4}(?![A-Za-z0-9])")
SPLIT_PHONE_RE = re.compile(r"(?<![A-Za-z0-9])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]\d{5}(?![A-Za-z0-9])")
PHONE_RE = re.compile(r"(?<![A-Za-z0-9])(?:\+91[\s-]?|0)?[6-9]\d{9}(?![A-Za-z0-9])")
# Indian STD landline numbers (e.g. 011-23456789, 0124 4567890, +91-22-23456789)
LANDLINE_RE = re.compile(r"(?<![A-Za-z0-9./-])(?:\+91[\s-]?)?0[1-8]\d{1,3}[\s-]\d{6,8}(?![A-Za-z0-9./-])")

PATTERNS = (
    ("email", EMAIL_RE, "[REDACTED-EMAIL]", 0),
    ("upi", UPI_RE, "[REDACTED-UPI]", 0),
    ("gstin", GSTIN_RE, "[REDACTED-GSTIN]", 0),
    ("pan", PAN_RE, "[REDACTED-PAN]", 0),
    ("ifsc", IFSC_RE, "[REDACTED-IFSC]", 0),
    ("account", ACCOUNT_RE, "[REDACTED-ACCOUNT]", 1),
    ("id", VID_OR_CARD_RE, "[REDACTED-ID]", 0),
    ("id", VID_CONTIGUOUS_RE, "[REDACTED-ID]", 1),
    ("id", AADHAAR_RE, "[REDACTED-ID]", 0),
    ("phone", SPLIT_PHONE_RE, "[REDACTED-PHONE]", 0),
    ("phone", PHONE_RE, "[REDACTED-PHONE]", 0),
    ("phone", LANDLINE_RE, "[REDACTED-PHONE]", 0),
)

REDACTION_CATEGORIES = (
    {"code": "gstin", "token": "[REDACTED-GSTIN]", "label": "15-character Indian GSTIN"},
    {"code": "pan", "token": "[REDACTED-PAN]", "label": "10-character Income Tax PAN"},
    {"code": "id", "token": "[REDACTED-ID]", "label": "12-digit Aadhaar, 16-digit VID and card numbers"},
    {"code": "ifsc", "token": "[REDACTED-IFSC]", "label": "11-character RBI bank IFSC"},
    {"code": "account", "token": "[REDACTED-ACCOUNT]", "label": "Labelled bank account numbers"},
    {"code": "upi", "token": "[REDACTED-UPI]", "label": "UPI Virtual Payment Addresses (VPA)"},
    {"code": "email", "token": "[REDACTED-EMAIL]", "label": "Email addresses"},
    {"code": "phone", "token": "[REDACTED-PHONE]", "label": "Indian mobile (+91, split, Devanagari) and STD landlines"},
)


def inspect_redaction(text):
    """Mask PII tokens and return both the redacted text and per-category replacement counts.

    Matching runs on a copy with Devanagari digits mapped to ASCII (a one-to-one character map), so
    masked spans line up with the original text. Stock quantities, SKUs and dates are left alone.
    """
    if not isinstance(text, str):
        return {"redacted_text": text, "changed": False, "total_masked": 0, "counts": {}}
    if not text:
        return {"redacted_text": "", "changed": False, "total_masked": 0, "counts": {}}
    out = text
    counts = {}
    total = 0
    for category, pattern, label, group in PATTERNS:
        probe = out.translate(DEVANAGARI_DIGITS)
        spans = [match.span(group) for match in pattern.finditer(probe)]
        if spans:
            counts[category] = counts.get(category, 0) + len(spans)
            total += len(spans)
        for start, end in reversed(spans):
            out = out[:start] + label + out[end:]
    return {
        "redacted_text": out,
        "changed": out != text,
        "total_masked": total,
        "counts": counts,
    }


def redact_pii(text):
    """Replace email, UPI VPA, GSTIN, PAN, IFSC, bank account, Aadhaar/VID and Indian phone tokens."""
    if not isinstance(text, str) or not text:
        return text
    return inspect_redaction(text)["redacted_text"]
