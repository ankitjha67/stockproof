"""Keep StockProof cases as sealed, append-only report versions in a local SQLite vault."""

import csv
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import unicodedata
import uuid
import zipfile
from contextlib import closing
from datetime import date as Date, datetime, timedelta, timezone
from pathlib import Path, PurePath
from threading import Lock

from .catalog import ItemMatcher, load_catalog, normalized
from .documents import DocumentError, KINDS, check_upload, normalize_indic_digits, parse_date, parse_document
from .gstr2b import validate_gstr2b_upload
from .rag import build_rag_citations, build_rag_chunks, retrieve_rag
from .reconcile import reconcile
from .redact import REDACTION_CATEGORIES, redact_pii


SEAL_SCHEMA = 1
MAX_BUNDLE_FILES = 50
MAX_BUNDLE_ENTRIES = 80
MAX_BUNDLE_UNCOMPRESSED = 96 * 1024 * 1024
MAX_VERIFY_BYTES = 4 * 1024 * 1024
MAX_IMPORTED_COMMENTS = 200
MAX_CASES = 100
MAX_VERSIONS = 50
MAX_SCAN_EXTRACTIONS = 500
ACTOR = "local-owner"
CASE_ID = re.compile(r"[0-9a-f]{32}")
HEX64 = re.compile(r"[0-9a-f]{64}")
MAX_SHOPS = 10
MAX_LEDGER_ENTRIES = 500
MAX_SHOP_ALIASES = 200
MAX_SHARES_PER_CASE = 20
MAX_SHARE_HOURS = 720
MAX_COMMENTS_PER_SHARE = 200
SHARE_DECISIONS = {"accepted", "queried"}
WORKSPACE_SUBJECT_ID = "0" * 32
CONSENT_PURPOSES = {"claim_evidence_share", "cover_check_signal", "ledger_retention", "cloud_llm_extraction"}
CONSENT_PURPOSE_DETAILS = {
    "claim_evidence_share": "Share a pinned sealed report version with an insurance surveyor via an expiring read-only link.",
    "cloud_llm_extraction": "Send document scan images and local OCR lines to configured Vision/Text LLM APIs with zero-retention headers for structured extraction only.",
    "cover_check_signal": "Compute documented stock valuation at invoice unit cost against policy sum insured locally.",
    "ledger_retention": "Retain weekly purchase and sales records in the local on-device SQLite shop ledger.",
}
CONSENT_NOTICE_VERSION = "dpdp-v1"
MAX_SUM_INSURED = 1_000_000_000
COST_PATTERN = re.compile(r"^(?:\d{1,7}|\d{1,3}(?:,\d{3}){1,2}|\d{1,2}(?:,\d{2}){1,2},\d{3})(?:\.\d{1,2})?$", re.ASCII)
COVER_NOTICE = (
    "Evidence-based estimate at documented invoice cost. Review your sum insured "
    "with your insurance broker; this is not insurance advice or a claim valuation."
)
HISTORY_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".pdf": "application/pdf",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _media_meta_for_name(file_name):
    suffix = PurePath(str(file_name or "")).suffix.lower()
    return HISTORY_MEDIA_TYPES.get(suffix, "application/octet-stream"), suffix in {".png", ".jpg", ".jpeg"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS blobs (hash TEXT PRIMARY KEY, size INTEGER NOT NULL, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS versions (
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE, number INTEGER NOT NULL,
    created_at TEXT NOT NULL, actor TEXT NOT NULL, inputs TEXT NOT NULL, report TEXT NOT NULL,
    seal TEXT NOT NULL, previous_seal TEXT, PRIMARY KEY (case_id, number));
CREATE INDEX IF NOT EXISTS versions_seal ON versions(seal);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, at TEXT NOT NULL, actor TEXT NOT NULL,
    action TEXT NOT NULL, detail TEXT NOT NULL, previous_hash TEXT, entry_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shops (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, catalog TEXT NOT NULL,
    sum_insured INTEGER, policy_number TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ledger_entries (
    id TEXT PRIMARY KEY, shop_id TEXT NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL, file_kind TEXT NOT NULL, file_hash TEXT NOT NULL,
    document_date TEXT NOT NULL, added_at TEXT NOT NULL, week TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ledger_by_shop ON ledger_entries(shop_id, document_date);
CREATE TABLE IF NOT EXISTS shares (
    token TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    version INTEGER NOT NULL, label TEXT, created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL, revoked_at TEXT, redact_pii INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS shares_by_case ON shares(case_id, created_at);
CREATE TABLE IF NOT EXISTS review_comments (
    id TEXT PRIMARY KEY, share_token TEXT NOT NULL REFERENCES shares(token) ON DELETE CASCADE,
    case_id TEXT NOT NULL, version INTEGER NOT NULL, row_id TEXT NOT NULL,
    decision TEXT NOT NULL, reviewer TEXT NOT NULL, comment TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS comments_by_share ON review_comments(share_token, created_at);
CREATE TABLE IF NOT EXISTS shop_aliases (
    id TEXT PRIMARY KEY, shop_id TEXT NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    alias TEXT NOT NULL, sku TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS aliases_by_shop ON shop_aliases(shop_id, created_at);
CREATE TABLE IF NOT EXISTS consents (
    id TEXT PRIMARY KEY, subject_id TEXT NOT NULL, subject_type TEXT NOT NULL,
    purpose TEXT NOT NULL, notice_version TEXT NOT NULL, granted_by TEXT NOT NULL,
    granted_at TEXT NOT NULL, withdrawn_at TEXT);
CREATE INDEX IF NOT EXISTS consents_by_subject ON consents(subject_id, granted_at);
CREATE TABLE IF NOT EXISTS scan_extractions (
    id TEXT PRIMARY KEY, file_hash TEXT NOT NULL, file_name TEXT NOT NULL,
    document_kind TEXT NOT NULL, document_id TEXT NOT NULL, document_date TEXT,
    issuer TEXT NOT NULL, issuer_gstin TEXT NOT NULL, buyer_name TEXT NOT NULL,
    invoice_total REAL, provider TEXT NOT NULL, model TEXT NOT NULL,
    extracted_json TEXT NOT NULL, ocr_text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS scans_by_created ON scan_extractions(created_at DESC);
CREATE TABLE IF NOT EXISTS soft_deleted (
    id TEXT PRIMARY KEY, table_name TEXT NOT NULL, record_id TEXT NOT NULL,
    record_title TEXT NOT NULL, record_data TEXT NOT NULL,
    deleted_at TEXT NOT NULL, expires_at TEXT NOT NULL, restored_at TEXT);
CREATE INDEX IF NOT EXISTS soft_deleted_by_table ON soft_deleted(table_name, deleted_at);
"""


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\uff1d", "\uff0b", "\uff0d", "\uff20")


def _safe_csv_cell(value, *, is_numeric=False):
    if value is None:
        return ""
    if is_numeric and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    text = str(value)
    if text.lstrip(" \u00a0").startswith(FORMULA_PREFIXES):
        return f"'{text}"
    return text


def format_stock_schedule_csv(report, title="", seal=None):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow([
        "case", "period_start", "period_end", "status", "seal_version", "seal_prefix",
        "sku", "product", "base_unit", "opening", "purchased", "sold", "returned",
        "supported_balance", "net_movement", "evidence_rows",
        "damaged", "salvageable", "undamaged",
    ])
    version = seal["version"] if seal else ""
    seal_prefix = seal["seal"][:16] if seal and seal.get("seal") else ""
    for item in report.get("stock", []):
        salv = item.get("salvage") or {}
        writer.writerow([
            _safe_csv_cell(title),
            _safe_csv_cell(report.get("start", "")),
            _safe_csv_cell(report.get("end", "")),
            _safe_csv_cell(report.get("status", "")),
            _safe_csv_cell(version, is_numeric=True),
            _safe_csv_cell(seal_prefix),
            _safe_csv_cell(item["sku"]),
            _safe_csv_cell(item["name"]),
            _safe_csv_cell(item["base_unit"]),
            _safe_csv_cell(item["opening"], is_numeric=True),
            _safe_csv_cell(item["purchases"], is_numeric=True),
            _safe_csv_cell(item["sales"], is_numeric=True),
            _safe_csv_cell(item["returns"], is_numeric=True),
            _safe_csv_cell(item["balance"], is_numeric=True),
            _safe_csv_cell(item["net"], is_numeric=True),
            _safe_csv_cell(len(item.get("evidence", [])), is_numeric=True),
            _safe_csv_cell(salv.get("damaged"), is_numeric=True),
            _safe_csv_cell(salv.get("salvageable"), is_numeric=True),
            _safe_csv_cell(salv.get("undamaged"), is_numeric=True),
        ])
    return buf.getvalue()


def redact_export(export):
    """Return a deep copy of an export with PII masked in every excerpt and free-text field.

    The seal block is kept so the registry lookup by seal still works, but the masked copy no
    longer hashes to that seal. `redacted` marks it so no client presents it as byte-exact.
    """
    masked = json.loads(json.dumps(export))

    def scrub_source(source):
        if isinstance(source, dict):
            for key in ("text", "issuer", "document_id", "file"):
                if isinstance(source.get(key), str):
                    source[key] = redact_pii(source[key])

    for item in masked.get("stock", []):
        for entry in item.get("evidence", []):
            scrub_source(entry.get("source"))
            if isinstance(entry.get("review_note"), str):
                entry["review_note"] = redact_pii(entry["review_note"])
        salv = item.get("salvage")
        if isinstance(salv, dict) and isinstance(salv.get("note"), str):
            salv["note"] = redact_pii(salv["note"])
    for bucket in ("review", "excluded"):
        for entry in masked.get(bucket, []):
            scrub_source(entry.get("source"))
            for key in ("review_note", "reason", "item"):
                if isinstance(entry.get(key), str):
                    entry[key] = redact_pii(entry[key])
    for check_item in masked.get("checklist", []):
        if isinstance(check_item, dict):
            for key in ("title", "detail"):
                if isinstance(check_item.get(key), str):
                    check_item[key] = redact_pii(check_item[key])
    for doc in masked.get("documents", []):
        for key in ("issuer", "document_id", "name"):
            if isinstance(doc.get(key), str):
                doc[key] = redact_pii(doc[key])
        einvoice = doc.get("einvoice")
        if isinstance(einvoice, dict):
            einvoice["seller_gstin"] = "[REDACTED-GSTIN]" if einvoice.get("seller_gstin") else ""
            einvoice["irn"] = "[REDACTED-IRN]" if einvoice.get("irn") else ""
    seal_block = masked.get("seal")
    if isinstance(seal_block, dict):
        if isinstance(seal_block.get("title"), str):
            seal_block["title"] = redact_pii(seal_block["title"])
        inputs_block = seal_block.get("inputs")
        if isinstance(inputs_block, dict):
            if isinstance(inputs_block.get("catalog"), str):
                inputs_block["catalog"] = redact_pii(inputs_block["catalog"])
            for f_item in inputs_block.get("files", []):
                if isinstance(f_item, dict) and isinstance(f_item.get("name"), str):
                    f_item["name"] = redact_pii(f_item["name"])
            g_in = inputs_block.get("gstr2b")
            if isinstance(g_in, dict) and isinstance(g_in.get("name"), str):
                g_in["name"] = redact_pii(g_in["name"])
    overrides = (masked.get("seal") or {}).get("inputs", {}).get("overrides")
    if isinstance(overrides, dict):
        for decision in overrides.values():
            if isinstance(decision, dict) and isinstance(decision.get("note"), str):
                decision["note"] = redact_pii(decision["note"])
    salvage_in = (masked.get("seal") or {}).get("inputs", {}).get("salvage")
    if isinstance(salvage_in, dict):
        for split in salvage_in.values():
            if isinstance(split, dict) and isinstance(split.get("note"), str):
                split["note"] = redact_pii(split["note"])
    gstr2b = masked.get("gstr2b")
    if isinstance(gstr2b, dict):
        if isinstance(gstr2b.get("file"), str):
            gstr2b["file"] = redact_pii(gstr2b["file"])
        for bucket in ("matched", "missing_from_uploads"):
            for item in gstr2b.get(bucket, []):
                if isinstance(item, dict):
                    if item.get("supplier_gstin"):
                        item["supplier_gstin"] = "[REDACTED-GSTIN]"
                    for key in ("supplier_name", "invoice_number", "uploaded_document_id", "uploaded_file"):
                        if isinstance(item.get(key), str):
                            item[key] = redact_pii(item[key])
        for item in gstr2b.get("missing_from_gstr2b", []):
            if isinstance(item, dict):
                for key in ("uploaded_document_id", "uploaded_issuer", "uploaded_file"):
                    if isinstance(item.get(key), str):
                        item[key] = redact_pii(item[key])
    masked["redacted"] = True
    return masked


class CaseNotFound(LookupError):
    """The requested case or version is not in this vault."""


def plain(value):
    """Return JSON data with integral floats as integers so every JSON runtime seals the same bytes."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise DocumentError("Evidence contains a number that cannot be sealed.")
        return int(value) if value.is_integer() else value
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        return {key: plain(item) for key, item in value.items()}
    raise DocumentError("Evidence contains a value that cannot be sealed.")


def canonical(value):
    return json.dumps(plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def seal_of(case_id, number, created_at, previous_seal, inputs, report):
    return digest({"schema": SEAL_SCHEMA, "case_id": case_id, "version": number, "sealed_at": created_at,
                   "previous_seal": previous_seal, "inputs": inputs, "report": report})


def clean_title(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 120 or any(ord(char) < 32 for char in value):
        raise DocumentError("Give the case a title of up to 120 characters.")
    return " ".join(value.split())


def clean_shop_name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 120 or any(ord(char) < 32 for char in value):
        raise DocumentError("Give the shop a name of up to 120 characters.")
    return " ".join(value.split())


def clean_sum_insured(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DocumentError("Sum insured must be a non-negative whole number.")
    if value != value or value in (float("inf"), float("-inf")) or value < 0 or value > MAX_SUM_INSURED:
        raise DocumentError("Sum insured must be between 0 and 1,000,000,000.")
    if isinstance(value, float) and not value.is_integer():
        raise DocumentError("Sum insured must be a non-negative whole number.")
    return int(value)


def clean_policy_number(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value.strip()) > 64 or any(ord(char) < 32 for char in value):
        raise DocumentError("Policy number must be plain text of up to 64 characters.")
    cleaned = " ".join(value.split())
    return cleaned or None


def clean_share_label(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value.strip()) > 80 or any(ord(char) < 32 for char in value):
        raise DocumentError("Share label must be plain text of up to 80 characters.")
    cleaned = " ".join(value.split())
    return cleaned or None


def clean_reviewer(value):
    if (not isinstance(value, str) or not 2 <= len(value.strip()) <= 80
            or any(ord(char) < 32 or unicodedata.category(char) in {"Cc", "Cf"} for char in value)):
        raise DocumentError("Provide a reviewer name of 2 to 80 characters.")
    return " ".join(value.split())


def clean_comment(value, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str) or any(ord(char) < 32 or unicodedata.category(char) in {"Cc", "Cf"} for char in value):
        raise DocumentError("Review comments must be plain single-line text.")
    cleaned = " ".join(value.split())
    if required and len(cleaned) < 4:
        raise DocumentError("Provide a short query note of at least 4 characters.")
    if len(cleaned) > 400:
        raise DocumentError("Review comments are limited to 400 characters.")
    return cleaned


def clean_imported_comments(raw_comments):
    """Keep only well-formed surveyor comments from a bundle, marked as unverified.

    surveyor-review.json is not covered by the seal, so imported notes are context only.
    """
    cleaned = []
    for item in raw_comments[:MAX_IMPORTED_COMMENTS]:
        if not isinstance(item, dict) or item.get("decision") not in SHARE_DECISIONS:
            continue
        row_id = item.get("row_id")
        if not isinstance(row_id, str) or not row_id.strip() or len(row_id) > 160:
            continue
        try:
            reviewer = clean_reviewer(item.get("reviewer"))
            comment = clean_comment(item.get("comment"), required=item.get("decision") == "queried")
        except DocumentError:
            continue
        created = item.get("created_at") if isinstance(item.get("created_at"), str) else ""
        cleaned.append({"row_id": row_id, "decision": item["decision"], "reviewer": reviewer,
                        "comment": comment, "created_at": created[:32], "unverified": True})
    return cleaned


def clean_alias_text(value):
    if not isinstance(value, str) or not 2 <= len(value.strip()) <= 120 or "|" in value or any(ord(c) < 32 for c in value):
        raise DocumentError("Item alias must be plain text of 2 to 120 characters without |.")
    cleaned = " ".join(value.split())
    if not normalized(cleaned):
        raise DocumentError("Item alias must contain letters or numbers.")
    return cleaned


def clean_alias_note(value):
    if not isinstance(value, str) or not 4 <= len(value.strip()) <= 250 or any(ord(c) < 32 for c in value):
        raise DocumentError("Provide a short reason of 4 to 250 characters.")
    return " ".join(value.split())


def merge_catalog_aliases(base_catalog, alias_rows):
    """Return an effective catalog CSV combining base products with remembered shop aliases."""
    products = load_catalog(base_catalog)
    extra = {}
    for row in alias_rows:
        sku = row["sku"]
        if sku in products:
            extra.setdefault(sku, []).append(row["alias"])
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["sku", "name", "base_unit", "aliases"])
    for product in products.values():
        combined = list(product.aliases)
        seen = {normalized(a) for a in (product.name, *combined)}
        for item in extra.get(product.sku, []):
            norm = normalized(item)
            if norm not in seen and len(combined) < 16:
                combined.append(item)
                seen.add(norm)
        writer.writerow([product.sku, product.name, product.base_unit, "|".join(combined)])
    return buf.getvalue()


def parse_unit_cost(value):
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"^(?:rs\.?|inr|\u20b9)\s*", "", normalize_indic_digits(value).strip(), flags=re.I)
    cleaned = re.sub(r"\s*/\s*(?:unit|pack|bottle|bag|piece|pc)\b.*$", "", cleaned, flags=re.I).strip()
    if not cleaned or not COST_PATTERN.fullmatch(cleaned):
        return None
    amount = float(cleaned.replace(",", ""))
    if amount <= 0 or amount > MAX_SUM_INSURED:
        return None
    return int(amount) if amount.is_integer() else round(amount, 2)


def coerce_date(value, default=None):
    if value is None or value == "":
        return default
    if isinstance(value, Date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise DocumentError("Use an ISO date or an Indian day/month/year date.")
    return parse_date(value)


def check_case_id(value):
    if not isinstance(value, str) or not CASE_ID.fullmatch(value):
        raise CaseNotFound("Case not found.")
    return value


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def describe_inputs(uploads, args):
    """Describe the reconciliation inputs by content hash. Source bytes live in the blob table."""
    described = {"start": args["start"], "end": args["end"], "coverage_attested": args["coverage_attested"],
                 "catalog": args["catalog"], "overrides": args["overrides"],
                 "files": [{"name": name, "kind": kind, "hash": hashlib.sha256(data).hexdigest(), "size": len(data)}
                           for name, kind, data in uploads]}
    if args.get("salvage"):
        described["salvage"] = args["salvage"]
    if args.get("gstr2b"):
        g_name, g_data = args["gstr2b"]
        described["gstr2b"] = {"name": g_name, "hash": hashlib.sha256(g_data).hexdigest(), "size": len(g_data)}
    return plain(described)


class Vault:
    def __init__(self, path):
        self.path = str(path)
        self.lock = Lock()
        with closing(self.connect()) as db, db:
            db.executescript(SCHEMA)
            cols = {row["name"] for row in db.execute("PRAGMA table_info(shares)").fetchall()}
            if "redact_pii" not in cols:
                db.execute("ALTER TABLE shares ADD COLUMN redact_pii INTEGER NOT NULL DEFAULT 0")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout = 15000")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")
        return db

    @staticmethod
    def log(db, case_id, action, detail):
        last = db.execute("SELECT entry_hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        previous = last["entry_hash"] if last else None
        at = now()
        entry = digest({"case_id": case_id, "at": at, "actor": ACTOR, "action": action, "detail": detail,
                        "previous_hash": previous})
        db.execute("INSERT INTO audit (case_id, at, actor, action, detail, previous_hash, entry_hash) VALUES (?,?,?,?,?,?,?)",
                   (case_id, at, ACTOR, action, canonical(detail).decode(), previous, entry))

    def save(self, title, uploads, args, report, case_id=None):
        """Seal a server-computed report as the next version. Identical inputs return the current version."""
        title = clean_title(title)
        inputs = describe_inputs(uploads, args)
        report = plain(report)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if case_id is None:
                if db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] >= MAX_CASES:
                    raise DocumentError(f"This vault holds up to {MAX_CASES} cases. Delete one you no longer need.")
                case_id, created = uuid.uuid4().hex, now()
                db.execute("INSERT INTO cases VALUES (?,?,?,?)", (case_id, title, created, created))
                self.log(db, case_id, "case_created", {})
                latest = None
            else:
                check_case_id(case_id)
                if not db.execute("SELECT 1 FROM cases WHERE id = ?", (case_id,)).fetchone():
                    raise CaseNotFound("Case not found.")
                latest = db.execute("SELECT * FROM versions WHERE case_id = ? ORDER BY number DESC LIMIT 1",
                                    (case_id,)).fetchone()
            if latest and json.loads(latest["inputs"]) == inputs and json.loads(latest["report"]) == report:
                db.execute("UPDATE cases SET title = ? WHERE id = ?", (title, case_id))
                return self.version_view(latest, title), False
            number = latest["number"] + 1 if latest else 1
            if number > MAX_VERSIONS:
                raise DocumentError(f"A case holds up to {MAX_VERSIONS} versions. Start a new case to continue.")
            created = now()
            previous = latest["seal"] if latest else None
            seal = seal_of(case_id, number, created, previous, inputs, report)
            for _, _, data in uploads:
                db.execute("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", (hashlib.sha256(data).hexdigest(), len(data), data))
            if args.get("gstr2b"):
                _, g_data = args["gstr2b"]
                db.execute("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", (hashlib.sha256(g_data).hexdigest(), len(g_data), g_data))
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)",
                       (case_id, number, created, ACTOR, canonical(inputs).decode(), canonical(report).decode(), seal, previous))
            db.execute("UPDATE cases SET title = ?, updated_at = ? WHERE id = ?", (title, created, case_id))
            self.log(db, case_id, "version_sealed", {"version": number, "seal": seal, "status": report.get("status")})
            row = db.execute("SELECT * FROM versions WHERE case_id = ? AND number = ?", (case_id, number)).fetchone()
            return self.version_view(row, title), True

    @staticmethod
    def version_view(row, title):
        """The sealed evidence export: the report plus the block needed to recompute its seal."""
        return {**json.loads(row["report"]),
                "seal": {"schema": SEAL_SCHEMA, "case_id": row["case_id"], "title": title, "version": row["number"],
                         "sealed_at": row["created_at"], "sealed_by": row["actor"], "seal": row["seal"],
                         "previous_seal": row["previous_seal"], "inputs": json.loads(row["inputs"])}}

    def list(self):
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT c.id, c.title, c.updated_at, v.number, v.seal, v.report FROM cases c "
                "JOIN versions v ON v.case_id = c.id AND v.number = (SELECT MAX(number) FROM versions WHERE case_id = c.id) "
                "ORDER BY c.updated_at DESC, c.id").fetchall()
        cases = []
        for row in rows:
            report = json.loads(row["report"])
            cases.append({"id": row["id"], "title": row["title"], "updated_at": row["updated_at"], "versions": row["number"],
                          "seal": row["seal"], "status": report["status"], "start": report["start"], "end": report["end"]})
        return cases

    def version(self, case_id, number=None):
        check_case_id(case_id)
        with closing(self.connect()) as db:
            case = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            query = "SELECT * FROM versions WHERE case_id = ?" + (" AND number = ?" if number else " ORDER BY number DESC LIMIT 1")
            row = db.execute(query, (case_id, number) if number else (case_id,)).fetchone() if case else None
        if not row:
            raise CaseNotFound("Case or version not found.")
        return self.version_view(row, case["title"])

    def open(self, case_id):
        """Return the latest version, its source bytes, the version history and the audit trail."""
        latest = self.version(case_id)
        with closing(self.connect()) as db:
            history = [{"version": row["number"], "sealed_at": row["created_at"], "seal": row["seal"],
                        "status": json.loads(row["report"])["status"]}
                       for row in db.execute("SELECT * FROM versions WHERE case_id = ? ORDER BY number", (case_id,))]
            audit = [{"seq": row["seq"], "at": row["at"], "actor": row["actor"], "action": row["action"],
                      "detail": json.loads(row["detail"]), "entry_hash": row["entry_hash"]}
                     for row in db.execute("SELECT * FROM audit WHERE case_id = ? ORDER BY seq", (case_id,))]
            blobs = {file["hash"]: db.execute("SELECT data FROM blobs WHERE hash = ?", (file["hash"],)).fetchone()["data"]
                     for file in latest["seal"]["inputs"]["files"]}
            gstr2b_in = latest["seal"]["inputs"].get("gstr2b")
            if isinstance(gstr2b_in, dict) and gstr2b_in.get("hash") and gstr2b_in["hash"] not in blobs:
                row = db.execute("SELECT data FROM blobs WHERE hash = ?", (gstr2b_in["hash"],)).fetchone()
                if row:
                    blobs[gstr2b_in["hash"]] = row["data"]
        return latest, blobs, history, audit

    def delete(self, case_id):
        """Soft-delete a case to the trash bin (recoverable for 30 days). Audit entries hold no source content."""
        check_case_id(case_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            case = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            if not case:
                raise CaseNotFound("Case not found.")
            versions = [dict(r) for r in db.execute(
                "SELECT case_id, number, created_at, actor, inputs, report, seal, previous_seal FROM versions WHERE case_id = ?", (case_id,))]
            shares = [dict(r) for r in db.execute(
                "SELECT * FROM shares WHERE case_id = ?", (case_id,))]
            removed = len(versions)
            snapshot = {"title": case["title"], "created_at": case["created_at"],
                        "updated_at": case["updated_at"],
                        "versions": versions, "shares": shares,
                        "version_count": removed, "version_seals": [v["seal"] for v in versions]}
            trash_id = uuid.uuid4().hex
            deleted_at = now()
            expires_dt = datetime.now(timezone.utc) + timedelta(days=30)
            expires_at = expires_dt.isoformat(timespec="seconds").replace("+00:00", "Z")
            db.execute("INSERT INTO soft_deleted VALUES (?,?,?,?,?,?,?,?)",
                       (trash_id, "cases", case_id, case["title"],
                        canonical(snapshot).decode(), deleted_at, expires_at, None))
            db.execute("DELETE FROM cases WHERE id = ?", (case_id,))
            self._prune_blobs(db)
            self.log(db, case_id, "case_soft_deleted",
                     {"versions_removed": removed, "trash_id": trash_id, "recoverable_until": expires_at})

    def verify(self, export):
        """Recompute an export's seal and look it up. Only a vault match shows this vault issued it."""
        block = export.get("seal") if isinstance(export, dict) else None
        if (not isinstance(block, dict) or not isinstance(block.get("inputs"), dict)
                or not isinstance(block.get("seal"), str) or not HEX64.fullmatch(block["seal"])
                or not isinstance(block.get("case_id"), str) or not isinstance(block.get("sealed_at"), str)
                or type(block.get("version")) is not int or block.get("schema") != SEAL_SCHEMA
                or not (block.get("previous_seal") is None or isinstance(block["previous_seal"], str))):
            raise DocumentError("This file has no StockProof seal. Export a saved version and try again.")
        report = {key: value for key, value in export.items() if key != "seal"}
        expected = seal_of(block["case_id"], block["version"], block["sealed_at"], block["previous_seal"],
                           block["inputs"], report)
        with closing(self.connect()) as db:
            row = db.execute("SELECT case_id, number FROM versions WHERE seal = ?", (block["seal"],)).fetchone()
        intact = expected == block["seal"]
        registered = bool(intact and row and (row["case_id"], row["number"]) == (block["case_id"], block["version"]))
        if registered:
            verdict = "This file matches a sealed version in this vault."
        elif intact:
            verdict = "The seal matches the file contents, but this vault has no record of it. Check it with the vault that issued it."
        else:
            verdict = "The contents do not match the seal. This file changed after it was sealed."
        return {"intact": intact, "registered": registered, "verdict": verdict, "case_id": block["case_id"],
                "version": block["version"], "seal": block["seal"], "computed_seal": expected}

    def diff_versions(self, case_id, from_version, to_version):
        """Compare two immutable sealed versions of a case."""
        check_case_id(case_id)
        if (isinstance(from_version, bool) or isinstance(to_version, bool)
                or not isinstance(from_version, int) or not isinstance(to_version, int)
                or from_version < 1 or to_version < 1 or from_version == to_version):
            raise DocumentError("Choose two distinct positive version numbers to compare.")
        v1 = self.version(case_id, from_version)
        v2 = self.version(case_id, to_version)
        in1, in2 = v1["seal"]["inputs"], v2["seal"]["inputs"]

        files1 = {(f["name"], f["kind"]): f["hash"] for f in in1["files"]}
        files2 = {(f["name"], f["kind"]): f["hash"] for f in in2["files"]}
        files_added = [{"name": n, "kind": k, "hash": h} for (n, k), h in files2.items() if (n, k) not in files1]
        files_removed = [{"name": n, "kind": k, "hash": h} for (n, k), h in files1.items() if (n, k) not in files2]
        files_changed = [{"name": n, "kind": k, "from_hash": files1[(n, k)], "to_hash": h}
                         for (n, k), h in files2.items() if (n, k) in files1 and files1[(n, k)] != h]

        ov1, ov2 = in1.get("overrides", {}), in2.get("overrides", {})
        ov_added = {k: ov2[k] for k in ov2 if k not in ov1}
        ov_removed = {k: ov1[k] for k in ov1 if k not in ov2}
        ov_changed = {k: {"from": ov1[k], "to": ov2[k]} for k in ov2 if k in ov1 and ov1[k] != ov2[k]}
        sv1, sv2 = in1.get("salvage", {}), in2.get("salvage", {})
        sv_added = {k: sv2[k] for k in sv2 if k not in sv1}
        sv_removed = {k: sv1[k] for k in sv1 if k not in sv2}
        sv_changed = {k: {"from": sv1[k], "to": sv2[k]} for k in sv2 if k in sv1 and sv1[k] != sv2[k]}

        stock1 = {s["sku"]: s for s in v1["stock"]}
        stock2 = {s["sku"]: s for s in v2["stock"]}
        stock_changes = []
        for sku in sorted(set(stock1) | set(stock2)):
            s1, s2 = stock1.get(sku), stock2.get(sku)
            fields = ("opening", "purchases", "sales", "returns", "net", "balance")
            if s1 is None or s2 is None or any(s1[f] != s2[f] for f in fields):
                b1 = s1["balance"] if s1 else None
                b2 = s2["balance"] if s2 else None
                stock_changes.append({
                    "sku": sku,
                    "name": (s2 or s1)["name"],
                    "base_unit": (s2 or s1)["base_unit"],
                    "from": {f: s1[f] for f in fields} if s1 else None,
                    "to": {f: s2[f] for f in fields} if s2 else None,
                    "delta_balance": (b2 - b1) if (b1 is not None and b2 is not None) else None,
                })

        return {
            "case_id": case_id,
            "from_version": from_version,
            "to_version": to_version,
            "from_seal": v1["seal"]["seal"],
            "to_seal": v2["seal"]["seal"],
            "directly_chained": v2["seal"]["previous_seal"] == v1["seal"]["seal"],
            "status": {"from": v1["status"], "to": v2["status"], "changed": v1["status"] != v2["status"]},
            "coverage_attested": {
                "from": in1["coverage_attested"], "to": in2["coverage_attested"],
                "changed": in1["coverage_attested"] != in2["coverage_attested"],
            },
            "dates": {
                "from": [v1["start"], v1["end"]], "to": [v2["start"], v2["end"]],
                "changed": [v1["start"], v1["end"]] != [v2["start"], v2["end"]],
            },
            "files": {"added": files_added, "removed": files_removed, "changed": files_changed},
            "overrides": {"added": ov_added, "removed": ov_removed, "changed": ov_changed},
            "salvage": {"added": sv_added, "removed": sv_removed, "changed": sv_changed},
            "gstr2b": {"from": in1.get("gstr2b"), "to": in2.get("gstr2b"), "changed": in1.get("gstr2b") != in2.get("gstr2b")},
            "stock_changes": stock_changes,
            "review_counts": {"from": len(v1["review"]), "to": len(v2["review"])},
        }

    @staticmethod
    def _bundle_entry_names(input_files):
        if not isinstance(input_files, list) or not 1 <= len(input_files) <= MAX_BUNDLE_FILES:
            raise DocumentError(f"The sealed inputs must list 1 to {MAX_BUNDLE_FILES} source files.")
        used = set()
        mapped = []
        for idx, file in enumerate(input_files, start=1):
            if (not isinstance(file, dict) or not isinstance(file.get("name"), str) or not file["name"].strip()
                    or not isinstance(file.get("hash"), str) or not HEX64.fullmatch(file["hash"])):
                raise DocumentError("The sealed inputs contain an invalid source file entry.")
            base = PurePath(file["name"].replace("\\", "/")).name or f"file-{idx}"
            target = base
            suffix = idx
            while target in used:
                target = f"{suffix}_{base}"
                suffix += 100
            used.add(target)
            mapped.append((f"originals/{target}", file["hash"]))
        return mapped

    @staticmethod
    def _bundle_gstr2b_entry(inputs):
        g = inputs.get("gstr2b")
        if g is None:
            return None
        if (not isinstance(g, dict) or not isinstance(g.get("name"), str) or not g["name"].strip()
                or not isinstance(g.get("hash"), str) or not HEX64.fullmatch(g["hash"])):
            raise DocumentError("The sealed inputs contain an invalid GSTR-2B file entry.")
        base = PurePath(g["name"].replace("\\", "/")).name or "gstr2b.csv"
        return f"gstr2b/{base}", g["hash"]

    def _build_bundle_bytes(self, export, blobs, *, extra_files=None):
        evidence_bytes = json.dumps(export, indent=2, ensure_ascii=True).encode("utf-8")
        seal_info = export["seal"]
        sums = [f"{hashlib.sha256(evidence_bytes).hexdigest()}  evidence.json"]
        schedule_bytes = format_stock_schedule_csv(export, seal_info.get("title", ""), seal_info).encode("utf-8")
        entries = [("evidence.json", evidence_bytes), ("stock-schedule.csv", schedule_bytes)]
        sums.append(f"{hashlib.sha256(schedule_bytes).hexdigest()}  stock-schedule.csv")
        for arc_name, file_hash in self._bundle_entry_names(seal_info["inputs"]["files"]):
            data = blobs.get(file_hash)
            if data is None:
                raise CaseNotFound("Original source bytes are missing from the vault.")
            entries.append((arc_name, data))
            sums.append(f"{file_hash}  {arc_name}")
        gstr2b_entry = self._bundle_gstr2b_entry(seal_info["inputs"])
        if gstr2b_entry is not None:
            arc_name, file_hash = gstr2b_entry
            data = blobs.get(file_hash)
            if data is None:
                raise CaseNotFound("GSTR-2B register bytes are missing from the vault.")
            entries.append((arc_name, data))
            sums.append(f"{file_hash}  {arc_name}")
        for arc_name, data in (extra_files or []):
            entries.append((arc_name, data))
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {arc_name}")
        readme = (
            "StockProof Evidence Bundle\n"
            f"Case ID: {seal_info['case_id']}\n"
            f"Title: {seal_info['title']}\n"
            f"Version: {seal_info['version']}\n"
            f"Sealed at (UTC): {seal_info['sealed_at']}\n"
            f"SHA-256 seal: {seal_info['seal']}\n\n"
            "Verify this bundle offline with:\n"
            "  python -m stockproof verify <this-bundle.zip>\n"
        ).encode("utf-8")
        entries.append(("SHA256SUMS.txt", ("\n".join(sums) + "\n").encode("utf-8")))
        entries.append(("README-VERIFY.txt", readme))

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for arc_name, data in entries:
                info = zipfile.ZipInfo(arc_name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
        return buf.getvalue()

    def export_case_bundle(self, case_id, version=None):
        """Export a sealed version plus all byte-identical original source files as a ZIP bundle."""
        export = self.version(case_id, version)
        with closing(self.connect()) as db:
            blobs = {}
            hashes = [file["hash"] for file in export["seal"]["inputs"]["files"]]
            if isinstance(export["seal"]["inputs"].get("gstr2b"), dict):
                hashes.append(export["seal"]["inputs"]["gstr2b"]["hash"])
            for h in hashes:
                if h not in blobs:
                    row = db.execute("SELECT data FROM blobs WHERE hash = ?", (h,)).fetchone()
                    if row:
                        blobs[h] = row["data"]
        filename = f"stockproof-bundle-{export['end']}-v{export['seal']['version']}.zip"
        return filename, self._build_bundle_bytes(export, blobs)

    def export_share_bundle(self, token):
        """Export a pinned surveyor share version, originals and review record as a ZIP bundle."""
        opened = self.open_share(token)
        if opened["share"]["redact_pii"]:
            raise DocumentError("Evidence bundles carry unmasked originals and are withheld on a PII-masked surveyor link.")
        export = opened["export"]
        with closing(self.connect()) as db:
            blobs = {}
            hashes = [file["hash"] for file in export["seal"]["inputs"]["files"]]
            if isinstance(export["seal"]["inputs"].get("gstr2b"), dict):
                hashes.append(export["seal"]["inputs"]["gstr2b"]["hash"])
            for h in hashes:
                if h not in blobs:
                    row = db.execute("SELECT data FROM blobs WHERE hash = ?", (h,)).fetchone()
                    if row:
                        blobs[h] = row["data"]
        review_record = {
            "schema": 1,
            "case_id": export["seal"]["case_id"],
            "version": export["seal"]["version"],
            "seal": export["seal"]["seal"],
            "registry_check": self.lookup_seal(export["seal"]["seal"]),
            "share": opened["share"],
            "comments": opened["comments"],
        }
        extra = [("surveyor-review.json", json.dumps(review_record, indent=2, ensure_ascii=True).encode("utf-8"))]
        filename = f"stockproof-surveyor-bundle-{export['end']}-v{export['seal']['version']}.zip"
        return filename, self._build_bundle_bytes(export, blobs, extra_files=extra)

    def verify_bundle(self, zip_bytes):
        """Verify both the sealed evidence.json and every original source file inside a ZIP bundle."""
        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
                infos = archive.infolist()
                if len(infos) > MAX_BUNDLE_ENTRIES:
                    raise DocumentError(f"Evidence bundles may contain at most {MAX_BUNDLE_ENTRIES} files.")
                total_uncompressed = sum(info.file_size for info in infos)
                if total_uncompressed > MAX_BUNDLE_UNCOMPRESSED:
                    raise DocumentError("Evidence bundle exceeds the 96 MB uncompressed limit.")
                seen_names = set()
                for info in infos:
                    parts = PurePath(info.filename.replace("\\", "/")).parts
                    if (info.filename.startswith(("/", "\\")) or ".." in parts or ":" in info.filename
                            or any(ord(ch) < 32 for ch in info.filename)):
                        raise DocumentError("Evidence bundle contains an invalid file path.")
                    if info.filename in seen_names:
                        raise DocumentError("Evidence bundle contains duplicate file names.")
                    seen_names.add(info.filename)
                names = seen_names
                if "evidence.json" not in names:
                    raise DocumentError("This ZIP bundle does not contain evidence.json.")
                if archive.getinfo("evidence.json").file_size > 4 * 1024 * 1024:
                    raise DocumentError("evidence.json exceeds the 4 MB limit.")
                export = json.loads(archive.read("evidence.json").decode("utf-8"))
                seal_res = self.verify(export)
                missing = []
                mismatched = []
                expected_files = self._bundle_entry_names(export["seal"]["inputs"].get("files"))
                gstr2b_entry = self._bundle_gstr2b_entry(export["seal"]["inputs"])
                if gstr2b_entry is not None:
                    expected_files = [*expected_files, gstr2b_entry]
                for arc_name, expected_hash in expected_files:
                    if arc_name not in names:
                        missing.append(arc_name)
                    elif hashlib.sha256(archive.read(arc_name)).hexdigest() != expected_hash:
                        mismatched.append(arc_name)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, UnicodeDecodeError, ValueError,
                KeyError, TypeError, AttributeError, RecursionError, EOFError, OSError) as exc:
            if isinstance(exc, DocumentError):
                raise
            raise DocumentError("This file is not a valid StockProof evidence bundle ZIP.") from exc

        originals_intact = not missing and not mismatched
        intact = bool(seal_res["intact"] and originals_intact)
        registered = bool(seal_res["registered"] and originals_intact)
        verdict = seal_res["verdict"]
        if not originals_intact:
            verdict = "One or more original files inside this bundle are missing or do not match the sealed hashes."
        return {
            **seal_res,
            "intact": intact,
            "registered": registered,
            "verdict": verdict,
            "bundle": True,
            "originals_checked": len(expected_files),
            "originals_intact": originals_intact,
            "missing_originals": missing,
            "mismatched_originals": mismatched,
        }

    def unpack_bundle(self, zip_bytes):
        """Verify an offline ZIP evidence bundle and unpack its original inputs for workspace restoration."""
        verification = self.verify_bundle(zip_bytes)
        if not verification["intact"]:
            raise DocumentError("Cannot import this bundle because its seal or original files failed verification.")
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
            export = json.loads(archive.read("evidence.json").decode("utf-8"))
            seal_block = export["seal"]
            inputs = seal_block["inputs"]
            input_files = inputs["files"]
            if not 1 <= len(input_files) <= MAX_BUNDLE_FILES:
                raise DocumentError(f"Imported bundles must contain 1 to {MAX_BUNDLE_FILES} source files.")
            mapped = self._bundle_entry_names(input_files)
            files = []
            for meta, (arc_name, _) in zip(input_files, mapped):
                raw = archive.read(arc_name)
                check_upload(meta["name"], meta["kind"], raw)
                files.append((meta["name"], meta["kind"], raw))
            gstr2b_file = None
            gstr2b_entry = self._bundle_gstr2b_entry(inputs)
            if gstr2b_entry is not None:
                g_arc, _ = gstr2b_entry
                g_raw = archive.read(g_arc)
                g_name = inputs["gstr2b"]["name"]
                validate_gstr2b_upload(g_name, g_raw)
                gstr2b_file = (g_name, g_raw)
            comments = []
            if "surveyor-review.json" in set(archive.namelist()) and archive.getinfo("surveyor-review.json").file_size <= MAX_VERIFY_BYTES:
                try:
                    rev = json.loads(archive.read("surveyor-review.json").decode("utf-8"))
                except (UnicodeDecodeError, ValueError, RecursionError):
                    rev = None
                if isinstance(rev, dict) and isinstance(rev.get("comments"), list):
                    comments = clean_imported_comments(rev["comments"])
        title = seal_block.get("title") or "Imported StockProof bundle"
        return {
            "verification": verification,
            "title": clean_title(title if isinstance(title, str) else "Imported StockProof bundle"),
            "start": inputs["start"],
            "end": inputs["end"],
            "coverage_attested": bool(inputs["coverage_attested"]),
            "catalog": inputs["catalog"],
            "overrides": inputs.get("overrides") or {},
            "salvage": inputs.get("salvage") or {},
            "gstr2b": gstr2b_file,
            "files": files,
            "surveyor_comments": comments,
        }

    def backup_to_file(self, destination):
        """Create a transactionally consistent, integrity-verified SQLite backup at destination."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp_dir:
            staged = Path(tmp_dir) / "backup.sqlite3"
            with self.lock, closing(self.connect()) as src, closing(sqlite3.connect(str(staged), timeout=10)) as dst:
                src.backup(dst)
            check = Vault(staged).integrity_check()
            if not check["ok"]:
                raise DocumentError("Vault integrity check failed; backup aborted.")
            digest_hex = hashlib.sha256(staged.read_bytes()).hexdigest()
            size = staged.stat().st_size
            partial = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.partial")
            try:
                shutil.copyfile(staged, partial)
                os.replace(partial, dest)
            finally:
                if partial.exists():
                    partial.unlink()
        return {
            "ok": True,
            "destination": str(dest),
            "size": size,
            "sha256": digest_hex,
            "cases": check["cases"],
            "versions_checked": check["versions_checked"],
            "blobs_checked": check["blobs_checked"],
            "audit_entries": check["audit_entries"],
        }

    def backup_bytes(self):
        """Return (filename, bytes, sha256) for a verified SQLite backup snapshot."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            target = Path(tmp_dir) / "vault-backup.sqlite3"
            info = self.backup_to_file(target)
            raw = target.read_bytes()
        day = Date.today().isoformat()
        return f"stockproof-vault-backup-{day}.sqlite3", raw, info["sha256"]

    def lookup_seal(self, seal):
        """Status-only seal registry lookup without returning document content."""
        if not isinstance(seal, str) or not HEX64.fullmatch(seal):
            raise DocumentError("Provide a 64-character lowercase SHA-256 seal.")
        with closing(self.connect()) as db:
            row = db.execute("SELECT number, created_at, report FROM versions WHERE seal = ?", (seal,)).fetchone()
        if not row:
            return {"registered": False, "seal": seal, "version": None, "sealed_at": None, "status": None}
        return {"registered": True, "seal": seal, "version": row["number"],
                "sealed_at": row["created_at"], "status": json.loads(row["report"])["status"]}

    def record_consent(self, subject_id, subject_type, purpose, granted_by=ACTOR):
        """Record explicit DPDP purpose consent for a case, shop or local workspace."""
        check_case_id(subject_id)
        if subject_type not in {"case", "shop", "workspace"}:
            raise DocumentError("Consent subject must be a case, shop or workspace.")
        if subject_type == "workspace" and subject_id != WORKSPACE_SUBJECT_ID:
            raise DocumentError("Workspace consent must use the local workspace subject ID.")
        if purpose not in CONSENT_PURPOSES:
            raise DocumentError("Unsupported consent purpose.")
        actor = clean_reviewer(granted_by) if granted_by != ACTOR else ACTOR
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if subject_type in {"case", "shop"}:
                table = "cases" if subject_type == "case" else "shops"
                if not db.execute(f"SELECT 1 FROM {table} WHERE id = ?", (subject_id,)).fetchone():
                    raise CaseNotFound(f"{subject_type.title()} not found.")
            existing = db.execute(
                "SELECT * FROM consents WHERE subject_id = ? AND subject_type = ? AND purpose = ? AND withdrawn_at IS NULL "
                "ORDER BY granted_at DESC LIMIT 1",
                (subject_id, subject_type, purpose),
            ).fetchone()
            if existing:
                return {
                    "id": existing["id"], "subject_id": existing["subject_id"], "subject_type": existing["subject_type"],
                    "purpose": existing["purpose"], "notice_version": existing["notice_version"],
                    "granted_by": existing["granted_by"], "granted_at": existing["granted_at"],
                    "withdrawn_at": None, "state": "active",
                }
            consent_id = uuid.uuid4().hex
            granted_at = now()
            db.execute(
                "INSERT INTO consents VALUES (?,?,?,?,?,?,?,?)",
                (consent_id, subject_id, subject_type, purpose, CONSENT_NOTICE_VERSION, actor, granted_at, None),
            )
            self.log(db, subject_id, "consent_granted",
                     {"consent_id": consent_id, "purpose": purpose, "notice": CONSENT_NOTICE_VERSION})
        return {"id": consent_id, "subject_id": subject_id, "subject_type": subject_type, "purpose": purpose,
                "notice_version": CONSENT_NOTICE_VERSION, "granted_by": actor, "granted_at": granted_at,
                "withdrawn_at": None, "state": "active"}

    def set_workspace_llm_consent(self, grant):
        """Explicitly grant or withdraw DPDP purpose consent for external Vision/Text LLM scan extraction."""
        if not isinstance(grant, bool):
            raise DocumentError("Specify grant as true or false.")
        if grant:
            rec = self.record_consent(WORKSPACE_SUBJECT_ID, "workspace", "cloud_llm_extraction")
            return {"allowed": True, "state": "granted", "consent": rec}
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT * FROM consents WHERE subject_id = ? AND purpose = 'cloud_llm_extraction' AND withdrawn_at IS NULL "
                "ORDER BY granted_at DESC LIMIT 1",
                (WORKSPACE_SUBJECT_ID,),
            ).fetchone()
            ts = now()
            if active:
                consent_id = active["id"]
                db.execute("UPDATE consents SET withdrawn_at = ? WHERE id = ?", (ts, consent_id))
            else:
                consent_id = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO consents VALUES (?,?,?,?,?,?,?,?)",
                    (consent_id, WORKSPACE_SUBJECT_ID, "workspace", "cloud_llm_extraction",
                     CONSENT_NOTICE_VERSION, ACTOR, ts, ts),
                )
            self.log(db, WORKSPACE_SUBJECT_ID, "consent_withdrawn",
                     {"consent_id": consent_id, "purpose": "cloud_llm_extraction", "revoked_shares": 0})
        return {"allowed": False, "state": "withdrawn", "consent_id": consent_id, "withdrawn_at": ts}

    def is_cloud_llm_allowed(self):
        """Return whether external Vision/Text LLM extraction is permitted under local DPDP consent."""
        with closing(self.connect()) as db:
            active = db.execute(
                "SELECT * FROM consents WHERE subject_id = ? AND purpose = 'cloud_llm_extraction' AND withdrawn_at IS NULL "
                "ORDER BY granted_at DESC LIMIT 1",
                (WORKSPACE_SUBJECT_ID,),
            ).fetchone()
            if active:
                return {"allowed": True, "state": "granted", "consent_id": active["id"], "granted_at": active["granted_at"]}
            latest_withdrawn = db.execute(
                "SELECT * FROM consents WHERE subject_id = ? AND purpose = 'cloud_llm_extraction' AND withdrawn_at IS NOT NULL "
                "ORDER BY withdrawn_at DESC LIMIT 1",
                (WORKSPACE_SUBJECT_ID,),
            ).fetchone()
            if latest_withdrawn:
                return {
                    "allowed": False, "state": "withdrawn",
                    "consent_id": latest_withdrawn["id"], "withdrawn_at": latest_withdrawn["withdrawn_at"],
                }
        return {"allowed": True, "state": "ready_until_withdrawn", "consent_id": None}

    def list_consents(self, subject_id):
        check_case_id(subject_id)
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM consents WHERE subject_id = ? ORDER BY granted_at DESC, id",
                              (subject_id,)).fetchall()
        return [{"id": r["id"], "subject_id": r["subject_id"], "subject_type": r["subject_type"],
                 "purpose": r["purpose"], "notice_version": r["notice_version"], "granted_by": r["granted_by"],
                 "granted_at": r["granted_at"], "withdrawn_at": r["withdrawn_at"],
                 "state": "withdrawn" if r["withdrawn_at"] else "active"} for r in rows]

    def withdraw_consent(self, subject_id, consent_id):
        """Withdraw consent and atomically revoke active surveyor shares if sharing consent is withdrawn."""
        check_case_id(subject_id)
        check_case_id(consent_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM consents WHERE id = ? AND subject_id = ?",
                             (consent_id, subject_id)).fetchone()
            if not row:
                raise CaseNotFound("Consent record not found.")
            withdrawn_at = row["withdrawn_at"] or now()
            revoked_shares = 0
            if not row["withdrawn_at"]:
                db.execute("UPDATE consents SET withdrawn_at = ? WHERE id = ?", (withdrawn_at, consent_id))
                if row["purpose"] == "claim_evidence_share":
                    revoked_shares = db.execute(
                        "UPDATE shares SET revoked_at = ? WHERE case_id = ? AND revoked_at IS NULL",
                        (withdrawn_at, subject_id),
                    ).rowcount
                self.log(db, subject_id, "consent_withdrawn",
                         {"consent_id": consent_id, "purpose": row["purpose"], "revoked_shares": revoked_shares})
        return {"withdrawn": consent_id, "purpose": row["purpose"], "revoked_shares": revoked_shares}

    def create_share(self, case_id, version=None, expires_hours=72, label=None, *,
                     consent_confirmed=True, redact_pii_flag=False):
        """Create an expiring read-only surveyor review link pinned to a sealed version."""
        check_case_id(case_id)
        if consent_confirmed is not True:
            raise DocumentError("Confirm merchant sharing consent (DPDP notice) before creating a surveyor link.")
        if isinstance(expires_hours, bool) or not isinstance(expires_hours, int) or not 1 <= expires_hours <= MAX_SHARE_HOURS:
            raise DocumentError(f"Expiry must be between 1 and {MAX_SHARE_HOURS} hours.")
        if version is not None and (isinstance(version, bool) or not isinstance(version, int) or version < 1):
            raise DocumentError("Choose a valid version number or leave it blank for the latest.")
        cleaned_label = clean_share_label(label)
        redact_int = 1 if redact_pii_flag else 0
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            case = db.execute("SELECT id FROM cases WHERE id = ?", (case_id,)).fetchone()
            if not case:
                raise CaseNotFound("Case not found.")
            if version is None:
                ver = db.execute("SELECT number FROM versions WHERE case_id = ? ORDER BY number DESC LIMIT 1",
                                 (case_id,)).fetchone()
            else:
                ver = db.execute("SELECT number FROM versions WHERE case_id = ? AND number = ?",
                                 (case_id, version)).fetchone()
            if not ver:
                raise CaseNotFound("Version not found.")
            now_dt = datetime.now(timezone.utc)
            created = now_dt.isoformat(timespec="seconds").replace("+00:00", "Z")
            active_count = db.execute(
                "SELECT COUNT(*) FROM shares WHERE case_id = ? AND revoked_at IS NULL AND expires_at > ?",
                (case_id, created)).fetchone()[0]
            if active_count >= MAX_SHARES_PER_CASE:
                raise DocumentError(f"A case holds up to {MAX_SHARES_PER_CASE} active surveyor links.")
            active_consent = db.execute(
                "SELECT id FROM consents WHERE subject_id = ? AND purpose = 'claim_evidence_share' AND withdrawn_at IS NULL LIMIT 1",
                (case_id,),
            ).fetchone()
            if active_consent:
                consent_id = active_consent["id"]
            else:
                consent_id = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO consents VALUES (?,?,?,?,?,?,?,?)",
                    (consent_id, case_id, "case", "claim_evidence_share", CONSENT_NOTICE_VERSION, ACTOR, created, None),
                )
                self.log(db, case_id, "consent_granted",
                         {"consent_id": consent_id, "purpose": "claim_evidence_share", "notice": CONSENT_NOTICE_VERSION})
            token = secrets.token_hex(16)
            expires_at = (now_dt + timedelta(hours=expires_hours)).isoformat(timespec="seconds").replace("+00:00", "Z")
            db.execute("INSERT INTO shares VALUES (?,?,?,?,?,?,?,?)",
                       (token, case_id, ver["number"], cleaned_label, created, expires_at, None, redact_int))
            self.log(db, case_id, "share_created",
                     {"token_prefix": token[:8], "version": ver["number"], "expires_at": expires_at,
                      "redact_pii": bool(redact_int)})
        return {"token": token, "url": f"/share/{token}", "case_id": case_id, "version": ver["number"],
                "label": cleaned_label, "created_at": created, "expires_at": expires_at, "revoked_at": None,
                "redact_pii": bool(redact_int), "consent_id": consent_id}

    def list_shares(self, case_id):
        check_case_id(case_id)
        current_time = now()
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM cases WHERE id = ?", (case_id,)).fetchone():
                raise CaseNotFound("Case not found.")
            rows = db.execute("SELECT * FROM shares WHERE case_id = ? ORDER BY created_at DESC, token",
                              (case_id,)).fetchall()
            counts = {}
            for row in db.execute(
                "SELECT share_token, decision, COUNT(*) AS cnt FROM review_comments WHERE case_id = ? GROUP BY share_token, decision",
                (case_id,),
            ).fetchall():
                counts[(row["share_token"], row["decision"])] = row["cnt"]
        result = []
        for row in rows:
            state = "revoked" if row["revoked_at"] else "expired" if row["expires_at"] <= current_time else "active"
            result.append({
                "token": row["token"], "url": f"/share/{row['token']}", "version": row["version"],
                "label": row["label"], "created_at": row["created_at"], "expires_at": row["expires_at"],
                "revoked_at": row["revoked_at"], "state": state, "redact_pii": bool(row["redact_pii"]),
                "accepted_count": counts.get((row["token"], "accepted"), 0),
                "queried_count": counts.get((row["token"], "queried"), 0),
            })
        return result

    def list_case_comments(self, case_id):
        """Return surveyor review comments recorded across shares of a case."""
        check_case_id(case_id)
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM cases WHERE id = ?", (case_id,)).fetchone():
                raise CaseNotFound("Case not found.")
            rows = db.execute(
                "SELECT c.id, c.share_token, c.row_id, c.decision, c.reviewer, c.comment, c.created_at, "
                "s.version, s.label AS share_label "
                "FROM review_comments c JOIN shares s ON s.token = c.share_token "
                "WHERE c.case_id = ? ORDER BY c.created_at DESC, c.id DESC",
                (case_id,),
            ).fetchall()
        return [
            {
                "id": row["id"], "share_token": row["share_token"], "share_label": row["share_label"],
                "version": row["version"], "row_id": row["row_id"], "decision": row["decision"],
                "reviewer": row["reviewer"], "comment": row["comment"], "created_at": row["created_at"],
            }
            for row in rows
        ]

    def revoke_share(self, case_id, token):
        check_case_id(case_id)
        check_case_id(token)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT token, revoked_at FROM shares WHERE case_id = ? AND token = ?",
                             (case_id, token)).fetchone()
            if not row:
                raise CaseNotFound("Surveyor link not found.")
            if not row["revoked_at"]:
                db.execute("UPDATE shares SET revoked_at = ? WHERE token = ?", (now(), token))
                self.log(db, case_id, "share_revoked", {"token_prefix": token[:8]})
        return {"revoked": token}

    @staticmethod
    def _active_share(db, token):
        check_case_id(token)
        row = db.execute("SELECT * FROM shares WHERE token = ?", (token,)).fetchone()
        if not row:
            raise CaseNotFound("Surveyor review link not found.")
        if row["revoked_at"]:
            raise CaseNotFound("This surveyor review link has been revoked.")
        if row["expires_at"] <= now():
            raise CaseNotFound("This surveyor review link has expired.")
        return row

    def open_share(self, token):
        """Return the pinned sealed export and surveyor review comments for an active share."""
        with closing(self.connect()) as db:
            share = self._active_share(db, token)
            case = db.execute("SELECT title FROM cases WHERE id = ?", (share["case_id"],)).fetchone()
            ver = db.execute("SELECT * FROM versions WHERE case_id = ? AND number = ?",
                             (share["case_id"], share["version"])).fetchone()
            if not case or not ver:
                raise CaseNotFound("Sealed version not found.")
            comments = [
                {"id": c["id"], "row_id": c["row_id"], "decision": c["decision"],
                 "reviewer": c["reviewer"], "comment": c["comment"], "created_at": c["created_at"]}
                for c in db.execute(
                    "SELECT * FROM review_comments WHERE share_token = ? ORDER BY created_at, id", (token,))
            ]
        export = self.version_view(ver, case["title"])
        redact_enabled = bool(share["redact_pii"])
        redacted_excerpts = {}
        if redact_enabled:
            export = redact_export(export)
            for item in export.get("stock", []):
                for entry in item.get("evidence", []):
                    src = entry.get("source") or {}
                    if entry.get("id") and isinstance(src.get("text"), str):
                        redacted_excerpts[entry["id"]] = src["text"]
            for issue in export.get("review", []):
                src = issue.get("source") or {}
                if issue.get("id") and isinstance(src.get("text"), str):
                    redacted_excerpts[issue["id"]] = src["text"]
            for excl in export.get("excluded", []):
                src = excl.get("source") or {}
                if excl.get("id") and isinstance(src.get("text"), str):
                    redacted_excerpts[excl["id"]] = src["text"]
            comments = [
                {**c, "reviewer": redact_pii(c["reviewer"]), "comment": redact_pii(c["comment"])}
                for c in comments
            ]
        return {
            "share": {"token": share["token"], "version": share["version"], "label": share["label"],
                      "created_at": share["created_at"], "expires_at": share["expires_at"],
                      "redact_pii": redact_enabled},
            "export": export,
            "redacted_excerpts": redacted_excerpts,
            "comments": comments,
        }

    def get_share_blob(self, token, file_hash):
        """Return original source bytes strictly scoped to the pinned share version."""
        if not isinstance(file_hash, str) or not HEX64.fullmatch(file_hash):
            raise CaseNotFound("Source document not found.")
        with closing(self.connect()) as db:
            share = self._active_share(db, token)
            if share["redact_pii"]:
                raise DocumentError("Original files are withheld on a PII-masked surveyor link. Ask the owner for an unmasked link if originals are needed.")
            ver = db.execute("SELECT inputs FROM versions WHERE case_id = ? AND number = ?",
                             (share["case_id"], share["version"])).fetchone()
            if not ver:
                raise CaseNotFound("Sealed version not found.")
            inputs = json.loads(ver["inputs"])
            match = next((f for f in inputs["files"] if f["hash"] == file_hash), None)
            if not match:
                raise CaseNotFound("Source document not found in this sealed version.")
            blob = db.execute("SELECT data FROM blobs WHERE hash = ?", (file_hash,)).fetchone()
            if not blob:
                raise CaseNotFound("Source bytes are not available.")
        return match["name"], blob["data"]

    def add_review_comment(self, token, row_id, decision, reviewer, comment=""):
        """Record a surveyor accept or query decision on a specific line of a pinned version."""
        if not isinstance(row_id, str) or not row_id.strip() or len(row_id) > 160:
            raise DocumentError("Select a valid evidence row to review.")
        if decision not in SHARE_DECISIONS:
            raise DocumentError("Decision must be accepted or queried.")
        reviewer_clean = clean_reviewer(reviewer)
        comment_clean = clean_comment(comment, required=(decision == "queried"))
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            share = self._active_share(db, token)
            ver = db.execute("SELECT report FROM versions WHERE case_id = ? AND number = ?",
                             (share["case_id"], share["version"])).fetchone()
            if not ver:
                raise CaseNotFound("Sealed version not found.")
            report = json.loads(ver["report"])
            valid_rows = {"report"}
            for item in report.get("stock", []):
                for entry in item.get("evidence", []):
                    if entry.get("id"):
                        valid_rows.add(entry["id"])
            for issue in report.get("review", []):
                if issue.get("id"):
                    valid_rows.add(issue["id"])
            if row_id not in valid_rows:
                raise DocumentError("That evidence row does not belong to this sealed version.")
            count = db.execute("SELECT COUNT(*) FROM review_comments WHERE share_token = ?", (token,)).fetchone()[0]
            if count >= MAX_COMMENTS_PER_SHARE:
                raise DocumentError(f"This review link holds up to {MAX_COMMENTS_PER_SHARE} comments.")
            comment_id = uuid.uuid4().hex
            created = now()
            db.execute(
                "INSERT INTO review_comments VALUES (?,?,?,?,?,?,?,?,?)",
                (comment_id, token, share["case_id"], share["version"], row_id, decision,
                 reviewer_clean, comment_clean, created),
            )
            self.log(db, share["case_id"], "surveyor_comment", {
                "token_prefix": token[:8], "version": share["version"], "decision": decision,
                "row_hash": hashlib.sha256(row_id.encode("utf-8")).hexdigest()[:16],
            })
        return {"id": comment_id, "row_id": row_id, "decision": decision,
                "reviewer": reviewer_clean, "comment": comment_clean, "created_at": created}

    @staticmethod
    def _prune_blobs(db):
        kept = set()
        for row in db.execute("SELECT inputs FROM versions"):
            parsed = json.loads(row["inputs"])
            for file in parsed.get("files", []):
                kept.add(file["hash"])
            if isinstance(parsed.get("gstr2b"), dict) and parsed["gstr2b"].get("hash"):
                kept.add(parsed["gstr2b"]["hash"])
        kept |= {e["file_hash"] for e in db.execute("SELECT file_hash FROM ledger_entries").fetchall()}
        kept |= {s["file_hash"] for s in db.execute("SELECT file_hash FROM scan_extractions").fetchall()}
        for row in db.execute("SELECT hash FROM blobs").fetchall():
            if row["hash"] not in kept:
                db.execute("DELETE FROM blobs WHERE hash = ?", (row["hash"],))

    def create_shop(self, name, catalog, sum_insured=None, policy_number=None):
        name = clean_shop_name(name)
        if not isinstance(catalog, str) or not catalog.strip():
            raise DocumentError("A catalog is required.")
        load_catalog(catalog)
        insured = clean_sum_insured(sum_insured)
        policy = clean_policy_number(policy_number)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM shops").fetchone()[0] >= MAX_SHOPS:
                raise DocumentError(f"This vault holds up to {MAX_SHOPS} shops.")
            shop_id = uuid.uuid4().hex
            created = now()
            db.execute("INSERT INTO shops VALUES (?,?,?,?,?,?,?)",
                       (shop_id, name, catalog, insured, policy, created, created))
            self.log(db, shop_id, "shop_created", {"has_policy": bool(policy), "has_sum_insured": insured is not None})
        return {"id": shop_id, "name": name, "sum_insured": insured, "policy_number": policy, "created_at": created}

    def list_shops(self):
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT s.*, COUNT(l.id) AS entry_count, MAX(l.document_date) AS latest_date "
                "FROM shops s LEFT JOIN ledger_entries l ON l.shop_id = s.id "
                "GROUP BY s.id ORDER BY s.updated_at DESC, s.id"
            ).fetchall()
        return [{"id": r["id"], "name": r["name"], "sum_insured": r["sum_insured"],
                 "policy_number": r["policy_number"], "entries": r["entry_count"],
                 "latest_document_date": r["latest_date"],
                 "created_at": r["created_at"], "updated_at": r["updated_at"]} for r in rows]

    def get_shop(self, shop_id):
        check_case_id(shop_id)
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
            aliases = db.execute("SELECT * FROM shop_aliases WHERE shop_id = ? ORDER BY created_at DESC, id",
                                 (shop_id,)).fetchall() if row else []
        if not row:
            raise CaseNotFound("Shop not found.")
        entries = self._ledger_entries(shop_id)
        weeks = self._week_coverage(entries)
        products = load_catalog(row["catalog"])
        return {"id": row["id"], "name": row["name"], "catalog": row["catalog"],
                "sum_insured": row["sum_insured"], "policy_number": row["policy_number"],
                "entries": len(entries), "weeks": weeks,
                "latest_document_date": entries[-1]["document_date"] if entries else None,
                "documents": [{"id": e["id"], "file_name": e["file_name"], "file_kind": e["file_kind"],
                               "document_date": e["document_date"], "week": e["week"], "added_at": e["added_at"]}
                              for e in entries],
                "aliases": [{"id": a["id"], "alias": a["alias"], "sku": a["sku"],
                             "note": a["note"], "created_at": a["created_at"]} for a in aliases],
                "catalog_products": [{"sku": p.sku, "name": p.name, "base_unit": p.base_unit} for p in products.values()],
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def add_shop_alias(self, shop_id, alias, sku, note):
        """Remember a reviewer's shorthand-to-SKU mapping for future ledger runs on this shop."""
        check_case_id(shop_id)
        cleaned_alias = clean_alias_text(alias)
        cleaned_note = clean_alias_note(note)
        if not isinstance(sku, str) or not sku.strip():
            raise DocumentError("Select a catalog SKU.")
        target_sku = sku.strip().upper()
        norm = normalized(cleaned_alias)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            shop = db.execute("SELECT catalog FROM shops WHERE id = ?", (shop_id,)).fetchone()
            if not shop:
                raise CaseNotFound("Shop not found.")
            products = load_catalog(shop["catalog"])
            if target_sku not in products:
                raise DocumentError("Selected SKU is not in this shop's catalog.")
            for product in products.values():
                existing_norms = {normalized(a) for a in (product.name, *product.aliases)}
                if norm in existing_norms and product.sku != target_sku:
                    raise DocumentError(f"That item name already maps to {product.sku} in the catalog.")
            existing_rows = db.execute("SELECT * FROM shop_aliases WHERE shop_id = ?", (shop_id,)).fetchall()
            for row in existing_rows:
                if normalized(row["alias"]) == norm:
                    if row["sku"] != target_sku:
                        raise DocumentError(f"That alias is already remembered for {row['sku']}. Remove it first.")
                    return {"id": row["id"], "alias": row["alias"], "sku": row["sku"],
                            "note": row["note"], "created_at": row["created_at"], "created": False}
            if len(existing_rows) >= MAX_SHOP_ALIASES:
                raise DocumentError(f"A shop holds up to {MAX_SHOP_ALIASES} remembered aliases.")
            same_sku_extra = sum(1 for row in existing_rows if row["sku"] == target_sku)
            if len(products[target_sku].aliases) + same_sku_extra >= 16:
                raise DocumentError("Each catalog SKU supports up to 16 aliases.")
            alias_id = uuid.uuid4().hex
            created = now()
            db.execute("INSERT INTO shop_aliases VALUES (?,?,?,?,?,?)",
                       (alias_id, shop_id, cleaned_alias, target_sku, cleaned_note, created))
            db.execute("UPDATE shops SET updated_at = ? WHERE id = ?", (created, shop_id))
            self.log(db, shop_id, "alias_remembered", {"alias_id": alias_id, "sku": target_sku})
        return {"id": alias_id, "alias": cleaned_alias, "sku": target_sku,
                "note": cleaned_note, "created_at": created, "created": True}

    def list_shop_aliases(self, shop_id):
        check_case_id(shop_id)
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM shops WHERE id = ?", (shop_id,)).fetchone():
                raise CaseNotFound("Shop not found.")
            rows = db.execute("SELECT * FROM shop_aliases WHERE shop_id = ? ORDER BY created_at DESC, id",
                              (shop_id,)).fetchall()
        return [{"id": a["id"], "alias": a["alias"], "sku": a["sku"],
                 "note": a["note"], "created_at": a["created_at"]} for a in rows]

    def delete_shop_alias(self, shop_id, alias_id):
        check_case_id(shop_id)
        check_case_id(alias_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM shops WHERE id = ?", (shop_id,)).fetchone():
                raise CaseNotFound("Shop not found.")
            if not db.execute("DELETE FROM shop_aliases WHERE id = ? AND shop_id = ?", (alias_id, shop_id)).rowcount:
                raise CaseNotFound("Remembered alias not found.")
            db.execute("UPDATE shops SET updated_at = ? WHERE id = ?", (now(), shop_id))
            self.log(db, shop_id, "alias_removed", {"alias_id": alias_id})

    def update_shop(self, shop_id, sum_insured=None, policy_number=None, catalog=None, *,
                    update_sum_insured=False, update_policy_number=False, update_catalog=False):
        check_case_id(shop_id)
        if sum_insured is not None:
            update_sum_insured = True
        if policy_number is not None:
            update_policy_number = True
        if catalog is not None:
            update_catalog = True
        insured = clean_sum_insured(sum_insured) if update_sum_insured else None
        policy = clean_policy_number(policy_number) if update_policy_number else None
        new_products = None
        if update_catalog:
            try:
                new_products = load_catalog(catalog)
            except csv.Error as exc:
                raise DocumentError("Could not read the catalog CSV.") from exc
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
            if not row:
                raise CaseNotFound("Shop not found.")
            if update_catalog:
                aliased_skus = {
                    a["sku"] for a in db.execute("SELECT DISTINCT sku FROM shop_aliases WHERE shop_id = ?", (shop_id,)).fetchall()
                }
                dropped = sorted(aliased_skus - set(new_products))
                if dropped:
                    raise DocumentError(
                        f"Remove remembered aliases for {', '.join(dropped)} before removing them from the catalog."
                    )
            updates = []
            params = []
            if update_sum_insured:
                updates.append("sum_insured = ?")
                params.append(insured)
            if update_policy_number:
                updates.append("policy_number = ?")
                params.append(policy)
            if update_catalog:
                updates.append("catalog = ?")
                params.append(catalog)
            if updates:
                updated = now()
                updates.append("updated_at = ?")
                params.append(updated)
                params.append(shop_id)
                db.execute(f"UPDATE shops SET {', '.join(updates)} WHERE id = ?", params)
                self.log(db, shop_id, "shop_updated",
                         {"has_policy": bool(policy if update_policy_number else row["policy_number"]),
                          "has_sum_insured": (insured if update_sum_insured else row["sum_insured"]) is not None,
                          "catalog_updated": update_catalog})
        return {"updated": True}

    def add_document(self, shop_id, name, kind, data, document_date):
        check_case_id(shop_id)
        check_upload(name, kind, data)
        day = coerce_date(document_date)
        if day is None:
            raise DocumentError("Provide a document date.")
        file_hash = hashlib.sha256(data).hexdigest()
        week = day.isocalendar()
        week_label = f"{week[0]}-W{week[1]:02d}"
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM shops WHERE id = ?", (shop_id,)).fetchone():
                raise CaseNotFound("Shop not found.")
            existing = db.execute(
                "SELECT id, file_kind, file_hash, week, document_date, added_at FROM ledger_entries WHERE shop_id = ? AND file_hash = ? LIMIT 1",
                (shop_id, file_hash),
            ).fetchone()
            if existing:
                if existing["file_kind"] != kind:
                    raise DocumentError(
                        f"This exact file is already in the ledger as {KINDS[existing['file_kind']]}. Remove the earlier entry first if its type changed."
                    )
                return {"id": existing["id"], "file_hash": existing["file_hash"], "week": existing["week"],
                        "document_date": existing["document_date"], "added_at": existing["added_at"], "duplicate": True}
            count = db.execute("SELECT COUNT(*) FROM ledger_entries WHERE shop_id = ?", (shop_id,)).fetchone()[0]
            if count >= MAX_LEDGER_ENTRIES:
                raise DocumentError(f"A shop holds up to {MAX_LEDGER_ENTRIES} ledger entries.")
            entry_id = uuid.uuid4().hex
            added = now()
            db.execute("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", (file_hash, len(data), data))
            db.execute("INSERT INTO ledger_entries VALUES (?,?,?,?,?,?,?,?)",
                       (entry_id, shop_id, name, kind, file_hash, day.isoformat(), added, week_label))
            db.execute("UPDATE shops SET updated_at = ? WHERE id = ?", (added, shop_id))
            self.log(db, shop_id, "document_added",
                     {"entry_id": entry_id, "kind": kind, "week": week_label, "file_hash": file_hash})
        return {"id": entry_id, "file_hash": file_hash, "week": week_label,
                "document_date": day.isoformat(), "added_at": added, "duplicate": False}

    def list_ledger_entries(self, shop_id):
        check_case_id(shop_id)
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM shops WHERE id = ?", (shop_id,)).fetchone():
                raise CaseNotFound("Shop not found.")
            rows = db.execute(
                "SELECT * FROM ledger_entries WHERE shop_id = ? ORDER BY document_date, added_at",
                (shop_id,)).fetchall()
        return [{"id": e["id"], "file_name": e["file_name"], "file_kind": e["file_kind"],
                 "document_date": e["document_date"], "week": e["week"], "added_at": e["added_at"]}
                for e in rows]

    def delete_ledger_entry(self, shop_id, entry_id):
        check_case_id(shop_id)
        check_case_id(entry_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM shops WHERE id = ?", (shop_id,)).fetchone():
                raise CaseNotFound("Shop not found.")
            if not db.execute("DELETE FROM ledger_entries WHERE id = ? AND shop_id = ?",
                              (entry_id, shop_id)).rowcount:
                raise CaseNotFound("Ledger entry not found.")
            self._prune_blobs(db)
            db.execute("UPDATE shops SET updated_at = ? WHERE id = ?", (now(), shop_id))
            self.log(db, shop_id, "document_removed", {"entry_id": entry_id})

    def _ledger_entries(self, shop_id):
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT * FROM ledger_entries WHERE shop_id = ? ORDER BY document_date, added_at",
                (shop_id,)).fetchall()

    def _week_coverage(self, entries):
        weeks = {}
        for e in entries:
            w = e["week"]
            if w not in weeks:
                weeks[w] = {"week": w, "documents": 0, "kinds": set()}
            weeks[w]["documents"] += 1
            weeks[w]["kinds"].add(e["file_kind"])
        return [{"week": w, "documents": info["documents"], "kinds": sorted(info["kinds"])}
                for w, info in sorted(weeks.items())]

    def shop_claim_inputs(self, shop_id, as_of=None, start=None):
        """Return a shop's ledger files, effective catalog and date span to open directly in the Claim Pack."""
        check_case_id(shop_id)
        target = coerce_date(as_of)
        start_day = coerce_date(start)
        with closing(self.connect()) as db:
            shop = db.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
            if not shop:
                raise CaseNotFound("Shop not found.")
            alias_rows = db.execute("SELECT alias, sku FROM shop_aliases WHERE shop_id = ?", (shop_id,)).fetchall()
            if target is None:
                latest = db.execute(
                    "SELECT MAX(document_date) FROM ledger_entries WHERE shop_id = ?", (shop_id,)).fetchone()[0]
                target = Date.fromisoformat(latest) if latest else Date.today()
            entries = db.execute(
                "SELECT * FROM ledger_entries WHERE shop_id = ? AND document_date <= ? ORDER BY document_date, added_at",
                (shop_id, target.isoformat())).fetchall()
            blobs = {}
            for h in {e["file_hash"] for e in entries}:
                row = db.execute("SELECT data FROM blobs WHERE hash = ?", (h,)).fetchone()
                if row:
                    blobs[h] = row["data"]
        if not entries:
            raise DocumentError("Add at least one ledger document before opening a claim pack.")
        earliest = start_day.isoformat() if start_day else entries[0]["document_date"]
        if earliest > target.isoformat():
            raise DocumentError("Start date cannot be after the cutoff date.")
        files = [(e["file_name"], e["file_kind"], blobs[e["file_hash"]])
                 for e in entries if e["file_hash"] in blobs]
        effective_catalog = merge_catalog_aliases(shop["catalog"], alias_rows)
        return {"shop_id": shop_id, "name": shop["name"], "catalog": effective_catalog,
                "start": earliest, "end": target.isoformat(), "files": files}

    def shop_position(self, shop_id, as_of=None, start=None):
        check_case_id(shop_id)
        target = coerce_date(as_of, default=Date.today())
        start_day = coerce_date(start)
        with closing(self.connect()) as db:
            shop = db.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
            if not shop:
                raise CaseNotFound("Shop not found.")
            alias_rows = db.execute("SELECT alias, sku FROM shop_aliases WHERE shop_id = ?", (shop_id,)).fetchall()
            entries = db.execute(
                "SELECT * FROM ledger_entries WHERE shop_id = ? AND document_date <= ? ORDER BY document_date, added_at",
                (shop_id, target.isoformat())).fetchall()
            blobs = {}
            for h in {e["file_hash"] for e in entries}:
                row = db.execute("SELECT data FROM blobs WHERE hash = ?", (h,)).fetchone()
                if row:
                    blobs[h] = row["data"]
        effective_catalog = merge_catalog_aliases(shop["catalog"], alias_rows)
        products = load_catalog(effective_catalog)
        catalog_list = [{"sku": p.sku, "name": p.name, "base_unit": p.base_unit} for p in products.values()]
        if not entries:
            return {"shop_id": shop_id, "as_of": target.isoformat(), "start": start_day.isoformat() if start_day else None,
                    "stock": [], "documents": 0, "counted_rows": 0, "review": [],
                    "status": "provisional", "gaps": [], "catalog": catalog_list,
                    "checklist": [{"code": "empty_ledger", "severity": "blocker", "count": 1,
                                   "title": "Upload an opening count and weekly records",
                                   "detail": "No ledger documents exist on or before this date."}],
                    "readiness": {"covered_weeks": 0, "total_weeks": 0, "score": 0},
                    "coverage_attested": False}
        uploads = [(e["file_name"], e["file_kind"], blobs[e["file_hash"]])
                   for e in entries if e["file_hash"] in blobs]
        earliest = start_day.isoformat() if start_day else entries[0]["document_date"]
        if earliest > target.isoformat():
            raise DocumentError("Start date cannot be after the as-of date.")
        report = reconcile(uploads, effective_catalog, earliest, target.isoformat(), False)
        gaps, readiness = self._find_gaps(entries, target)
        return {"shop_id": shop_id, "as_of": target.isoformat(), "start": earliest,
                "stock": report["stock"], "documents": len(uploads),
                "counted_rows": report["counted_rows"], "review": report["review"],
                "status": report["status"], "gaps": gaps, "readiness": readiness,
                "checklist": report["checklist"], "catalog": catalog_list, "coverage_attested": False}

    def _find_gaps(self, entries, as_of):
        if not entries:
            return [], {"covered_weeks": 0, "total_weeks": 0, "score": 0}
        dates = sorted({Date.fromisoformat(e["document_date"]) for e in entries})
        first = dates[0]
        if first > as_of:
            return [], {"covered_weeks": 0, "total_weeks": 0, "score": 0}
        gaps = []
        total_weeks = 0
        covered_weeks = 0
        current = first - timedelta(days=first.weekday())
        while current <= as_of:
            iso = current.isocalendar()
            week_label = f"{iso[0]}-W{iso[1]:02d}"
            week_end = current + timedelta(days=6)
            has_doc = any(current <= d <= week_end for d in dates)
            if has_doc:
                total_weeks += 1
                covered_weeks += 1
            elif week_end < as_of:
                total_weeks += 1
                gaps.append(week_label)
            current = week_end + timedelta(days=1)
        score = round(100 * covered_weeks / total_weeks) if total_weeks else 0
        return gaps, {"covered_weeks": covered_weeks, "total_weeks": total_weeks, "score": score}

    def cover_check(self, shop_id, as_of=None):
        check_case_id(shop_id)
        target = coerce_date(as_of, default=Date.today())
        with closing(self.connect()) as db:
            shop = db.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
            if not shop:
                raise CaseNotFound("Shop not found.")
            alias_rows = db.execute("SELECT alias, sku FROM shop_aliases WHERE shop_id = ?", (shop_id,)).fetchall()
        sum_insured = shop["sum_insured"]
        if sum_insured is None or sum_insured <= 0:
            raise DocumentError("Set a positive sum insured on this shop before running a cover check.")
        position = self.shop_position(shop_id, target)
        effective_catalog = merge_catalog_aliases(shop["catalog"], alias_rows)
        unit_costs = self._documented_unit_costs(shop_id, effective_catalog, target)
        stock_items = []
        total_value = 0
        valued_count = 0
        unvalued_skus = []
        for item in position["stock"]:
            balance = item["balance"]
            cost_info = unit_costs.get(item["sku"])
            cost_per_unit = cost_info["unit_cost"] if cost_info else None
            if balance is not None and balance >= 0 and cost_per_unit is not None:
                value = round(balance * cost_per_unit)
                total_value += value
                valued_count += 1
            else:
                value = None
                unvalued_skus.append(item["sku"])
            stock_items.append({
                "sku": item["sku"], "name": item["name"], "balance": balance,
                "base_unit": item["base_unit"], "cost_per_unit": cost_per_unit,
                "cost_source": cost_info, "value": value,
            })
        if valued_count == 0:
            stock_value = None
            gap = None
            adequacy = "unknown"
        else:
            stock_value = total_value
            gap = sum_insured - stock_value
            if gap < 0:
                adequacy = "underinsured"
            elif unvalued_skus:
                adequacy = "partial"
            else:
                adequacy = "adequate"
        return {
            "shop_id": shop_id, "as_of": target.isoformat(),
            "sum_insured": sum_insured, "policy_number": shop["policy_number"],
            "stock_value": stock_value, "gap": gap, "adequacy": adequacy,
            "valued_skus": valued_count, "unvalued_skus": unvalued_skus,
            "items": stock_items, "position_status": position["status"],
            "gaps_in_records": position["gaps"], "readiness": position["readiness"],
            "notice": COVER_NOTICE,
        }

    def _documented_unit_costs(self, shop_id, catalog_text, as_of):
        """Return latest documented invoice unit cost and source trace per catalog SKU."""
        products = load_catalog(catalog_text)
        matcher = ItemMatcher(products)
        with closing(self.connect()) as db:
            entries = db.execute(
                "SELECT file_hash, file_name, document_date FROM ledger_entries "
                "WHERE shop_id = ? AND file_kind = 'invoice' AND document_date <= ? "
                "ORDER BY document_date DESC, added_at DESC",
                (shop_id, as_of.isoformat())).fetchall()
            blobs = {}
            for e in entries:
                h = e["file_hash"]
                if h not in blobs:
                    row = db.execute("SELECT data FROM blobs WHERE hash = ?", (h,)).fetchone()
                    if row:
                        blobs[h] = row["data"]
        parsed_docs = []
        identity_hashes = {}
        seen_hashes = set()
        for e in entries:
            file_hash = e["file_hash"]
            if file_hash in seen_hashes:
                continue
            seen_hashes.add(file_hash)
            data = blobs.get(file_hash)
            if not data:
                continue
            try:
                doc = parse_document(e["file_name"], "invoice", data)
            except (DocumentError, OSError, RuntimeError):
                continue
            identity = (doc.issuer.strip().casefold(), doc.reference.strip().casefold())
            identity_hashes.setdefault(identity, set()).add(file_hash)
            parsed_docs.append((identity, doc))
        latest_costs = {}
        for identity, doc in parsed_docs:
            if len(identity_hashes[identity]) > 1:
                continue
            for row in reversed(doc.rows):
                if row.day > as_of:
                    continue
                amount = parse_unit_cost(row.unit_cost)
                if amount is None:
                    continue
                sku, _, _, _ = matcher.resolve(row.item, row.sku)
                if sku is None:
                    continue
                candidate = {
                    "unit_cost": amount,
                    "document_id": doc.reference,
                    "file": doc.name,
                    "date": row.day.isoformat(),
                    "line": row.source.line,
                }
                existing = latest_costs.get(sku)
                if existing is None or candidate["date"] > existing["date"]:
                    latest_costs[sku] = candidate
        return latest_costs

    def delete_shop(self, shop_id):
        check_case_id(shop_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("DELETE FROM shops WHERE id = ?", (shop_id,)).rowcount:
                raise CaseNotFound("Shop not found.")
            self._prune_blobs(db)
            self.log(db, shop_id, "shop_deleted", {})

    def broker_summary(self):
        """Portfolio readiness and cover-adequacy summary across all shops for broker operations."""
        shops = self.list_shops()
        rows = []
        total_sum_insured = 0
        total_stock_value = 0
        claim_ready_count = 0
        underinsured_count = 0
        partial_or_unknown_count = 0
        for shop in shops:
            as_of = shop["latest_document_date"] or Date.today().isoformat()
            pos = self.shop_position(shop["id"], as_of)
            readiness = pos["readiness"]["score"]
            gaps = len(pos["gaps"])
            has_opening = any(item["opening"] is not None for item in pos["stock"])
            claim_ready = bool(shop["entries"] >= 2 and has_opening and readiness >= 80)
            if claim_ready:
                claim_ready_count += 1
            if shop["sum_insured"] and shop["sum_insured"] > 0:
                total_sum_insured += shop["sum_insured"]
                cc = self.cover_check(shop["id"], as_of)
                stock_value = cc["stock_value"]
                adequacy = cc["adequacy"]
                gap = cc["gap"]
                if stock_value is not None:
                    total_stock_value += stock_value
                if adequacy == "underinsured":
                    underinsured_count += 1
                elif adequacy in {"partial", "unknown"}:
                    partial_or_unknown_count += 1
            else:
                stock_value = None
                adequacy = "no_policy"
                gap = None
                partial_or_unknown_count += 1
            rows.append({
                "shop_id": shop["id"], "name": shop["name"], "policy_number": shop["policy_number"],
                "sum_insured": shop["sum_insured"], "entries": shop["entries"], "as_of": as_of,
                "readiness_score": readiness, "gap_weeks": gaps, "claim_ready": claim_ready,
                "stock_value": stock_value, "gap": gap, "adequacy": adequacy,
            })
        return {
            "total_shops": len(rows),
            "claim_ready_shops": claim_ready_count,
            "underinsured_shops": underinsured_count,
            "partial_or_unknown_shops": partial_or_unknown_count,
            "total_sum_insured": total_sum_insured,
            "total_documented_stock_value": total_stock_value,
            "shops": rows,
            "notice": COVER_NOTICE,
        }

    def audit_intact(self):
        """Recompute every audit entry hash and its link to the entry before it."""
        previous = None
        with closing(self.connect()) as db:
            for row in db.execute("SELECT * FROM audit ORDER BY seq"):
                expected = digest({"case_id": row["case_id"], "at": row["at"], "actor": row["actor"],
                                   "action": row["action"], "detail": json.loads(row["detail"]),
                                   "previous_hash": previous})
                if row["previous_hash"] != previous or row["entry_hash"] != expected:
                    return False
                previous = row["entry_hash"]
        return True

    def integrity_check(self):
        """Verify audit hash chain, every sealed version chain and all stored blob checksums."""
        problems = []
        audit_ok = self.audit_intact()
        if not audit_ok:
            problems.append("Audit hash chain verification failed.")
        versions_checked = 0
        referenced_hashes = set()
        with closing(self.connect()) as db:
            cases_count = db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
            shops_count = db.execute("SELECT COUNT(*) FROM shops").fetchone()[0]
            audit_count = db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]

            prev_by_case = {}
            num_by_case = {}
            for row in db.execute("SELECT * FROM versions ORDER BY case_id, number"):
                versions_checked += 1
                cid, num = row["case_id"], row["number"]
                expected_num = num_by_case.get(cid, 0) + 1
                expected_prev = prev_by_case.get(cid)
                if num != expected_num:
                    problems.append(f"Case {cid[:8]} version numbering gap at version {num}.")
                if row["previous_seal"] != expected_prev:
                    problems.append(f"Case {cid[:8]} version {num} previous_seal link mismatch.")
                try:
                    inputs = json.loads(row["inputs"])
                    report = json.loads(row["report"])
                    expected_seal = seal_of(cid, num, row["created_at"], row["previous_seal"], inputs, report)
                    if expected_seal != row["seal"]:
                        problems.append(f"Case {cid[:8]} version {num} seal does not match stored content.")
                    for f in inputs.get("files", []):
                        referenced_hashes.add(f["hash"])
                    if isinstance(inputs.get("gstr2b"), dict) and inputs["gstr2b"].get("hash"):
                        referenced_hashes.add(inputs["gstr2b"]["hash"])
                except (ValueError, KeyError, TypeError):
                    problems.append(f"Case {cid[:8]} version {num} has malformed JSON payload.")
                prev_by_case[cid] = row["seal"]
                num_by_case[cid] = num

            for row in db.execute("SELECT file_hash FROM ledger_entries"):
                referenced_hashes.add(row["file_hash"])
            for row in db.execute("SELECT file_hash FROM scan_extractions"):
                referenced_hashes.add(row["file_hash"])

            stored_hashes = set()
            blobs_checked = 0
            for row in db.execute("SELECT hash, size, data FROM blobs"):
                blobs_checked += 1
                h, sz, data = row["hash"], row["size"], row["data"]
                stored_hashes.add(h)
                if len(data) != sz or hashlib.sha256(data).hexdigest() != h:
                    problems.append(f"Stored blob {h[:12]} failed SHA-256 byte check.")

            for missing in sorted(referenced_hashes - stored_hashes):
                problems.append(f"Referenced source blob {missing[:12]} is missing from vault.")

        return {
            "ok": len(problems) == 0,
            "audit_intact": audit_ok,
            "versions_checked": versions_checked,
            "blobs_checked": blobs_checked,
            "audit_entries": audit_count,
            "cases": cases_count,
            "shops": shops_count,
            "problems": problems,
        }

    def save_scan_extraction(self, name, raw_bytes, kind, provider, model, extracted, ocr_text=""):
        """Persist a camera/document scan's raw bytes and full Vision LLM + OCR extraction into SQLite."""
        check_upload(name, kind, raw_bytes)
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
        scan_id = uuid.uuid4().hex
        created = now()
        ext = plain(extracted) if isinstance(extracted, dict) else {}
        doc_id = str(ext.get("document_id") or "")[:64]
        doc_date = ext.get("document_date")
        if doc_date is not None:
            doc_date = str(doc_date)[:20]
        issuer = str(ext.get("issuer") or "")[:120]
        issuer_gstin = str(ext.get("issuer_gstin") or "")[:32]
        buyer_name = str(ext.get("buyer_name") or "")[:120]
        inv_total = ext.get("invoice_total")
        if not isinstance(inv_total, (int, float)) or isinstance(inv_total, bool):
            inv_total = None
        safe_ocr = str(ocr_text or "")[:16000]
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT COUNT(*) FROM scan_extractions").fetchone()[0]
            if count >= MAX_SCAN_EXTRACTIONS:
                oldest = db.execute(
                    "SELECT id FROM scan_extractions ORDER BY created_at ASC LIMIT ?",
                    (count - MAX_SCAN_EXTRACTIONS + 1,),
                ).fetchall()
                for row in oldest:
                    db.execute("DELETE FROM scan_extractions WHERE id = ?", (row["id"],))
            db.execute("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", (file_hash, len(raw_bytes), raw_bytes))
            db.execute(
                "INSERT INTO scan_extractions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    scan_id, file_hash, name, kind, doc_id, doc_date, issuer, issuer_gstin,
                    buyer_name, inv_total, str(provider)[:40], str(model)[:80],
                    canonical(ext).decode(), safe_ocr, created,
                ),
            )
            self.log(db, scan_id, "scan_extracted", {
                "file_hash": file_hash, "kind": kind, "provider": str(provider)[:40],
                "items": len(ext.get("items") or []),
            })
        return {
            "id": scan_id,
            "file_hash": file_hash,
            "file_name": name,
            "document_kind": kind,
            "document_id": doc_id,
            "document_date": doc_date,
            "issuer": issuer,
            "issuer_gstin": issuer_gstin,
            "buyer_name": buyer_name,
            "invoice_total": inv_total,
            "provider": str(provider)[:40],
            "model": str(model)[:80],
            "item_count": len(ext.get("items") or []),
            "extracted": ext,
            "created_at": created,
        }

    def list_scan_extractions(self, limit=50):
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT * FROM scan_extractions ORDER BY created_at DESC LIMIT ?",
                (max(1, min(int(limit), 200)),),
            ).fetchall()
        out = []
        for r in rows:
            ext = json.loads(r["extracted_json"])
            out.append({
                "id": r["id"],
                "file_hash": r["file_hash"],
                "file_name": r["file_name"],
                "document_kind": r["document_kind"],
                "document_id": r["document_id"],
                "document_date": r["document_date"],
                "issuer": r["issuer"],
                "issuer_gstin": r["issuer_gstin"],
                "buyer_name": r["buyer_name"],
                "invoice_total": r["invoice_total"],
                "provider": r["provider"],
                "model": r["model"],
                "item_count": len(ext.get("items") or []),
                "extracted": ext,
                "created_at": r["created_at"],
            })
        return out

    def get_scan_extraction(self, scan_id):
        check_case_id(scan_id)
        with closing(self.connect()) as db:
            r = db.execute("SELECT * FROM scan_extractions WHERE id = ?", (scan_id,)).fetchone()
            if not r:
                raise CaseNotFound("Scan record not found.")
            blob = db.execute("SELECT data FROM blobs WHERE hash = ?", (r["file_hash"],)).fetchone()
        ext = json.loads(r["extracted_json"])
        return {
            "id": r["id"],
            "file_hash": r["file_hash"],
            "file_name": r["file_name"],
            "document_kind": r["document_kind"],
            "document_id": r["document_id"],
            "document_date": r["document_date"],
            "issuer": r["issuer"],
            "issuer_gstin": r["issuer_gstin"],
            "buyer_name": r["buyer_name"],
            "invoice_total": r["invoice_total"],
            "provider": r["provider"],
            "model": r["model"],
            "item_count": len(ext.get("items") or []),
            "extracted": ext,
            "ocr_text": r["ocr_text"],
            "created_at": r["created_at"],
            "raw_bytes": bytes(blob["data"]) if blob else b"",
        }

    def delete_scan_extraction(self, scan_id):
        check_case_id(scan_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT file_hash FROM scan_extractions WHERE id = ?", (scan_id,)).fetchone()
            if not row:
                raise CaseNotFound("Scan record not found.")
            db.execute("DELETE FROM scan_extractions WHERE id = ?", (scan_id,))
            self.log(db, scan_id, "scan_deleted", {"file_hash": row["file_hash"]})
            self._prune_blobs(db)
        return {"deleted": scan_id}

    def privacy_overview(self):
        """Return a complete DPDP compliance posture, local storage inventory, consent ledger and share inventory."""
        current_time = now()
        db_file = Path(self.path)
        db_bytes = db_file.stat().st_size if db_file.is_file() else 0
        health = self.integrity_check()
        with closing(self.connect()) as db:
            sec_del = db.execute("PRAGMA secure_delete").fetchone()[0]
            fk_on = db.execute("PRAGMA foreign_keys").fetchone()[0]
            n_cases = db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
            n_versions = db.execute("SELECT COUNT(*) FROM versions").fetchone()[0]
            blob_row = db.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(size), 0) AS bytes FROM blobs").fetchone()
            n_shops = db.execute("SELECT COUNT(*) FROM shops").fetchone()[0]
            n_ledger = db.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0]
            n_scans = db.execute("SELECT COUNT(*) FROM scan_extractions").fetchone()[0]
            latest_ver = db.execute("SELECT seal, number, created_at FROM versions ORDER BY created_at DESC, number DESC LIMIT 1").fetchone()

            case_titles = {r["id"]: r["title"] for r in db.execute("SELECT id, title FROM cases").fetchall()}
            shop_names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM shops").fetchall()}

            share_rows = db.execute("SELECT * FROM shares ORDER BY created_at DESC, token").fetchall()
            consent_rows = db.execute("SELECT * FROM consents ORDER BY granted_at DESC, id").fetchall()

        active_shares_by_case = {}
        shares_out = []
        n_active_shares = 0
        n_masked_active = 0
        for s in share_rows:
            st = "revoked" if s["revoked_at"] else ("expired" if s["expires_at"] <= current_time else "active")
            if st == "active":
                n_active_shares += 1
                if s["redact_pii"]:
                    n_masked_active += 1
                active_shares_by_case[s["case_id"]] = active_shares_by_case.get(s["case_id"], 0) + 1
            shares_out.append({
                "token": s["token"],
                "token_prefix": s["token"][:8],
                "url": f"/share/{s['token']}",
                "case_id": s["case_id"],
                "case_title": case_titles.get(s["case_id"], "Deleted case"),
                "version": s["version"],
                "label": s["label"] or "",
                "state": st,
                "redact_pii": bool(s["redact_pii"]),
                "created_at": s["created_at"],
                "expires_at": s["expires_at"],
                "revoked_at": s["revoked_at"],
            })

        consents_out = []
        n_active_consents = 0
        n_withdrawn_consents = 0
        for c in consent_rows:
            is_active = not bool(c["withdrawn_at"])
            if is_active:
                n_active_consents += 1
            else:
                n_withdrawn_consents += 1
            if c["subject_type"] == "workspace":
                subj_label = "Local device workspace"
            elif c["subject_type"] == "case":
                subj_label = case_titles.get(c["subject_id"], f"Case {c['subject_id'][:8]}")
            else:
                subj_label = shop_names.get(c["subject_id"], f"Shop {c['subject_id'][:8]}")
            consents_out.append({
                "id": c["id"],
                "subject_id": c["subject_id"],
                "subject_type": c["subject_type"],
                "subject_label": subj_label,
                "purpose": c["purpose"],
                "purpose_description": CONSENT_PURPOSE_DETAILS.get(c["purpose"], c["purpose"]),
                "notice_version": c["notice_version"],
                "granted_by": c["granted_by"],
                "granted_at": c["granted_at"],
                "withdrawn_at": c["withdrawn_at"],
                "state": "active" if is_active else "withdrawn",
                "active_shares": active_shares_by_case.get(c["subject_id"], 0) if c["purpose"] == "claim_evidence_share" else 0,
            })

        return {
            "notice_version": CONSENT_NOTICE_VERSION,
            "residency": {
                "mode": "local_device_only",
                "binding": "127.0.0.1 loopback (Host + Origin CSRF gated)",
                "cloud_vault_storage": False,
                "db_file": db_file.name,
                "db_bytes": db_bytes,
                "secure_delete_pragma": bool(sec_del),
                "foreign_keys_pragma": bool(fk_on),
                "audit_chain_intact": bool(health["ok"]),
                "audit_entries": health["audit_entries"],
            },
            "counts": {
                "cases": n_cases,
                "sealed_versions": n_versions,
                "stored_blobs": blob_row["cnt"],
                "blob_bytes": blob_row["bytes"],
                "shops": n_shops,
                "ledger_entries": n_ledger,
                "stored_scans": n_scans,
                "active_shares": n_active_shares,
                "masked_active_shares": n_masked_active,
                "inactive_shares": len(share_rows) - n_active_shares,
                "active_consents": n_active_consents,
                "withdrawn_consents": n_withdrawn_consents,
            },
            "cloud_llm_consent": self.is_cloud_llm_allowed(),
            "latest_seal": latest_ver["seal"] if latest_ver else None,
            "consents": consents_out,
            "shares": shares_out,
            "redaction_categories": list(REDACTION_CATEGORIES),
            "purpose_catalog": dict(CONSENT_PURPOSE_DETAILS),
        }

    def revoke_all_shares_and_withdraw(self):
        """Atomically withdraw all active sharing consents and revoke all surveyor links across the vault."""
        ts = now()
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            withdrawn_consents = db.execute(
                "UPDATE consents SET withdrawn_at = ? WHERE purpose = 'claim_evidence_share' AND withdrawn_at IS NULL",
                (ts,),
            ).rowcount
            revoked_shares = db.execute(
                "UPDATE shares SET revoked_at = ? WHERE revoked_at IS NULL",
                (ts,),
            ).rowcount
            self.log(db, WORKSPACE_SUBJECT_ID, "privacy_all_shares_revoked", {
                "revoked_shares": revoked_shares,
                "withdrawn_consents": withdrawn_consents,
            })
        return {"revoked_shares": revoked_shares, "withdrawn_consents": withdrawn_consents, "at": ts}

    def purge_scan_archive(self):
        """Delete all stored scan extraction records, zero unreferenced scan blobs and compact SQLite pages."""
        with self.lock, closing(self.connect()) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                blobs_before = db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]
                purged_scans = db.execute("DELETE FROM scan_extractions").rowcount
                self._prune_blobs(db)
                blobs_after = db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]
                pruned_blobs = max(0, blobs_before - blobs_after)
                self.log(db, WORKSPACE_SUBJECT_ID, "privacy_scans_purged", {
                    "purged_scans": purged_scans,
                    "pruned_blobs": pruned_blobs,
                })
            db.execute("VACUUM")
        return {"purged_scans": purged_scans, "pruned_blobs": pruned_blobs}

    def erase_all_local_data(self, confirm_phrase, *, double_confirm=False):
        """Exercise complete on-device Right to Erasure with secure_delete page zeroing and VACUUM compaction."""
        if not isinstance(confirm_phrase, str) or confirm_phrase.strip() != "ERASE LOCAL VAULT":
            raise DocumentError('Type exact confirmation "ERASE LOCAL VAULT" to erase all local records.')
        if not double_confirm:
            raise DocumentError('Set double_confirm to true after the countdown to proceed with erasure.')
        with self.lock, closing(self.connect()) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                n_cases = db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
                n_shops = db.execute("SELECT COUNT(*) FROM shops").fetchone()[0]
                n_scans = db.execute("SELECT COUNT(*) FROM scan_extractions").fetchone()[0]
                n_blobs = db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]
                n_shares = db.execute("SELECT COUNT(*) FROM shares").fetchone()[0]
                db.execute("DELETE FROM review_comments")
                db.execute("DELETE FROM shares")
                db.execute("DELETE FROM versions")
                db.execute("DELETE FROM cases")
                db.execute("DELETE FROM shop_aliases")
                db.execute("DELETE FROM ledger_entries")
                db.execute("DELETE FROM shops")
                db.execute("DELETE FROM scan_extractions")
                db.execute("DELETE FROM consents")
                db.execute("DELETE FROM soft_deleted")
                db.execute("DELETE FROM blobs")
                db.execute("DELETE FROM audit")
                self.log(db, WORKSPACE_SUBJECT_ID, "vault_erased", {
                    "cases": n_cases,
                    "shops": n_shops,
                    "scans": n_scans,
                    "shares": n_shares,
                    "blobs": n_blobs,
                })
            db.execute("VACUUM")
        return {
            "erased": True,
            "cases_erased": n_cases,
            "shops_erased": n_shops,
            "scans_erased": n_scans,
            "shares_erased": n_shares,
            "blobs_erased": n_blobs,
        }

    def get_audit_trail(self, params=None):
        """Return the full audit trail with optional filters and pagination."""
        params = params or {}
        limit = min(int(params.get("limit", [200])[0] if isinstance(params.get("limit"), list) else params.get("limit", 200)), 500)
        offset = int(params.get("offset", [0])[0] if isinstance(params.get("offset"), list) else params.get("offset", 0))
        action_filter = (params.get("action", [None])[0] if isinstance(params.get("action"), list) else params.get("action"))
        with closing(self.connect()) as db:
            total = db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
            clauses, bind = [], []
            if action_filter:
                clauses.append("action = ?")
                bind.append(action_filter)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            bind.extend([limit, offset])
            rows = db.execute(
                f"SELECT * FROM audit{where} ORDER BY seq DESC LIMIT ? OFFSET ?", bind
            ).fetchall()
        entries = [{"seq": r["seq"], "case_id": r["case_id"], "at": r["at"], "actor": r["actor"],
                    "action": r["action"], "detail": json.loads(r["detail"]) if r["detail"].startswith("{") else r["detail"],
                    "entry_hash": r["entry_hash"]} for r in rows]
        return {"entries": entries, "total": total, "limit": limit, "offset": offset}

    def list_soft_deleted(self):
        """Return all recoverable soft-deleted records that have not expired or been restored."""
        cutoff = now()
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT * FROM soft_deleted WHERE restored_at IS NULL AND expires_at > ? ORDER BY deleted_at DESC",
                (cutoff,)
            ).fetchall()
        return [{"id": r["id"], "table_name": r["table_name"], "record_id": r["record_id"],
                 "record_title": r["record_title"], "deleted_at": r["deleted_at"],
                 "expires_at": r["expires_at"]} for r in rows]

    def restore_from_trash(self, trash_id):
        """Restore a soft-deleted case from the trash bin, including all sealed versions."""
        check_case_id(trash_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM soft_deleted WHERE id = ? AND restored_at IS NULL", (trash_id,)).fetchone()
            if not row:
                raise CaseNotFound("Trash record not found or already restored.")
            if row["expires_at"] < now():
                raise DocumentError("This record has expired and can no longer be restored.")
            data = json.loads(row["record_data"])
            if row["table_name"] == "cases":
                existing = db.execute("SELECT 1 FROM cases WHERE id = ?", (row["record_id"],)).fetchone()
                if existing:
                    raise DocumentError("A case with this ID already exists. Cannot restore.")
                restored_at = now()
                db.execute("INSERT INTO cases VALUES (?,?,?,?)",
                           (row["record_id"], data["title"], data["created_at"],
                            data.get("updated_at", restored_at)))
                for v in data.get("versions", []):
                    db.execute(
                        "INSERT OR IGNORE INTO versions (case_id, number, created_at, actor, inputs, report, seal, previous_seal) VALUES (?,?,?,?,?,?,?,?)",
                        (v["case_id"], v["number"], v["created_at"], v["actor"],
                         v["inputs"] if isinstance(v["inputs"], str) else json.dumps(v["inputs"], ensure_ascii=True, sort_keys=True),
                         v["report"] if isinstance(v["report"], str) else json.dumps(v["report"], ensure_ascii=True, sort_keys=True),
                         v["seal"], v.get("previous_seal")))
                db.execute("UPDATE soft_deleted SET restored_at = ? WHERE id = ?", (restored_at, trash_id))
                self.log(db, row["record_id"], "case_restored_from_trash",
                         {"trash_id": trash_id, "title": data["title"],
                          "versions_restored": len(data.get("versions", []))})
        return {"restored": True, "case_id": row["record_id"], "title": data["title"],
                "versions_restored": len(data.get("versions", []))}

    def permanent_delete_from_trash(self, trash_id):
        """Permanently delete a soft-deleted record with no recovery."""
        check_case_id(trash_id)
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM soft_deleted WHERE id = ?", (trash_id,)).fetchone()
            if not row:
                raise CaseNotFound("Trash record not found.")
            db.execute("DELETE FROM soft_deleted WHERE id = ?", (trash_id,))
            self._prune_blobs(db)
            self.log(db, row["record_id"], "case_permanently_deleted",
                     {"trash_id": trash_id, "table": row["table_name"]})
        return {"permanently_deleted": True, "record_id": row["record_id"]}

    def all_history_records(self):
        """Aggregate all historical invoices, documents, and photos across scans, cases, and shop ledgers."""
        with self.lock, closing(self.connect()) as db:
            blob_sizes = {r["hash"]: r["size"] for r in db.execute("SELECT hash, size FROM blobs").fetchall()}
            case_titles = {r["id"]: r["title"] for r in db.execute("SELECT id, title FROM cases").fetchall()}
            shop_names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM shops").fetchall()}
            scan_rows = db.execute("SELECT * FROM scan_extractions ORDER BY created_at DESC").fetchall()
            ver_rows = db.execute("SELECT * FROM versions ORDER BY created_at ASC, number ASC").fetchall()
            ledger_rows = db.execute("SELECT * FROM ledger_entries ORDER BY added_at DESC").fetchall()

            by_hash = {}

            def ensure_rec(fhash, fname, kind, seen_at):
                if fhash not in by_hash:
                    mtype, is_photo = _media_meta_for_name(fname)
                    by_hash[fhash] = {
                        "file_hash": fhash,
                        "file_name": fname,
                        "media_type": mtype,
                        "is_photo": is_photo,
                        "size_bytes": blob_sizes.get(fhash, 0),
                        "blob_url": f"/api/history/blob/{fhash}",
                        "document_kind": kind or "document",
                        "document_id": "",
                        "document_date": "",
                        "issuer": "",
                        "issuer_gstin": "",
                        "buyer_name": "",
                        "invoice_total": None,
                        "provider": "",
                        "model": "",
                        "origins": [],
                        "origin_types": [],
                        "refs": [],
                        "items": [],
                        "excerpts": [],
                        "ocr_text": "",
                        "first_seen_at": seen_at or "",
                        "last_seen_at": seen_at or "",
                    }
                rec = by_hash[fhash]
                if seen_at:
                    if not rec["first_seen_at"] or seen_at < rec["first_seen_at"]:
                        rec["first_seen_at"] = seen_at
                    if not rec["last_seen_at"] or seen_at > rec["last_seen_at"]:
                        rec["last_seen_at"] = seen_at
                if fname and (not rec["file_name"] or rec["file_name"] == "document"):
                    mtype, is_photo = _media_meta_for_name(fname)
                    rec["file_name"] = fname
                    rec["media_type"] = mtype
                    rec["is_photo"] = is_photo
                if kind and rec["document_kind"] in {"", "document"}:
                    rec["document_kind"] = kind
                return rec

            def add_origin(rec, origin_type, label, ref_obj):
                if label not in rec["origins"]:
                    rec["origins"].append(label)
                if origin_type not in rec["origin_types"]:
                    rec["origin_types"].append(origin_type)
                if len(rec["refs"]) < 12:
                    rec["refs"].append(ref_obj)

            # 1. Camera & AI Scan Extractions
            for s in scan_rows:
                fhash = s["file_hash"]
                if fhash not in blob_sizes:
                    continue
                rec = ensure_rec(fhash, s["file_name"], s["document_kind"], s["created_at"])
                prov_tag = f"{s['provider']}:{s['model']}" if s["provider"] else "OCR"
                add_origin(rec, "scan", f"Camera/AI Scan ({s['provider'] or 'local'})", {
                    "type": "scan", "scan_id": s["id"], "at": s["created_at"], "provider": prov_tag,
                })
                if s["document_id"] and not rec["document_id"]:
                    rec["document_id"] = s["document_id"]
                if s["document_date"] and not rec["document_date"]:
                    rec["document_date"] = s["document_date"]
                if s["issuer"] and not rec["issuer"]:
                    rec["issuer"] = s["issuer"]
                if s["issuer_gstin"] and not rec["issuer_gstin"]:
                    rec["issuer_gstin"] = s["issuer_gstin"]
                if s["buyer_name"] and not rec["buyer_name"]:
                    rec["buyer_name"] = s["buyer_name"]
                if s["invoice_total"] is not None and rec["invoice_total"] is None:
                    rec["invoice_total"] = s["invoice_total"]
                if s["provider"] and not rec["provider"]:
                    rec["provider"] = s["provider"]
                    rec["model"] = s["model"] or ""
                if s["ocr_text"] and not rec["ocr_text"]:
                    rec["ocr_text"] = s["ocr_text"]
                try:
                    ext = json.loads(s["extracted_json"])
                except ValueError:
                    ext = {}
                if not rec["items"] and isinstance(ext.get("items"), list):
                    for idx, it in enumerate(ext["items"][:50], start=1):
                        if isinstance(it, dict):
                            rec["items"].append({
                                "line": idx,
                                "sku": str(it.get("sku") or ""),
                                "item": str(it.get("item") or ""),
                                "quantity": str(it.get("quantity") or ""),
                                "unit": str(it.get("unit") or ""),
                                "factor": str(it.get("units_per_pack") or ""),
                                "unit_cost": str(it.get("unit_cost") or ""),
                                "excerpt": str(it.get("source_excerpt") or ""),
                            })

            # 2. Sealed Case Versions
            for v in ver_rows:
                cid = v["case_id"]
                ctitle = case_titles.get(cid, f"Case {cid[:8]}")
                vnum = v["number"]
                vtime = v["created_at"]
                try:
                    inputs = json.loads(v["inputs"])
                    report = json.loads(v["report"])
                except ValueError:
                    continue
                doc_meta_by_hash = {
                    d.get("hash"): d
                    for d in (report.get("documents") or [])
                    if isinstance(d, dict) and d.get("hash")
                }
                items_by_hash = {}
                excerpts_by_hash = {}
                dates_by_hash = {}
                for sk_row in report.get("stock") or []:
                    if not isinstance(sk_row, dict):
                        continue
                    sk_code = str(sk_row.get("sku") or "")
                    sk_name = str(sk_row.get("name") or "")
                    for ev in sk_row.get("evidence") or []:
                        src = ev.get("source") or {}
                        dh = src.get("document_hash")
                        if not dh:
                            continue
                        items_by_hash.setdefault(dh, []).append({
                            "line": src.get("line") or 1,
                            "sku": sk_code,
                            "item": sk_name,
                            "quantity": str(ev.get("quantity") or ""),
                            "unit": str(ev.get("unit") or ""),
                            "factor": str(ev.get("factor") or ""),
                            "unit_cost": "",
                            "excerpt": str(src.get("text") or ""),
                        })
                        if src.get("text"):
                            excerpts_by_hash.setdefault(dh, []).append(str(src["text"]))
                        if ev.get("date"):
                            dates_by_hash.setdefault(dh, str(ev["date"]))
                for bucket in ("review", "excluded"):
                    for row_item in report.get(bucket) or []:
                        src = (row_item.get("source") or {}) if isinstance(row_item, dict) else {}
                        dh = src.get("document_hash")
                        if dh and src.get("text"):
                            excerpts_by_hash.setdefault(dh, []).append(str(src["text"]))

                for fin in inputs.get("files") or []:
                    fhash = fin.get("hash")
                    if not fhash or fhash not in blob_sizes:
                        continue
                    rec = ensure_rec(fhash, fin.get("name") or "document", fin.get("kind") or "document", vtime)
                    add_origin(rec, "case", f"Case: {ctitle} (v{vnum})", {
                        "type": "case", "case_id": cid, "case_title": ctitle, "version": vnum, "at": vtime,
                    })
                    dmeta = doc_meta_by_hash.get(fhash) or {}
                    if dmeta.get("document_id") and not rec["document_id"]:
                        rec["document_id"] = str(dmeta["document_id"])
                    if dmeta.get("issuer") and not rec["issuer"]:
                        rec["issuer"] = str(dmeta["issuer"])
                    einv = dmeta.get("einvoice")
                    if isinstance(einv, dict) and einv.get("seller_gstin") and not rec["issuer_gstin"]:
                        rec["issuer_gstin"] = str(einv["seller_gstin"])
                    if dates_by_hash.get(fhash) and not rec["document_date"]:
                        rec["document_date"] = dates_by_hash[fhash]
                    if not rec["items"] and items_by_hash.get(fhash):
                        rec["items"] = items_by_hash[fhash][:50]
                    for exc_txt in excerpts_by_hash.get(fhash, []):
                        if exc_txt not in rec["excerpts"] and len(rec["excerpts"]) < 20:
                            rec["excerpts"].append(exc_txt)

                gin = inputs.get("gstr2b")
                if isinstance(gin, dict) and gin.get("hash") in blob_sizes:
                    ghash = gin["hash"]
                    rec = ensure_rec(ghash, gin.get("name") or "gstr2b.csv", "gstr2b", vtime)
                    add_origin(rec, "case", f"Case GSTR-2B: {ctitle} (v{vnum})", {
                        "type": "case", "case_id": cid, "case_title": ctitle, "version": vnum, "at": vtime,
                    })
                    gsum = report.get("gstr2b")
                    if isinstance(gsum, dict):
                        for bucket in ("matched", "missing_from_uploads"):
                            for grow in (gsum.get(bucket) or [])[:25]:
                                if isinstance(grow, dict):
                                    line_s = f"{grow.get('invoice_number', '')} {grow.get('supplier_name', '')} {grow.get('supplier_gstin', '')} {grow.get('invoice_date', '')}".strip()
                                    if line_s and line_s not in rec["excerpts"] and len(rec["excerpts"]) < 25:
                                        rec["excerpts"].append(line_s)

            # 3. Shop Weekly Ledger Entries
            for le in ledger_rows:
                fhash = le["file_hash"]
                if fhash not in blob_sizes:
                    continue
                sname = shop_names.get(le["shop_id"], f"Shop {le['shop_id'][:8]}")
                rec = ensure_rec(fhash, le["file_name"], le["file_kind"], le["added_at"])
                add_origin(rec, "ledger", f"Shop Ledger: {sname} ({le['week']})", {
                    "type": "ledger", "shop_id": le["shop_id"], "shop_name": sname,
                    "entry_id": le["id"], "week": le["week"], "at": le["added_at"],
                })
                if le["document_date"] and not rec["document_date"]:
                    rec["document_date"] = le["document_date"]
                suffix = PurePath(le["file_name"]).suffix.lower()
                if not rec["items"] and suffix in {".csv", ".txt"}:
                    blob_row = db.execute("SELECT data FROM blobs WHERE hash = ?", (fhash,)).fetchone()
                    if blob_row:
                        try:
                            parsed_doc = parse_document(le["file_name"], le["file_kind"], bytes(blob_row["data"]))
                            if parsed_doc.reference and not rec["document_id"]:
                                rec["document_id"] = parsed_doc.reference
                            if parsed_doc.issuer and not rec["issuer"]:
                                rec["issuer"] = parsed_doc.issuer
                            for r_mov in parsed_doc.rows[:50]:
                                rec["items"].append({
                                    "line": r_mov.source.line,
                                    "sku": r_mov.sku,
                                    "item": r_mov.item,
                                    "quantity": r_mov.quantity,
                                    "unit": r_mov.unit,
                                    "factor": r_mov.factor,
                                    "unit_cost": r_mov.unit_cost,
                                    "excerpt": r_mov.source.text,
                                })
                                if r_mov.source.text and len(rec["excerpts"]) < 20:
                                    rec["excerpts"].append(r_mov.source.text)
                        except DocumentError:
                            pass

        records = list(by_hash.values())
        for rec in records:
            rec["item_count"] = len(rec["items"])
        records.sort(key=lambda r: (r["last_seen_at"] or "", r["document_date"] or "", r["file_name"]), reverse=True)
        return records

    def document_history(self, *, query="", kind="", photos_only=False, origin=""):
        """Return unified invoice & photo timeline, archive statistics, and optional Hybrid RAG filtered results."""
        all_records = self.all_history_records()
        all_chunks = build_rag_chunks(all_records)
        by_kind = {}
        by_origin = {"case": 0, "ledger": 0, "scan": 0}
        total_photos = 0
        total_invoices = 0
        total_bytes = 0
        total_items = 0
        for rec in all_records:
            dk = rec["document_kind"] or "document"
            by_kind[dk] = by_kind.get(dk, 0) + 1
            if dk == "invoice":
                total_invoices += 1
            if rec["is_photo"]:
                total_photos += 1
            total_bytes += int(rec.get("size_bytes") or 0)
            total_items += int(rec.get("item_count") or 0)
            for ot in rec.get("origin_types") or []:
                if ot in by_origin:
                    by_origin[ot] += 1

        kind_clean = str(kind or "").strip().lower()
        origin_clean = str(origin or "").strip().lower()
        q_clean = str(query or "").strip()

        filtered = [
            r
            for r in all_records
            if (not photos_only or r["is_photo"])
            and (not kind_clean or r["document_kind"].lower() == kind_clean)
            and (not origin_clean or origin_clean in (r.get("origin_types") or []))
        ]

        if q_clean and filtered:
            sub_chunks = build_rag_chunks(filtered)
            hits = retrieve_rag(q_clean, sub_chunks, top_k=25)
            by_hash = {r["file_hash"]: r for r in filtered}
            cites = build_rag_citations(hits, by_hash)
            ranked_records = []
            for cite in cites:
                rec = dict(by_hash[cite["file_hash"]])
                rec["rag_score"] = cite["score"]
                rec["rag_snippets"] = cite["snippets"]
                rec["matched_terms"] = cite["matched_terms"]
                ranked_records.append(rec)
            filtered = ranked_records

        return {
            "summary": {
                "total_documents": len(all_records),
                "total_photos": total_photos,
                "total_invoices": total_invoices,
                "total_bytes": total_bytes,
                "total_items_indexed": total_items,
                "total_rag_chunks": len(all_chunks),
                "by_kind": by_kind,
                "by_origin": by_origin,
            },
            "filtered_count": len(filtered),
            "records": filtered,
        }

    def get_history_blob(self, file_hash):
        """Return verified raw binary and unified metadata for an actively referenced historical document or photo."""
        if not isinstance(file_hash, str) or not HEX64.fullmatch(file_hash):
            raise CaseNotFound("Historical document or photo not found.")
        records = self.all_history_records()
        rec = next((r for r in records if r["file_hash"] == file_hash), None)
        if rec is None:
            raise CaseNotFound("Historical document or photo not found.")
        with self.lock, closing(self.connect()) as db:
            blob = db.execute("SELECT size, data FROM blobs WHERE hash = ?", (file_hash,)).fetchone()
        if not blob:
            raise CaseNotFound("Stored file bytes are unavailable.")
        raw = bytes(blob["data"])
        if len(raw) != blob["size"] or hashlib.sha256(raw).hexdigest() != file_hash:
            raise DocumentError("Stored file failed SHA-256 integrity verification.")
        return {**rec, "raw_bytes": raw}
