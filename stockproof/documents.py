"""Extract auditable rows from CSV, text, PDF and photographed documents."""

import csv
import hashlib
import io
import os
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import lru_cache
from pathlib import PurePath
from statistics import median
from threading import Lock

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .readers import check_einvoice, compare_passes, decode_qr_tokens, enhance_for_ocr, ocr_pass_count


KINDS = {"opening": "Opening count", "invoice": "Purchase invoice", "sale": "Sales record", "return": "Supplier return"}
EXTENSIONS = {".csv", ".txt", ".pdf", ".png", ".jpg", ".jpeg"}
MAX_FILE_BYTES = 6 * 1024 * 1024
MAX_PAGES = 8
MAX_ROWS = 500
MAX_PIXELS = 20_000_000
OCR_LOCK = Lock()
OCR_THRESHOLD = 0.84

IDENTITY = re.compile(r"^(doc(?:ument)?\s*(?:id|no\.?)|invoice\s*(?:no\.?|#)|reference|ref)[\s:#-]+(.+)$", re.I)
ISSUER = re.compile(r"^(issuer|supplier|store|merchant)\s*:\s*(.+)$", re.I)
DATE = re.compile(r"^(?:document\s+|invoice\s+)?date[\s:]+(.+)$", re.I)
UNIT_PATTERN = r"cartons?|ctns?|cases?|box(?:es)?|bx|packs?|packets?|pkts?|pieces?|pcs?|nos?|units?|bottles?|btls?|bags?|pouch(?:es)?|pchs?|jars?|tins?|tubes?|sachets?"
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalize_indic_digits(value):
    return value.translate(DEVANAGARI_DIGITS) if isinstance(value, str) else value
SERIAL_CELL = re.compile(r"^\d{1,3}[.)]?$")
HSN_CELL = re.compile(r"^\d{4,8}$")
COST_CELL = re.compile(r"^(?:Rs\.?|INR|\u20b9)\s*\d[\d,]*(?:\.\d{1,2})?$", re.I)
FACTOR_PHRASE = re.compile(
    r"^(?:[xX]\s*|pack\s+of\s+|\(\s*)?(\d[\d,]*)(?:\s*(?:/\s*(?:ctn|carton|box|case)|(?:units|packs|packets|pieces|pcs|bottles|bags|pouches|jars|tins|tubes|sachets)(?:\s+(?:each|per\s+\w+))?))?\)?$",
    re.I,
)
NATURAL_ROW = re.compile(
    rf"^(?:\d{{1,3}}[.)]\s+)?(.+?)\s+(\d[\d,.]*)\s+({UNIT_PATTERN})"
    r"(?:\s+(?:(?:[xX]\s*|pack\s+of\s+|\(\s*)(\d[\d,]*)(?:\s*(?:/\s*(?:ctn|carton|box|case)|(?:units|packs|packets|pieces|pcs|bottles|bags|pouches|jars|tins|tubes|sachets)(?:\s+(?:each|per\s+\w+))?))?\)?|(\d[\d,]*)(?:\s+(?:units|packs|pieces|pouches|jars|tins|tubes|sachets)(?:\s+(?:each|per\s+\w+))?)?))?"
    r"(?:\s+(?:Rs\.?|INR|\u20b9)\s*(\d[\d,]*(?:\.\d{1,2})?))?$",
    re.I,
)
TABLE_HEADER = re.compile(
    r"^(?:(?:s\.?\s*no\.?|sr\.?\s*no\.?|sl\.?\s*no\.?|#|no\.?)[|\s]*)?(?:item|product|description|particulars|sku)\b.*\b(?:qty|quantity)\b",
    re.I,
)
MOVEMENT_TITLE = re.compile(r"^(?:supplier return|goods return(?:ed)?(?: to supplier)?|stock returned)\b", re.I)
TITLE_KINDS = {"opening": re.compile(r"^(?:opening count|physical stock count)\b", re.I),
               "invoice": re.compile(r"^(?:purchase invoice|tax invoice)\b", re.I),
               "sale": re.compile(r"^(?:sales export|sales record)\b", re.I), "return": MOVEMENT_TITLE}


FILENAME_KINDS = (
    ("opening", re.compile(r"opening|count", re.I)),
    ("return", re.compile(r"return|rtn", re.I)),
    ("sale", re.compile(r"sale|pos", re.I)),
    ("invoice", re.compile(r"invoice|inv|purchase|bill", re.I)),
)
ID_PREFIX_KINDS = (
    ("opening", re.compile(r"^(?:open|op|cnt)\b", re.I)),
    ("return", re.compile(r"^(?:ret|rtn)\b", re.I)),
    ("sale", re.compile(r"^(?:pos|sale|sls)\b", re.I)),
    ("invoice", re.compile(r"^(?:inv|vg|bill|pur)\b", re.I)),
)
CSV_HEADER_ALIASES = {
    "invoice_no": "document_id", "invoice_id": "document_id", "bill_no": "document_id",
    "voucher_no": "document_id", "doc_id": "document_id", "ref_no": "document_id",
    "supplier": "issuer", "vendor": "issuer", "party_name": "issuer", "store": "issuer", "merchant": "issuer",
    "bill_date": "date", "invoice_date": "date", "txn_date": "date", "movement_date": "date", "voucher_date": "date",
    "item_name": "item", "product": "item", "product_name": "item", "particulars": "item", "description": "item",
    "qty": "quantity", "billed_qty": "quantity", "actual_qty": "quantity", "invoiced_qty": "quantity",
    "uom": "unit", "unit_name": "unit",
    "pack_size": "units_per_pack", "pack_factor": "units_per_pack", "per_pack": "units_per_pack",
    "rate": "unit_cost", "unit_price": "unit_cost", "cost_per_unit": "unit_cost", "price": "unit_cost",
    "item_code": "sku", "product_code": "sku",
    "movement_type": "movement", "txn_type": "movement",
}


def normalize_csv_headers(raw_headers):
    normalized = []
    for name in (raw_headers or []):
        key = re.sub(r"[\s-]+", "_", name.strip().lower()).strip("_")
        normalized.append(CSV_HEADER_ALIASES.get(key, key))
    return normalized


class DocumentError(ValueError):
    """Document input must be corrected before it can support a quantity."""


@dataclass(frozen=True)
class SourceLine:
    page: int
    line: int
    text: str
    method: str
    confidence: float | None = None
    bounds: tuple[int, int, int, int] | None = None
    image_size: tuple[int, int] | None = None
    reader: str | None = None


@dataclass(frozen=True)
class Movement:
    item: str
    quantity: str
    unit: str
    factor: str
    sku: str
    day: date
    source: SourceLine
    unit_cost: str = ""


@dataclass
class Document:
    name: str
    kind: str
    digest: str
    reference: str = ""
    issuer: str = ""
    rows: list[Movement] = field(default_factory=list)
    issues: list[tuple[str, SourceLine | None]] = field(default_factory=list)
    einvoice: dict | None = None


DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y")


def parse_date(value):
    value = normalize_indic_digits(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise DocumentError("Use an ISO date or an Indian day/month/year date.")


def check_upload(name, kind, content):
    if (not isinstance(name, str) or not name.strip() or len(name) > 160
            or PurePath(name.replace("\\", "/")).name != name
            or any(unicodedata.category(char) in {"Cc", "Cf", "Cs", "Co", "Cn"} for char in name)):
        raise DocumentError("Use a filename without folders, control or invisible formatting characters.")
    if not isinstance(kind, str) or kind not in KINDS:
        raise DocumentError("Choose a supported document type.")
    suffix = PurePath(name).suffix.lower()
    if suffix not in EXTENSIONS:
        raise DocumentError("Use CSV, TXT, PDF, PNG or JPEG files.")
    if not 0 < len(content) <= MAX_FILE_BYTES:
        raise DocumentError("Each document must contain data and be no larger than 6 MB.")
    return suffix


@lru_cache(maxsize=1)
def ocr_engine():
    from rapidocr import RapidOCR

    return RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 2,
                            "EngineConfig.onnxruntime.inter_op_num_threads": 1})


_DEFAULT_OCR_ENGINE = ocr_engine
_LINE_CACHE = OrderedDict()
_QR_CACHE = OrderedDict()
_CACHE_LIMIT = 64


def _cache_enabled():
    return ocr_engine is _DEFAULT_OCR_ENGINE and os.environ.get("STOCKPROOF_OCR_CACHE", "1").strip() != "0"


def _cache_get(cache, key):
    with OCR_LOCK:
        value = cache.get(key)
        if value is not None:
            cache.move_to_end(key)
        return value


def _cache_put(cache, key, value):
    with OCR_LOCK:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > _CACHE_LIMIT:
            cache.popitem(last=False)


def _ocr_result(engine, image):
    from rapidocr.inference_engine.onnxruntime.main import ONNXRuntimeError

    try:
        return engine(np.asarray(image)[:, :, ::-1].copy()), image
    except (ONNXRuntimeError, MemoryError):
        image = image.copy()
        image.thumbnail((900, 900))
        return engine(np.asarray(image)[:, :, ::-1].copy()), image


def _group_lines(result, image, page):
    if result.txts is None or not len(result.txts) or result.scores is None or result.boxes is None:
        return []
    spans = []
    for polygon, value, score in zip(result.boxes, result.txts, result.scores):
        xs, ys = zip(*polygon)
        spans.append(((min(ys) + max(ys)) / 2, min(xs), min(ys), max(xs), max(ys), value, float(score)))
    tolerance = max(4, median(span[4] - span[2] for span in spans) * 0.55)
    groups = []
    for span in sorted(spans):
        if groups and abs(span[0] - groups[-1][0][0]) <= tolerance:
            groups[-1].append(span)
        else:
            groups.append([span])
    img_size = (image.width, image.height)
    lines = []
    for number, group in enumerate(groups, start=1):
        group.sort(key=lambda span: span[1])
        snippet = "  ".join(span[5] for span in group)
        bounds = (int(min(span[1] for span in group)), int(min(span[2] for span in group)),
                  int(max(span[3] for span in group)), int(max(span[4] for span in group)))
        lines.append(SourceLine(page, number, snippet, "OCR", min(span[6] for span in group), bounds, img_size))
    return lines


def image_lines(image, page):
    from rapidocr.inference_engine.onnxruntime.main import ONNXRuntimeError

    if image.width * image.height > MAX_PIXELS:
        raise DocumentError("Image exceeds 20 megapixels. Resize or crop it and try again.")
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((2300, 2300))
    try:
        with OCR_LOCK:
            engine = ocr_engine()
            result, used = _ocr_result(engine, image)
            primary = _group_lines(result, used, page)
            if ocr_pass_count() < 2:
                return [replace(line, reader="RapidOCR single pass") for line in primary]
            enhanced = enhance_for_ocr(used)
            second_result, second_used = _ocr_result(engine, enhanced)
            secondary = _group_lines(second_result, second_used, page) if second_used.size == used.size else []
    except (ONNXRuntimeError, MemoryError) as exc:
        raise DocumentError("OCR could not read this image. Try a smaller image or a text export.") from exc
    if not primary and secondary:
        return [replace(line, method="OCR", reader="RapidOCR enhanced pass only") for line in secondary]
    return [replace(line, reader=label) for line, label in compare_passes(primary, secondary)]


def optical_pdf_page(data, index):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[index]
        try:
            width, height = page.get_size()
            if width <= 0 or height <= 0:
                raise DocumentError("The scanned page has no readable dimensions.")
            bitmap = page.render(scale=min(3.0, 2200 / max(width, height)))
            try:
                return image_lines(bitmap.to_pil(), index + 1)
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        pdf.close()


def text_lines(name, data, suffix):
    if suffix in {".png", ".jpg", ".jpeg", ".pdf"} and _cache_enabled():
        cache_key = (hashlib.sha256(data).hexdigest(), suffix, ocr_pass_count())
        cached = _cache_get(_LINE_CACHE, cache_key)
        if cached is not None:
            return list(cached)
    else:
        cache_key = None
    if suffix in {".png", ".jpg", ".jpeg"}:
        try:
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
                lines = image_lines(image, 1)
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
            raise DocumentError("This image could not be opened as PNG or JPEG.") from exc
        if cache_key is not None:
            _cache_put(_LINE_CACHE, cache_key, tuple(lines))
        return lines
    if suffix == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise DocumentError("The PDF is locked. Upload a readable copy.")
            if len(reader.pages) > MAX_PAGES:
                raise DocumentError("PDFs are limited to 8 pages. Upload selected pages.")
            lines = []
            for index, page in enumerate(reader.pages):
                body = page.extract_text(extraction_mode="layout") or ""
                if body.strip():
                    lines.extend(line for line in enumerate_text(body, index + 1, "PDF text"))
                else:
                    optical = optical_pdf_page(data, index)
                    lines.extend(optical or [SourceLine(index + 1, 1, "Page unreadable", "OCR", 0.0)])
            if cache_key is not None:
                _cache_put(_LINE_CACHE, cache_key, tuple(lines))
            return lines
        except DocumentError:
            raise
        except (PdfReadError, ValueError, OSError, RuntimeError, TypeError, IndexError) as exc:
            raise DocumentError(f"Could not read {name} as a PDF.") from exc
    return enumerate_text(data.decode("utf-8-sig"), 1, "Text")


MAX_LINE_CHARS = 500


def enumerate_text(body, page, method):
    lines = []
    for i, line in enumerate(body.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        if len(stripped) > MAX_LINE_CHARS:
            stripped = stripped[:MAX_LINE_CHARS]
            lines.append(SourceLine(page, i, stripped, method, 0.0, reader="Line truncated over 500 characters"))
            continue
        lines.append(SourceLine(page, i, stripped, method))
    return lines


def _clean_factor_token(value):
    cleaned = normalize_indic_digits(value).strip()
    if not cleaned:
        return ""
    match = FACTOR_PHRASE.fullmatch(cleaned)
    return match.group(1) if match else cleaned


def parse_columns(text):
    text = normalize_indic_digits(text)
    cells = [cell.strip() for cell in text.split("|")] if "|" in text else re.split(r"\s{2,}|\t+", text.strip())
    if len(cells) >= 4 and SERIAL_CELL.fullmatch(cells[0]) and (
        re.fullmatch(UNIT_PATTERN, cells[3], re.I)
        or (len(cells) >= 5 and HSN_CELL.fullmatch(cells[2]) and re.fullmatch(UNIT_PATTERN, cells[4], re.I))
    ):
        cells = cells[1:]
    if (len(cells) >= 4 and HSN_CELL.fullmatch(cells[1])
            and not re.fullmatch(UNIT_PATTERN, cells[2], re.I)
            and re.fullmatch(UNIT_PATTERN, cells[3], re.I)):
        cells = [cells[0], *cells[2:]]
    if len(cells) >= 3 and re.fullmatch(UNIT_PATTERN, cells[2], re.I):
        if len(cells) >= 4 and COST_CELL.fullmatch(cells[3]):
            return cells[0], cells[1], cells[2], "", cells[3]
        factor = _clean_factor_token(cells[3]) if len(cells) > 3 else ""
        raw_cost = cells[4] if len(cells) > 4 else ""
        cost = raw_cost if re.search(r"\d", raw_cost) else ""
        return cells[0], cells[1], cells[2], factor, cost
    match = NATURAL_ROW.fullmatch(" ".join(text.split()))
    if not match:
        return None
    item, qty, unit, phrased_factor, plain_factor, cost = match.groups()
    return item, qty, unit, phrased_factor or plain_factor or "", cost or ""


def _split_metadata_segments(text):
    parts = [p.strip() for p in re.split(r"\s{2,}|\s*\|\s*", text) if p.strip()]
    if len(parts) > 1 and sum(bool(IDENTITY.match(p) or ISSUER.match(p) or DATE.match(p)) for p in parts) >= 2:
        return parts
    return [text]


def parse_text(document, lines):
    day = None
    in_table = False
    physical_return = False
    for line in lines:
        if line.reader == "Line truncated over 500 characters":
            document.issues.append(("This line is longer than 500 characters and was not read. Split the source into normal rows.", line))
            continue
        raw_text = unicodedata.normalize("NFKC", line.text).strip()
        if line.confidence is not None and line.confidence < OCR_THRESHOLD:
            document.issues.append(("Low OCR confidence. Upload a clearer source before counting this line.", line))
            continue
        if line.reader == "RapidOCR two passes disagree":
            document.issues.append(("Two OCR reads of this line produced different numbers. Upload a clearer source before counting this line.", line))
            continue
        segments = _split_metadata_segments(raw_text) if not in_table else [raw_text]
        for text in segments:
            if match := IDENTITY.match(text):
                value = match[2].strip()
                if document.reference and value.casefold() != document.reference.casefold():
                    raise DocumentError("Multiple document IDs appear in one file. Upload each document separately.")
                document.reference = value
            elif match := ISSUER.match(text):
                value = match[2].strip()
                if document.issuer and value.casefold() != document.issuer.casefold():
                    raise DocumentError("Multiple issuers appear in one file. Upload each document separately.")
                document.issuer = value
            elif match := DATE.match(text):
                day = parse_date(match[1])
            elif title_kind := next((kind for kind, title in TITLE_KINDS.items() if title.match(text)), None):
                if title_kind != document.kind:
                    raise DocumentError("The source title conflicts with the selected document type.")
                physical_return = physical_return or title_kind == "return"
            elif TABLE_HEADER.match(text):
                in_table = True
            elif re.fullmatch(r"[-_= |]+", text):
                continue
            elif re.fullmatch(r"page\s+\d+(?:\s*(?:of|/)\s*\d+)?|continued(?:\s+on\s+(?:next\s+)?page(?:\s+\d+)?)?\.?|.*\((?:continued|contd\.?)\)", text, re.I):
                continue
            elif re.match(r"^(?:sub\s*total|total|grand\s+total|taxable\s+(?:value|amount)|(?:cgst|sgst|igst)\b|net\s+(?:payable|amount)|amount\s+in\s+words|remarks?|declaration|terms?|notes?)\b", text, re.I):
                in_table = False
            elif in_table and (row := parse_columns(text)):
                item, quantity, unit, factor, unit_cost = row
                if day is None:
                    document.issues.append(("This row has no preceding document date.", line))
                else:
                    document.rows.append(Movement(item, quantity, unit, factor, "", day, line, unit_cost))
            elif in_table or re.search(r"\d\s+[a-z]+\s*$", text, re.I):
                document.issues.append(("Could not read an item, quantity and unit from this line.", line))

    if document.kind == "return" and not physical_return:
        raise DocumentError("Return papers must identify a physical supplier return. A credit note alone is insufficient.")


def parse_csv(document, data):
    source = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(source), strict=True)
    required = {"document_id", "issuer", "date", "item", "quantity", "unit"}
    headers = normalize_csv_headers(reader.fieldnames)
    if not required.issubset(headers) or len(headers) != len(set(headers)):
        raise DocumentError("CSV needs unique document_id, issuer, date, item, quantity and unit headers.")
    reader.fieldnames = headers
    for row in reader:
        if len(document.rows) + len(document.issues) >= MAX_ROWS:
            raise DocumentError("Limit documents to 500 rows per file.")
        line = SourceLine(1, reader.line_num, " | ".join(f"{key}={value or ''}" for key, value in row.items() if key), "CSV")
        if None in row or any(row[key] is None for key in required):
            document.issues.append(("Column count does not match the CSV header.", line))
            continue
        reference, issuer = row["document_id"].strip(), row["issuer"].strip()
        if (not reference or not issuer or (document.reference and reference.casefold() != document.reference.casefold())
                or (document.issuer and issuer.casefold() != document.issuer.casefold())):
            raise DocumentError("Each CSV file needs one consistent issuer and document ID.")
        document.reference, document.issuer = reference, issuer
        if document.kind == "return" and (row.get("movement") or "").strip().lower() != "supplier_return":
            document.issues.append(("A physical return CSV row requires movement=supplier_return.", line))
            continue
        try:
            day = parse_date(row["date"])
        except DocumentError as exc:
            document.issues.append((str(exc), line))
            continue
        document.rows.append(Movement(
            row["item"], row["quantity"], row["unit"], row.get("units_per_pack") or "",
            row.get("sku") or "", day, line, (row.get("unit_cost") or "").strip(),
        ))


class Extractor:
    """Common interface for StockProof document extractors."""

    name = "base"
    extensions = frozenset()

    def can_handle(self, suffix):
        return suffix in self.extensions

    def extract(self, document, data):
        raise NotImplementedError


class CsvExtractor(Extractor):
    name = "csv"
    extensions = frozenset({".csv"})

    def extract(self, document, data):
        parse_csv(document, data)


class TextExtractor(Extractor):
    name = "text"
    extensions = frozenset({".txt"})

    def extract(self, document, data):
        lines = text_lines(document.name, data, ".txt")
        if len(lines) > MAX_ROWS * 3:
            raise DocumentError("This document has too many lines. Split the source into smaller files.")
        parse_text(document, lines)


class PdfExtractor(Extractor):
    name = "pdf"
    extensions = frozenset({".pdf"})

    def extract(self, document, data):
        lines = text_lines(document.name, data, ".pdf")
        if len(lines) > MAX_ROWS * 3:
            raise DocumentError("This document has too many lines. Split the source into smaller files.")
        parse_text(document, lines)
        check_einvoice(document, qr_tokens_for(data, ".pdf"))


def apply_llm_extraction_to_document(document, llm_res):
    """Populate a Document from a verified Vision/Text LLM extraction without weakening validation."""
    ext = (llm_res or {}).get("extracted")
    if not isinstance(ext, dict):
        return False
    provider = llm_res.get("provider") or "llm"
    model = llm_res.get("model") or "vlm"
    mode = llm_res.get("mode") or "vision+ocr"
    doc_id = ext.get("document_id") or document.reference
    issuer = ext.get("issuer") or document.issuer
    doc_date_str = ext.get("document_date")
    day = None
    if doc_date_str:
        try:
            day = parse_date(doc_date_str)
        except DocumentError:
            day = None
    items = ext.get("items") or []
    if not doc_id or not issuer or not day or not items:
        return False

    recovered_rows = []
    for idx, item in enumerate(items[:MAX_ROWS], start=1):
        name = item.get("item") or ""
        qty = item.get("quantity") or ""
        unit = item.get("unit") or ""
        if not name or not qty or not unit:
            continue
        excerpt = item.get("source_excerpt") or f"{name} | {qty} {unit}"
        corroborated = bool(item.get("ocr_corroborated", False))
        reader_trace = (
            f"Vision LLM ({provider}:{model}, {mode}) + OCR corroborated"
            if corroborated else
            f"Vision LLM ({provider}:{model}, {mode}; OCR uncorroborated)"
        )
        src = SourceLine(
            page=1,
            line=idx,
            text=excerpt[:500],
            method=f"Vision LLM ({provider})",
            confidence=item.get("confidence"),
            reader=reader_trace,
        )
        recovered_rows.append(Movement(
            item=name,
            quantity=qty,
            unit=unit,
            factor=item.get("units_per_pack") or "",
            sku=item.get("sku") or "",
            day=day,
            source=src,
            unit_cost=item.get("unit_cost") or "",
        ))
    if not recovered_rows:
        return False
    document.reference = doc_id
    document.issuer = issuer
    document.rows = recovered_rows
    document.issues = []
    return True


_LLM_DOC_CACHE = OrderedDict()
_allow_cloud_llm_flag = False


class ImageOcrExtractor(Extractor):
    name = "image_ocr"
    extensions = frozenset({".png", ".jpg", ".jpeg"})

    def extract(self, document, data):
        suffix = PurePath(document.name).suffix.lower()
        ocr_lines = []
        local_error = None
        try:
            ocr_lines = text_lines(document.name, data, suffix)
            if len(ocr_lines) > MAX_ROWS * 3:
                raise DocumentError("This document has too many lines. Split the source into smaller files.")
            parse_text(document, ocr_lines)
        except DocumentError as exc:
            local_error = exc

        use_llm = os.environ.get("STOCKPROOF_OCR_LLM_FALLBACK") == "1" and _allow_cloud_llm_flag
        needs_llm = local_error is not None or not document.rows or bool(document.issues)
        if use_llm and needs_llm:
            from .llm_vision import extract_scan_with_llm

            ocr_text = "\n".join(line.text for line in ocr_lines)
            cache_key = (hashlib.sha256(data).hexdigest(), suffix) if _cache_enabled() else None
            llm_res = _cache_get(_LLM_DOC_CACHE, cache_key) if cache_key is not None else None
            if llm_res is None:
                llm_res = extract_scan_with_llm(document.name, data, ocr_text=ocr_text)
                if cache_key is not None and llm_res and llm_res.get("extracted"):
                    _cache_put(_LLM_DOC_CACHE, cache_key, llm_res)
            if llm_res and llm_res.get("extracted") and apply_llm_extraction_to_document(document, llm_res):
                local_error = None

        if local_error is not None:
            raise local_error
        check_einvoice(document, qr_tokens_for(data, suffix))


def qr_tokens_for(data, suffix):
    """Decode QR payloads from an image or the first page of a PDF. Failures return no tokens."""
    cache_key = (hashlib.sha256(data).hexdigest(), suffix) if _cache_enabled() else None
    if cache_key is not None:
        cached = _cache_get(_QR_CACHE, cache_key)
        if cached is not None:
            return list(cached)
    tokens = []
    try:
        if suffix in {".png", ".jpg", ".jpeg"}:
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
                if image.width * image.height > MAX_PIXELS:
                    return []
                tokens = decode_qr_tokens(ImageOps.exif_transpose(image).convert("RGB"))
        elif suffix == ".pdf":
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(data)
            try:
                page = pdf[0]
                try:
                    width, height = page.get_size()
                    bitmap = page.render(scale=min(3.0, 2200 / max(width, height, 1)))
                    try:
                        tokens = decode_qr_tokens(bitmap.to_pil())
                    finally:
                        bitmap.close()
                finally:
                    page.close()
            finally:
                pdf.close()
    except (OSError, ValueError, RuntimeError, UnidentifiedImageError, Image.DecompressionBombError):
        return []
    if cache_key is not None:
        _cache_put(_QR_CACHE, cache_key, tuple(tokens))
    return tokens


EXTRACTORS = (CsvExtractor(), TextExtractor(), PdfExtractor(), ImageOcrExtractor())


def get_extractor(suffix):
    for extractor in EXTRACTORS:
        if extractor.can_handle(suffix):
            return extractor
    raise DocumentError("Use CSV, TXT, PDF, PNG or JPEG files.")


def _kind_from_text_lines(lines):
    for line in lines[:25]:
        text = line.text.strip()
        for kind, pattern in TITLE_KINDS.items():
            if pattern.match(text):
                return kind, f"Matched document title on line {line.line}"
    for line in lines[:25]:
        match = IDENTITY.match(line.text.strip())
        if match:
            ref = match[2].strip()
            for kind, pattern in ID_PREFIX_KINDS:
                if pattern.match(ref):
                    return kind, f"Matched document ID prefix {ref}"
    return None, ""


def _kind_from_filename(name):
    for kind, pattern in FILENAME_KINDS:
        if pattern.search(name):
            return kind
    return None


def _date_from_text_lines(lines):
    latest = None
    for line in lines[:25]:
        match = DATE.match(line.text.strip())
        if match:
            try:
                day = parse_date(match[1])
                if latest is None or day > latest:
                    latest = day
            except DocumentError:
                continue
    return latest.isoformat() if latest else None


def detect_document_kind(name, data, *, allow_ocr=False):
    """Detect document kind and latest document date from content first, falling back to filename."""
    suffix = check_upload(name, "invoice", data)
    doc_date = None
    try:
        if suffix == ".csv":
            reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), strict=True)
            headers = normalize_csv_headers(reader.fieldnames)
            reader.fieldnames = headers
            first_ref = ""
            is_return = False
            latest_day = None
            for idx, row in enumerate(reader):
                if idx >= 50:
                    break
                if (row.get("movement") or "").strip().lower() == "supplier_return":
                    is_return = True
                if not first_ref and row.get("document_id"):
                    first_ref = row["document_id"].strip()
                raw_date = (row.get("date") or "").strip()
                if raw_date:
                    try:
                        parsed = parse_date(raw_date)
                        if latest_day is None or parsed > latest_day:
                            latest_day = parsed
                    except DocumentError:
                        pass
            doc_date = latest_day.isoformat() if latest_day else None
            if is_return:
                return {"kind": "return", "method": "content", "detail": "Found movement=supplier_return in CSV.",
                        "document_date": doc_date}
            if first_ref:
                for kind, pattern in ID_PREFIX_KINDS:
                    if pattern.match(first_ref):
                        return {"kind": kind, "method": "content", "detail": f"Matched CSV document_id {first_ref}.",
                                "document_date": doc_date}
        elif suffix == ".txt":
            lines = enumerate_text(data.decode("utf-8-sig"), 1, "Text")
            doc_date = _date_from_text_lines(lines)
            kind, detail = _kind_from_text_lines(lines)
            if kind:
                return {"kind": kind, "method": "content", "detail": detail, "document_date": doc_date}
        elif suffix == ".pdf":
            reader = PdfReader(io.BytesIO(data))
            if not reader.is_encrypted and reader.pages:
                body = reader.pages[0].extract_text(extraction_mode="layout") or ""
                if body.strip():
                    lines = enumerate_text(body, 1, "PDF text")
                elif allow_ocr:
                    lines = optical_pdf_page(data, 0)
                else:
                    lines = []
                doc_date = _date_from_text_lines(lines)
                kind, detail = _kind_from_text_lines(lines)
                if kind:
                    return {"kind": kind, "method": "content", "detail": detail, "document_date": doc_date}
        elif suffix in {".png", ".jpg", ".jpeg"} and allow_ocr:
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
                lines = image_lines(image, 1)
            doc_date = _date_from_text_lines(lines)
            kind, detail = _kind_from_text_lines(lines)
            if kind:
                return {"kind": kind, "method": "content", "detail": detail, "document_date": doc_date}
    except (DocumentError, UnicodeDecodeError, csv.Error, PdfReadError, OSError, UnidentifiedImageError,
            Image.DecompressionBombError, ValueError, RuntimeError):
        pass

    fallback = _kind_from_filename(name)
    if fallback:
        return {"kind": fallback, "method": "filename", "detail": "Matched filename hint.", "document_date": doc_date}
    return {"kind": None, "method": "unknown", "detail": "Could not infer document type.", "document_date": doc_date}


def parse_document(name, kind, data, *, extractor=None, allow_cloud_llm=False):
    global _allow_cloud_llm_flag
    _allow_cloud_llm_flag = allow_cloud_llm
    suffix = check_upload(name, kind, data)
    document = Document(name, kind, hashlib.sha256(data).hexdigest())
    active = extractor or get_extractor(suffix)
    try:
        active.extract(document, data)
        if not document.reference or not document.issuer:
            raise DocumentError("A readable document ID and issuer are required before counting quantities.")
        if len(document.rows) > MAX_ROWS:
            raise DocumentError("Limit documents to 500 rows per file.")
        if not document.rows and not document.issues:
            document.issues.append(("No item rows found. Include item, quantity and unit columns.", None))
    except UnicodeDecodeError as exc:
        raise DocumentError("Save CSV and TXT files as UTF-8 and try again.") from exc
    except csv.Error as exc:
        raise DocumentError("Could not read this CSV. Check separators and quoted fields.") from exc
    return document
