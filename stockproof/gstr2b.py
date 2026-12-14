"""Parse Indian GSTR-2B purchase registers (CSV or XLSX) and cross-check uploaded invoices."""

import csv
import hashlib
import io
import math
import re
import unicodedata
import zipfile
from datetime import date, datetime
from pathlib import Path

from .documents import DocumentError, normalize_indic_digits, parse_date


MAX_GSTR2B_BYTES = 6 * 1024 * 1024
MAX_GSTR2B_UNCOMPRESSED = 24 * 1024 * 1024
MAX_GSTR2B_ZIP_ENTRIES = 64
MAX_GSTR2B_ROWS = 2000
MAX_GSTR2B_COLS = 40
GSTR2B_EXTENSIONS = frozenset({".csv", ".xlsx"})

HEADER_ALIASES = {
    "invoice_number": {
        "invoice number", "invoice no", "inv no", "inv number",
        "document number", "doc no", "document id", "doc id",
        "bill no", "bill number", "voucher no", "voucher number",
    },
    "invoice_date": {
        "invoice date", "inv date", "document date", "doc date",
        "date", "bill date", "voucher date",
    },
    "supplier_gstin": {
        "gstin of supplier", "supplier gstin", "gstin", "seller gstin",
        "ctin", "party gstin", "vendor gstin", "gstin uin",
    },
    "supplier_name": {
        "trade legal name", "trade name", "legal name", "supplier name",
        "supplier", "issuer", "party name", "vendor name", "name of supplier",
    },
    "invoice_value": {
        "invoice value", "total value", "inv value", "gross value",
        "invoice amount", "total amount", "bill value", "amount",
    },
    "taxable_value": {
        "taxable value", "taxable amount", "assessable value",
    },
    "invoice_type": {
        "invoice type", "document type", "doc type", "supply type", "type",
    },
}

HEADER_LOOKUP = {alias: canonical for canonical, aliases in HEADER_ALIASES.items() for alias in aliases}
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def _clean_text(value, limit=120):
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = "".join(" " if (ord(ch) < 32 or unicodedata.category(ch) in {"Cc", "Cf"}) else ch for ch in text)
    return " ".join(text.split())[:limit]


def _normalize_header(cell):
    text = _clean_text(cell, limit=80).casefold()
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return text


def normalize_invoice_number(value):
    text = normalize_indic_digits(_clean_text(value, limit=64)).upper()
    return re.sub(r"[^A-Z0-9]", "", text)


def _parse_money(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value) or value < 0 or value > 1_000_000_000_000:
            return None
        return round(float(value), 2)
    text = normalize_indic_digits(_clean_text(value, limit=40))
    text = re.sub(r"^(?:rs\.?|inr|₹)\s*", "", text, flags=re.IGNORECASE).replace(",", "").strip()
    if not text or not re.fullmatch(r"\d+(?:\.\d{1,4})?", text, re.ASCII):
        return None
    number = float(text)
    if not math.isfinite(number) or number < 0 or number > 1_000_000_000_000:
        return None
    return round(number, 2)


def _parse_entry_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _clean_text(value, limit=40)
    if not text:
        return None
    try:
        return parse_date(text)
    except DocumentError:
        return None


def validate_gstr2b_upload(name, data):
    if (not isinstance(name, str) or not name.strip() or len(name) > 120 or Path(name).name != name
            or any(ord(ch) < 32 or unicodedata.category(ch) in {"Cc", "Cf"} for ch in name)):
        raise DocumentError("Provide a valid GSTR-2B file name.")
    suffix = Path(name).suffix.lower()
    if suffix not in GSTR2B_EXTENSIONS:
        raise DocumentError("GSTR-2B register must be a UTF-8 CSV or XLSX file.")
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise DocumentError("The GSTR-2B file is empty.")
    if len(data) > MAX_GSTR2B_BYTES:
        raise DocumentError("GSTR-2B file is larger than the 6 MB limit.")
    return suffix


def _read_csv_rows(data):
    if b"\x00" in data:
        raise DocumentError("The GSTR-2B CSV file contains binary null bytes.")
    try:
        text = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentError("The GSTR-2B CSV file must be valid UTF-8 text.") from exc
    rows = []
    try:
        for idx, row in enumerate(csv.reader(io.StringIO(text))):
            if idx > MAX_GSTR2B_ROWS + 30:
                raise DocumentError(f"GSTR-2B register supports up to {MAX_GSTR2B_ROWS} invoice rows.")
            rows.append(row[:MAX_GSTR2B_COLS])
    except csv.Error as exc:
        raise DocumentError("Could not read the GSTR-2B CSV file.") from exc
    return rows


def _read_xlsx_rows(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_GSTR2B_ZIP_ENTRIES:
                raise DocumentError("GSTR-2B workbook has too many archive entries.")
            total_size = 0
            for info in infos:
                if info.filename.startswith("/") or ".." in Path(info.filename).parts:
                    raise DocumentError("GSTR-2B workbook contains an unsafe archive path.")
                total_size += info.file_size
                if total_size > MAX_GSTR2B_UNCOMPRESSED:
                    raise DocumentError("GSTR-2B workbook exceeds the 24 MB uncompressed limit.")
    except zipfile.BadZipFile as exc:
        raise DocumentError("The GSTR-2B XLSX file is not a valid workbook.") from exc

    try:
        import openpyxl
    except ImportError as exc:
        raise DocumentError("XLSX support is unavailable in this environment. Upload a CSV export instead.") from exc

    wb = None
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheet = None
        for sheet_name in wb.sheetnames:
            if "b2b" in sheet_name.casefold() and "cdnr" not in sheet_name.casefold():
                sheet = wb[sheet_name]
                break
        if sheet is None:
            sheet = wb.active
        rows = []
        for idx, row in enumerate(sheet.iter_rows(max_col=MAX_GSTR2B_COLS, values_only=True)):
            if idx > MAX_GSTR2B_ROWS + 30:
                raise DocumentError(f"GSTR-2B register supports up to {MAX_GSTR2B_ROWS} invoice rows.")
            rows.append(list(row))
        return rows
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("Could not read the GSTR-2B XLSX workbook.") from exc
    finally:
        if wb is not None:
            wb.close()


def _locate_headers(rows):
    for row_index, row in enumerate(rows[:25]):
        mapping = {}
        duplicate_required = False
        for col_index, cell in enumerate(row):
            norm = _normalize_header(cell)
            if not norm:
                continue
            canonical = HEADER_LOOKUP.get(norm)
            if not canonical:
                continue
            if canonical in mapping:
                if canonical in {"invoice_number", "invoice_date"}:
                    duplicate_required = True
                continue
            mapping[canonical] = col_index
        if "invoice_number" in mapping and "invoice_date" in mapping:
            if duplicate_required:
                raise DocumentError("GSTR-2B header row has duplicate invoice number or date columns.")
            return row_index, mapping
    raise DocumentError("Could not find GSTR-2B invoice number and invoice date columns.")


def parse_gstr2b(name, data):
    """Parse a GSTR-2B CSV or XLSX purchase register into normalized invoice entries."""
    suffix = validate_gstr2b_upload(name, data)
    raw_bytes = bytes(data)
    rows = _read_csv_rows(raw_bytes) if suffix == ".csv" else _read_xlsx_rows(raw_bytes)
    header_index, mapping = _locate_headers(rows)

    entries = []
    seen = set()
    skipped_rows = 0
    for row in rows[header_index + 1:]:
        if not any(cell is not None and str(cell).strip() for cell in row):
            continue
        if len(entries) >= MAX_GSTR2B_ROWS:
            raise DocumentError(f"GSTR-2B register supports up to {MAX_GSTR2B_ROWS} invoice rows.")

        def cell(field):
            idx = mapping.get(field)
            if idx is None or idx >= len(row):
                return None
            return row[idx]

        inv_no = _clean_text(cell("invoice_number"), limit=64)
        if not inv_no or inv_no.casefold() in {"total", "grand total", "sub total", "subtotal"}:
            continue
        inv_date = _parse_entry_date(cell("invoice_date"))
        if inv_date is None:
            skipped_rows += 1
            continue
        norm_no = normalize_invoice_number(inv_no)
        if not norm_no:
            skipped_rows += 1
            continue
        gstin = _clean_text(cell("supplier_gstin"), limit=32).upper()
        supplier_name = _clean_text(cell("supplier_name"), limit=120)
        invoice_value = _parse_money(cell("invoice_value"))
        taxable_value = _parse_money(cell("taxable_value"))
        invoice_type = _clean_text(cell("invoice_type"), limit=40)

        dedup_key = (norm_no, inv_date.isoformat(), gstin)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        entries.append({
            "invoice_number": inv_no,
            "normalized_number": norm_no,
            "invoice_date": inv_date,
            "supplier_gstin": gstin,
            "supplier_name": supplier_name,
            "invoice_value": invoice_value,
            "taxable_value": taxable_value,
            "invoice_type": invoice_type,
        })

    if not entries:
        raise DocumentError("No valid dated invoice rows were found in the GSTR-2B register.")

    return {
        "file": name,
        "hash": hashlib.sha256(raw_bytes).hexdigest(),
        "format": suffix.lstrip("."),
        "entries": entries,
        "skipped_rows": skipped_rows,
    }


def cross_check_gstr2b(register, documents, start, end):
    """Cross-check GSTR-2B purchase invoices in [start, end] against uploaded purchase invoices."""
    in_period = [e for e in register["entries"] if start <= e["invoice_date"] <= end]
    outside_period = len(register["entries"]) - len(in_period)

    uploaded_invoices = []
    for doc in documents:
        if doc.kind != "invoice":
            continue
        doc_dates = [r.day for r in doc.rows]
        if doc_dates and not any(start <= d <= end for d in doc_dates):
            continue
        refs = {normalize_invoice_number(doc.reference)}
        einvoice = doc.einvoice or {}
        if einvoice.get("doc_no"):
            refs.add(normalize_invoice_number(einvoice["doc_no"]))
        refs.discard("")
        uploaded_invoices.append({
            "file": doc.name,
            "document_id": doc.reference,
            "issuer": doc.issuer,
            "hash": doc.digest,
            "refs": refs,
            "seller_gstin": _clean_text(einvoice.get("seller_gstin", ""), limit=32).upper(),
        })

    matched = []
    missing_from_uploads = []
    matched_upload_hashes = set()

    for entry in in_period:
        norm_no = entry["normalized_number"]
        entry_gstin = entry["supplier_gstin"] if GSTIN_RE.match(entry["supplier_gstin"]) else ""
        found = None
        gstin_conflict = False
        for inv in uploaded_invoices:
            if norm_no not in inv["refs"]:
                continue
            inv_gstin = inv["seller_gstin"] if GSTIN_RE.match(inv["seller_gstin"]) else ""
            if entry_gstin and inv_gstin and entry_gstin != inv_gstin:
                gstin_conflict = True
                continue
            found = inv
            break
        if found is not None:
            matched_upload_hashes.add(found["hash"])
            matched.append({
                "invoice_number": entry["invoice_number"],
                "invoice_date": entry["invoice_date"].isoformat(),
                "supplier_gstin": entry["supplier_gstin"],
                "supplier_name": entry["supplier_name"],
                "invoice_value": entry["invoice_value"],
                "uploaded_file": found["file"],
                "uploaded_document_id": found["document_id"],
                "uploaded_hash": found["hash"],
            })
        else:
            reason = (
                "Invoice number matched an uploaded file, but the supplier GSTIN disagrees with the e-invoice QR."
                if gstin_conflict else
                "Listed in GSTR-2B for this period, but no matching purchase invoice was uploaded."
            )
            missing_from_uploads.append({
                "invoice_number": entry["invoice_number"],
                "invoice_date": entry["invoice_date"].isoformat(),
                "supplier_gstin": entry["supplier_gstin"],
                "supplier_name": entry["supplier_name"],
                "invoice_value": entry["invoice_value"],
                "reason": reason,
            })

    missing_from_gstr2b = []
    for inv in uploaded_invoices:
        if inv["hash"] not in matched_upload_hashes:
            missing_from_gstr2b.append({
                "uploaded_file": inv["file"],
                "uploaded_document_id": inv["document_id"],
                "uploaded_issuer": inv["issuer"],
                "uploaded_hash": inv["hash"],
                "reason": "Uploaded purchase invoice is not listed in GSTR-2B (possible unregistered/composition supplier or filing timing difference).",
            })

    return {
        "file": register["file"],
        "hash": register["hash"],
        "format": register["format"],
        "total_entries": len(register["entries"]),
        "in_period_entries": len(in_period),
        "outside_period_entries": outside_period,
        "skipped_rows": register["skipped_rows"],
        "matched_count": len(matched),
        "missing_from_uploads_count": len(missing_from_uploads),
        "missing_from_gstr2b_count": len(missing_from_gstr2b),
        "matched": matched,
        "missing_from_uploads": missing_from_uploads,
        "missing_from_gstr2b": missing_from_gstr2b,
        "note": "GSTR-2B cross-checks purchase invoice coverage only. It never creates or modifies stock quantities.",
    }
