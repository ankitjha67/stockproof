"""Mask personal contact, tax and bank tokens in text excerpts without altering stock figures."""

import re

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
UPI_RE = re.compile(r"\b[A-Za-z0-9._-]{2,}@[A-Za-z]{2,}\b")
GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", re.I)
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)
IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.I)
ACCOUNT_RE = re.compile(r"(?:\ba/?c\b|\bacct\b|\baccount)(?:\s*(?:no|number|#)\.?)?\s*[:#-]?\s*(\d[\d\s-]{7,22}\d)", re.I)
AADHAAR_RE = re.compile(r"(?<![A-Za-z0-9])\d{4}[\s-]?\d{4}[\s-]?\d{4}(?![A-Za-z0-9])")
PHONE_RE = re.compile(r"(?<![A-Za-z0-9])(?:\+91[\s-]?|0)?[6-9]\d{9}(?![A-Za-z0-9])")
SPLIT_PHONE_RE = re.compile(r"(?<![A-Za-z0-9])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]\d{5}(?![A-Za-z0-9])")

PATTERNS = (
    (EMAIL_RE, "[REDACTED-EMAIL]", 0),
    (UPI_RE, "[REDACTED-UPI]", 0),
    (GSTIN_RE, "[REDACTED-GSTIN]", 0),
    (PAN_RE, "[REDACTED-PAN]", 0),
    (IFSC_RE, "[REDACTED-IFSC]", 0),
    (ACCOUNT_RE, "[REDACTED-ACCOUNT]", 1),
    (AADHAAR_RE, "[REDACTED-ID]", 0),
    (SPLIT_PHONE_RE, "[REDACTED-PHONE]", 0),
    (PHONE_RE, "[REDACTED-PHONE]", 0),
)


def redact_pii(text):
    """Replace email, UPI VPA, GSTIN, PAN, IFSC, bank account, 12-digit ID and Indian mobile tokens.

    Matching runs on a copy with Devanagari digits mapped to ASCII (a one-to-one character map), so
    masked spans line up with the original text. Stock quantities, SKUs and dates are left alone.
    """
    if not isinstance(text, str) or not text:
        return text
    out = text
    for pattern, label, group in PATTERNS:
        probe = out.translate(DEVANAGARI_DIGITS)
        spans = [match.span(group) for match in pattern.finditer(probe)]
        for start, end in reversed(spans):
            out = out[:start] + label + out[end:]
    return out
