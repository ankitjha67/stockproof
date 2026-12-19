"""Serve the StockProof prototype on this device with `python -m stockproof`."""

import argparse
import base64
import binascii
import json
import os
import re
import sqlite3
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import parse_qs, quote, urlsplit

from .documents import DocumentError, MAX_FILE_BYTES, check_upload, detect_document_kind, parse_document
from .gstr2b import validate_gstr2b_upload
from .llm_assistant import INDIAN_LANGUAGES, answer_merchant_chat, assist_sku_suggestion
from .llm_vision import extract_scan_with_llm, llm_status, load_local_dotenv, probe_all_providers, PROVIDERS
from .rag import answer_history_rag, build_rag_chunks, build_rag_citations, retrieve_rag
from .reconcile import reconcile
from .redact import REDACTION_CATEGORIES, inspect_redaction
from .store import CaseNotFound, Vault, format_stock_schedule_csv


ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
FIXTURES = ROOT / "fixtures"
MAX_FILES = 50
MAX_REQUEST = 115 * 1024 * 1024
MAX_TOTAL = 80 * 1024 * 1024
MAX_VERIFY = 4 * 1024 * 1024
WORKERS = BoundedSemaphore(2)
# Demo orchestrator state: presenter pushes commands, all app clients poll
_demo_state = {"view": None, "lang": None, "action": None, "seq": 0}
CASE_PATH = re.compile(r"/api/cases/([0-9a-f]{32})(?:/(versions)/([1-9]\d{0,2})|/(shares|consents)(?:/([0-9a-f]{32}))?|/(diff|bundle))?")
SHARE_API_PATH = re.compile(r"/api/shares/([0-9a-f]{32})(?:/(comments|bundle|files)(?:/([0-9a-f]{64}))?)?")
SHARE_PAGE_PATH = re.compile(r"/share/([0-9a-f]{32})")
VERIFY_SEAL_PATH = re.compile(r"/verify/([0-9a-fA-F]{1,128})")
SHOP_PATH = re.compile(r"/api/shops/([0-9a-f]{32})(?:/(documents|aliases|position|cover-check|claim-inputs)(?:/([0-9a-f]{32}))?)?")
SCAN_PATH = re.compile(r"/api/scans/([0-9a-f]{32})")
TRASH_PATH = re.compile(r"/api/trash/([0-9a-f]{32})(?:/(restore))?")
HISTORY_BLOB_PATH = re.compile(r"/api/history/blob/([0-9a-f]{64})")
HISTORY_ITEM_PATH = re.compile(r"/api/history/item/([0-9a-f]{64})")
WEB_FILES = {"/": ("index.html", "text/html"), "/styles.css": ("styles.css", "text/css"),
             "/i18n.js": ("i18n.js", "text/javascript"),
             "/app.js": ("app.js", "text/javascript"), "/packet.js": ("packet.js", "text/javascript"),
             "/dashboard.js": ("dashboard.js", "text/javascript"), "/surveyor.js": ("surveyor.js", "text/javascript")}
MEDIA_TYPES = {".csv": "text/csv", ".txt": "text/plain", ".pdf": "application/pdf",
               ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
SAMPLES = {"opening-count.csv": ("opening", "text/csv"), "supplier-invoice.pdf": ("invoice", "application/pdf"),
           "sales-register.csv": ("sale", "text/csv"), "supplier-return.png": ("return", "image/png")}
LEDGER_DIR = FIXTURES / "ledger"
LEDGER_WEEKS = [
    {"label": "Opening count", "files": [("opening-count.csv", "opening", "2026-11-01")]},
    {"label": "Week 1 (3-7 Nov)", "files": [("invoice-week1.csv", "invoice", "2026-11-05"), ("sales-week1.csv", "sale", "2026-11-07")]},
    {"label": "Week 2 (10-14 Nov)", "files": [("invoice-week2.csv", "invoice", "2026-11-12"), ("sales-week2.csv", "sale", "2026-11-14")]},
    {"label": "Week 3 (17-22 Nov)", "files": [("invoice-week3.csv", "invoice", "2026-11-19"), ("sales-week3.csv", "sale", "2026-11-22")]},
]


def parse_request(payload):
    if not isinstance(payload, dict):
        raise DocumentError("Send a reconciliation request object.")
    files = payload.get("files")
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise DocumentError(f"Add between 1 and {MAX_FILES} documents.")
    if not isinstance(payload.get("coverage_attested"), bool):
        raise DocumentError("Specify whether the movement records cover the selected dates.")
    if not all(isinstance(payload.get(key), str) and len(payload[key]) <= 16 for key in ("start", "end")):
        raise DocumentError("Select the start and cutoff dates.")
    overrides = payload.get("overrides", {})
    if not isinstance(overrides, dict) or len(overrides) > 250:
        raise DocumentError("Send up to 250 manual matches per report.")
    salvage = payload.get("salvage", {})
    if salvage is None:
        salvage = {}
    if not isinstance(salvage, dict) or len(salvage) > 200:
        raise DocumentError("Send up to 200 salvage splits per report.")
    uploads = []
    total = 0
    for file in files:
        if not isinstance(file, dict) or not isinstance(file.get("content"), str):
            raise DocumentError("Invalid file data.")
        encoded = file["content"]
        if len(encoded) > (MAX_FILE_BYTES * 4 // 3) + 4:
            raise DocumentError("Each document must be no larger than 6 MB.")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise DocumentError("Could not decode a document. Select it again.") from exc
        name, kind = file.get("name"), file.get("kind")
        check_upload(name, kind, raw)
        uploads.append((name, kind, raw))
        total += len(raw)
        if total > MAX_TOTAL:
            raise DocumentError("Use at most 80 MB of documents in one report.")
    gstr2b = None
    if payload.get("gstr2b") is not None:
        g = payload["gstr2b"]
        if not isinstance(g, dict) or not isinstance(g.get("content"), str):
            raise DocumentError("Invalid GSTR-2B file data.")
        g_encoded = g["content"]
        if len(g_encoded) > (MAX_FILE_BYTES * 4 // 3) + 4:
            raise DocumentError("GSTR-2B file must be no larger than 6 MB.")
        try:
            g_raw = base64.b64decode(g_encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise DocumentError("Could not decode the GSTR-2B file. Select it again.") from exc
        validate_gstr2b_upload(g.get("name"), g_raw)
        total += len(g_raw)
        if total > MAX_TOTAL:
            raise DocumentError("Use at most 80 MB of documents in one report.")
        gstr2b = (g["name"], g_raw)
    return uploads, {"catalog": payload.get("catalog"), "start": payload["start"], "end": payload["end"],
                     "coverage_attested": payload["coverage_attested"], "overrides": overrides, "salvage": salvage,
                     "gstr2b": gstr2b}


def run_reconcile(uploads, args):
    return reconcile(uploads, args["catalog"], args["start"], args["end"], args["coverage_attested"],
                     args["overrides"], args.get("salvage"), args.get("gstr2b"))


def decode_request(payload):
    return run_reconcile(*parse_request(payload))


class StockProofServer(ThreadingHTTPServer):
    vault = None
    daemon_threads = True
    max_connections = 64

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._connections = BoundedSemaphore(self.max_connections)

    def process_request(self, request, client_address):
        """Refuse connections beyond a fixed cap so slow clients cannot exhaust threads."""
        if not self._connections.acquire(blocking=False):
            try:
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._connections.release()


def content_disposition(name):
    """Build an attachment header safe for latin-1 transport with an RFC 5987 UTF-8 name."""
    base = Path(str(name)).name or "download"
    ascii_name = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\;' else "_" for ch in base) or "download"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(base, safe='')}"


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def _cors_demo(self):
        origin = self.headers.get("Origin", "")
        if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        path, _ = self.parsed_path()
        if path in ("/api/demo-command", "/api/demo-state"):
            self.send_response(204)
            self._cors_demo()
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_response(405)
            self.end_headers()

    def respond(self, status, value, media_type="application/json", extra_headers=None):
        if not isinstance(value, bytes):
            value = json.dumps(value, ensure_ascii=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", media_type + ("; charset=utf-8" if media_type.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(value)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob:; frame-ancestors 'self' http://localhost:* http://127.0.0.1:*; object-src 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        for header, header_val in (extra_headers or {}).items():
            self.send_header(header, header_val)
        self.end_headers()
        try:
            self.wfile.write(value)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            return

    def parsed_path(self):
        split = urlsplit(self.path)
        return split.path, parse_qs(split.query, keep_blank_values=False)

    def do_GET(self):
        path, query = self.parsed_path()
        if path in WEB_FILES:
            filename, media_type = WEB_FILES[path]
            self.respond(200, (WEB / filename).read_bytes(), media_type)
        elif path == "/api/demo":
            self.respond(200, {"start": "2026-11-01", "end": "2026-11-16",
                               "catalog": (FIXTURES / "catalog.csv").read_text(encoding="utf-8"),
                               "files": [{"name": name, "kind": kind, "url": f"/samples/{name}"}
                                         for name, (kind, _) in SAMPLES.items()]})
        elif path.startswith("/samples/"):
            filename = path[9:]
            if filename in SAMPLES:
                self.respond(200, (FIXTURES / filename).read_bytes(), SAMPLES[filename][1])
                return
            if filename.startswith("ledger/"):
                ledger_file = LEDGER_DIR / filename[7:]
                if ledger_file.exists() and ledger_file.resolve().parent == LEDGER_DIR.resolve():
                    self.respond(200, ledger_file.read_bytes(), "text/csv")
                    return
            self.respond(404, {"error": "Sample not found."})
        elif SHARE_PAGE_PATH.fullmatch(path):
            self.respond(200, (WEB / "surveyor.html").read_bytes(), "text/html")
        elif match := VERIFY_SEAL_PATH.fullmatch(path):
            self.guarded(lambda: self.vault().lookup_seal(match.group(1)))
        elif path == "/api/audit":
            self.guarded(lambda: self.vault().get_audit_trail(query))
        elif path == "/api/trash":
            self.guarded(lambda: {"items": self.vault().list_soft_deleted()})
        elif path == "/api/vault/health":
            self.guarded(lambda: self.vault().integrity_check())
        elif path == "/api/privacy/overview":
            self.guarded(lambda: {**self.vault().privacy_overview(), "llm": llm_status()})
        elif path == "/api/demo-state":
            origin = self.headers.get("Origin", "")
            cors = {}
            if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
                cors["Access-Control-Allow-Origin"] = origin
            self.respond(200, _demo_state, extra_headers=cors)
        elif path == "/api/languages":
            self.guarded(lambda: {"languages": list(INDIAN_LANGUAGES), "default": "en-IN"})
        elif path == "/api/llm/status":
            self.guarded(llm_status)
        elif path == "/api/llm/provider-order":
            self.guarded(lambda: {"priority": (os.environ.get("STOCKPROOF_LLM_PRIORITY") or "").strip(), "providers": [{"id": p["id"], "name": p["name"]} for p in PROVIDERS]})
        elif path == "/api/scans":
            self.guarded(lambda: {"scans": self.vault().list_scan_extractions(), "llm": llm_status()})
        elif match := SCAN_PATH.fullmatch(path):
            self.guarded(lambda: self.read_scan_detail(match.group(1)))
        elif path == "/api/history":
            self.guarded(lambda: self.read_history(query))
        elif match := HISTORY_BLOB_PATH.fullmatch(path):
            self.stream_history_blob(match.group(1), query)
        elif match := HISTORY_ITEM_PATH.fullmatch(path):
            self.guarded(lambda: self.read_history_item(match.group(1)))
        elif path == "/api/vault/backup":
            self.download_vault_backup()
        elif path == "/api/broker/summary":
            self.guarded(lambda: self.vault().broker_summary(), heavy=True)
        elif path == "/api/cases" or CASE_PATH.fullmatch(path):
            case_match = CASE_PATH.fullmatch(path)
            if case_match and case_match.group(6) == "bundle":
                self.download_case_bundle(case_match.group(1), query)
            else:
                self.guarded(lambda: self.read_cases(path, query))
        elif match := SHARE_API_PATH.fullmatch(path):
            token, action, file_hash = match.groups()
            if action == "files" and file_hash:
                self.download_share_file(token, file_hash)
            elif action == "bundle" and file_hash is None:
                self.download_share_bundle(token)
            elif action is None:
                self.guarded(lambda: self.vault().open_share(token))
            else:
                self.respond(404, {"error": "Page not found."})
        elif path == "/api/shops" or SHOP_PATH.fullmatch(path):
            shop_match = SHOP_PATH.fullmatch(path)
            heavy = bool(shop_match and shop_match.group(2) in {"position", "cover-check", "claim-inputs"})
            self.guarded(lambda: self.read_shops(path, query), heavy=heavy)
        elif path == "/api/ledger-demo":
            self.guarded(self.ledger_demo_data)
        else:
            self.respond(404, {"error": "Page not found."})

    def local(self):
        port = self.server.server_port
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") in allowed_hosts and (self.headers.get("Origin") is None
                or self.headers["Origin"] in {f"http://{host}" for host in allowed_hosts}):
            return True
        try:
            pending = int(self.headers.get("Content-Length", "0"))
            if 0 < pending <= 1_048_576:
                self.rfile.read(pending)
        except (ValueError, OSError):
            pass
        self.respond(403, {"error": "Open StockProof directly from this device."})
        return False

    def vault(self):
        vault = getattr(self.server, "vault", None)
        if vault is None:
            raise DocumentError("Case storage is not enabled on this server.")
        return vault

    def body(self, limit):
        length = int(self.headers.get("Content-Length", "0"))
        if not 1 <= length <= limit or self.headers.get_content_type() != "application/json":
            raise DocumentError("Send JSON within the documented size limit.")
        return json.loads(self.rfile.read(length))

    def guarded(self, action, heavy=False):
        if not self.local():
            return
        if heavy and not WORKERS.acquire(blocking=False):
            self.respond(429, {"error": "StockProof is processing another report. Retry in a moment."})
            return
        try:
            self.respond(200, action())
        except DocumentError as exc:
            self.respond(400, {"error": str(exc)})
        except CaseNotFound as exc:
            self.respond(404, {"error": str(exc)})
        except sqlite3.Error:
            self.respond(503, {"error": "The case vault is unavailable. Retry, and keep your original documents."})
        except (ValueError, UnicodeError, TimeoutError, RecursionError, TypeError, KeyError, AttributeError):
            self.respond(400, {"error": "The request could not be read. Check your inputs and retry."})
        finally:
            if heavy:
                WORKERS.release()

    def read_cases(self, path, query=None):
        vault = self.vault()
        if path == "/api/cases":
            return {"cases": vault.list()}
        case_id, ver_tag, number, share_tag, share_token, extra_tag = CASE_PATH.fullmatch(path).groups()
        if ver_tag == "versions" and number:
            return vault.version(case_id, int(number))
        if share_tag == "shares" and share_token is None:
            return {"shares": vault.list_shares(case_id)}
        if share_tag == "consents" and share_token is None:
            return {"consents": vault.list_consents(case_id)}
        if extra_tag == "diff":
            q = query or {}
            try:
                from_v = int((q.get("from") or [""])[0])
                to_v = int((q.get("to") or [""])[0])
            except ValueError as exc:
                raise DocumentError("Provide integer 'from' and 'to' version numbers.") from exc
            return vault.diff_versions(case_id, from_v, to_v)
        if share_tag is not None or extra_tag is not None:
            raise CaseNotFound("Page not found.")
        latest, blobs, history, audit = vault.open(case_id)
        files = [{"name": file["name"], "kind": file["kind"], "content": base64.b64encode(blobs[file["hash"]]).decode()}
                 for file in latest["seal"]["inputs"]["files"]]
        gstr2b_in = latest["seal"]["inputs"].get("gstr2b")
        gstr2b_out = (
            {"name": gstr2b_in["name"], "content": base64.b64encode(blobs[gstr2b_in["hash"]]).decode()}
            if isinstance(gstr2b_in, dict) and gstr2b_in.get("hash") in blobs else None
        )
        return {"latest": latest, "files": files, "gstr2b": gstr2b_out, "history": history, "audit": audit,
                "shares": vault.list_shares(case_id), "consents": vault.list_consents(case_id),
                "comments": vault.list_case_comments(case_id)}

    def download_vault_backup(self):
        if not self.local():
            return
        try:
            name, data, digest_hex = self.vault().backup_bytes()
            self.respond(
                200, data, "application/octet-stream",
                {"Content-Disposition": content_disposition(name), "X-StockProof-SHA256": digest_hex},
            )
        except DocumentError as exc:
            self.respond(400, {"error": str(exc)})
        except sqlite3.Error:
            self.respond(503, {"error": "The case vault is unavailable. Retry, and keep your original documents."})

    def download_case_bundle(self, case_id, query):
        if not self.local():
            return
        try:
            ver_param = (query.get("version") or [None])[0]
            version = int(ver_param) if ver_param is not None else None
            name, data = self.vault().export_case_bundle(case_id, version)
            self.respond(200, data, "application/zip", {"Content-Disposition": content_disposition(name)})
        except (DocumentError, ValueError) as exc:
            self.respond(400, {"error": str(exc)})
        except CaseNotFound as exc:
            self.respond(404, {"error": str(exc)})
        except sqlite3.Error:
            self.respond(503, {"error": "The case vault is unavailable. Retry, and keep your original documents."})

    def download_share_bundle(self, token):
        if not self.local():
            return
        try:
            name, data = self.vault().export_share_bundle(token)
            self.respond(200, data, "application/zip", {"Content-Disposition": content_disposition(name)})
        except DocumentError as exc:
            self.respond(400, {"error": str(exc)})
        except CaseNotFound as exc:
            self.respond(404, {"error": str(exc)})
        except sqlite3.Error:
            self.respond(503, {"error": "The case vault is unavailable. Retry, and keep your original documents."})

    def create_case_share(self, case_id):
        vault = self.vault()
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict):
            raise DocumentError("Send a surveyor share request object.")
        return vault.create_share(
            case_id,
            version=payload.get("version"),
            expires_hours=payload.get("expires_hours", 72),
            label=payload.get("label"),
            consent_confirmed=payload.get("consent_confirmed", False),
            redact_pii_flag=bool(payload.get("redact_pii", False)),
        )

    def record_case_consent(self, case_id):
        vault = self.vault()
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict):
            raise DocumentError("Send a consent request object.")
        return vault.record_consent(case_id, "case", payload.get("purpose", ""))

    def add_share_comment(self, token):
        vault = self.vault()
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict):
            raise DocumentError("Send a surveyor review comment object.")
        return vault.add_review_comment(
            token,
            payload.get("row_id", ""),
            payload.get("decision", ""),
            payload.get("reviewer", ""),
            payload.get("comment", ""),
        )

    def download_share_file(self, token, file_hash):
        if not self.local():
            return
        try:
            name, data = self.vault().get_share_blob(token, file_hash)
            safe_name = Path(name).name
            media = MEDIA_TYPES.get(Path(safe_name).suffix.lower(), "application/octet-stream")
            self.respond(200, data, media, {"Content-Disposition": content_disposition(safe_name)})
        except DocumentError as exc:
            self.respond(400, {"error": str(exc)})
        except CaseNotFound as exc:
            self.respond(404, {"error": str(exc)})
        except sqlite3.Error:
            self.respond(503, {"error": "The case vault is unavailable. Retry, and keep your original documents."})

    def save_case(self):
        vault = self.vault()
        payload = self.body(MAX_REQUEST)
        uploads, args = parse_request(payload)
        case_id = payload.get("case_id")
        if case_id is not None and not isinstance(case_id, str):
            raise DocumentError("Use a saved case ID or leave it out to start a new case.")
        export, created = vault.save(payload.get("title"), uploads, args, run_reconcile(uploads, args), case_id)
        return {"saved": export, "created": created}

    def read_shops(self, path, query):
        vault = self.vault()
        if path == "/api/shops":
            return {"shops": vault.list_shops()}
        match = SHOP_PATH.fullmatch(path)
        shop_id, action, sub_id = match.groups()
        if sub_id is not None:
            raise CaseNotFound("Page not found.")
        as_of = (query.get("as_of") or [None])[0] or self.headers.get("X-As-Of") or None
        start = (query.get("start") or [None])[0] or self.headers.get("X-Start") or None
        if action == "position":
            return vault.shop_position(shop_id, as_of, start)
        if action == "cover-check":
            return vault.cover_check(shop_id, as_of)
        if action == "claim-inputs":
            data = vault.shop_claim_inputs(shop_id, as_of, start)
            return {
                "shop_id": data["shop_id"], "name": data["name"], "catalog": data["catalog"],
                "start": data["start"], "end": data["end"],
                "files": [{"name": name, "kind": kind, "content": base64.b64encode(raw).decode()}
                          for name, kind, raw in data["files"]],
            }
        if action == "documents":
            return {"entries": vault.list_ledger_entries(shop_id)}
        if action == "aliases":
            return {"aliases": vault.list_shop_aliases(shop_id)}
        return vault.get_shop(shop_id)

    def ledger_demo_data(self):
        catalog = (LEDGER_DIR / "catalog.csv").read_text(encoding="utf-8")
        weeks = []
        for week in LEDGER_WEEKS:
            files = []
            for name, kind, doc_date in week["files"]:
                path = LEDGER_DIR / name
                if path.exists():
                    files.append({"name": name, "kind": kind, "date": doc_date, "url": f"/samples/ledger/{name}"})
            weeks.append({"label": week["label"], "files": files})
        return {"catalog": catalog, "weeks": weeks, "sum_insured": 250000, "policy_number": "PIB-2026-VGS-001",
                "as_of": "2026-11-22"}

    def create_shop(self):
        vault = self.vault()
        payload = self.body(MAX_REQUEST)
        if not isinstance(payload, dict):
            raise DocumentError("Send a shop creation request.")
        name = payload.get("name", "")
        catalog = payload.get("catalog", "")
        return vault.create_shop(name, catalog, payload.get("sum_insured"), payload.get("policy_number"))

    def add_shop_document(self, shop_id):
        vault = self.vault()
        payload = self.body(MAX_REQUEST)
        if not isinstance(payload, dict):
            raise DocumentError("Send a document addition request.")
        encoded = payload.get("content", "")
        if not isinstance(encoded, str) or len(encoded) > (MAX_FILE_BYTES * 4 // 3) + 4:
            raise DocumentError("Each document must be no larger than 6 MB.")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise DocumentError("Could not decode a document. Select it again.") from exc
        name = payload.get("name", "")
        kind = payload.get("kind", "")
        doc_date = payload.get("date", "")
        check_upload(name, kind, raw)
        return vault.add_document(shop_id, name, kind, raw, doc_date)

    def add_shop_alias_handler(self, shop_id):
        vault = self.vault()
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict):
            raise DocumentError("Send a shop alias request.")
        return vault.add_shop_alias(
            shop_id,
            payload.get("alias", ""),
            payload.get("sku", ""),
            payload.get("note", ""),
        )

    def update_shop_handler(self, shop_id):
        vault = self.vault()
        payload = self.body(MAX_REQUEST)
        if not isinstance(payload, dict):
            raise DocumentError("Send a shop update request.")
        return vault.update_shop(
            shop_id,
            payload.get("sum_insured"),
            payload.get("policy_number"),
            payload.get("catalog"),
            update_sum_insured="sum_insured" in payload,
            update_policy_number="policy_number" in payload,
            update_catalog="catalog" in payload,
        )

    def detect_kind_route(self):
        """Read the body once, then hold a worker slot only when OCR is requested."""
        if not self.local():
            return
        try:
            self._cached_body = self.body(MAX_REQUEST)
        except DocumentError as exc:
            self.respond(400, {"error": str(exc)})
            return
        except (ValueError, UnicodeError, TimeoutError, RecursionError):
            self.respond(400, {"error": "The request could not be read. Check your inputs and retry."})
            return
        heavy = isinstance(self._cached_body, dict) and self._cached_body.get("allow_ocr") is True
        self.guarded(self.detect_kind_handler, heavy=heavy)

    def detect_kind_handler(self):
        payload = self._cached_body if getattr(self, "_cached_body", None) is not None else self.body(MAX_REQUEST)
        if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
            raise DocumentError("Send a file name and base64 content to detect document type.")
        encoded = payload["content"]
        if len(encoded) > (MAX_FILE_BYTES * 4 // 3) + 4:
            raise DocumentError("Each document must be no larger than 6 MB.")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise DocumentError("Could not decode a document. Select it again.") from exc
        allow_ocr = payload.get("allow_ocr") is True
        return detect_document_kind(payload.get("name", ""), raw, allow_ocr=allow_ocr)

    def _decode_bundle_payload(self):
        payload = self.body(MAX_REQUEST)
        if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
            raise DocumentError("Send base64 ZIP bundle content to verify.")
        encoded = payload["content"]
        if len(encoded) > (MAX_TOTAL * 4 // 3) + 4:
            raise DocumentError("Evidence bundles are limited to 80 MB.")
        try:
            return base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise DocumentError("Could not decode the evidence bundle. Select it again.") from exc

    def verify_bundle_handler(self):
        return self.vault().verify_bundle(self._decode_bundle_payload())

    def import_bundle_handler(self):
        unpacked = self.vault().unpack_bundle(self._decode_bundle_payload())
        return {
            "verification": unpacked["verification"],
            "title": unpacked["title"],
            "start": unpacked["start"],
            "end": unpacked["end"],
            "coverage_attested": unpacked["coverage_attested"],
            "catalog": unpacked["catalog"],
            "overrides": unpacked["overrides"],
            "salvage": unpacked["salvage"],
            "gstr2b": (
                {"name": unpacked["gstr2b"][0], "content": base64.b64encode(unpacked["gstr2b"][1]).decode()}
                if unpacked.get("gstr2b") else None
            ),
            "files": [{"name": name, "kind": kind, "content": base64.b64encode(raw).decode()}
                      for name, kind, raw in unpacked["files"]],
            "surveyor_comments": unpacked["surveyor_comments"],
        }

    def ingest_scan_handler(self):
        vault = self.vault()
        payload = self.body(MAX_REQUEST)
        if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
            raise DocumentError("Send a file name and base64 content to extract and store a scan.")
        encoded = payload["content"]
        if len(encoded) > (MAX_FILE_BYTES * 4 // 3) + 4:
            raise DocumentError("Each scanned file must be no larger than 6 MB.")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise DocumentError("Could not decode the scanned file. Capture it again.") from exc
        name = payload.get("name") or "scan.jpg"
        detected = detect_document_kind(name, raw, allow_ocr=True)
        kind_hint = payload.get("kind")
        kind = kind_hint if kind_hint in {"opening", "invoice", "sale", "return"} else (detected.get("kind") or "invoice")
        check_upload(name, kind, raw)

        # Stage 1: Deterministic local two-pass RapidOCR + e-invoice QR + Indian GST parser
        local_doc = None
        local_error = None
        try:
            local_doc = parse_document(name, kind, raw)
        except DocumentError as exc:
            local_error = str(exc)

        ocr_lines = []
        local_items = []
        if local_doc is not None:
            for row in local_doc.rows:
                ocr_lines.append(row.source.text)
                local_items.append({
                    "item": row.item,
                    "sku": row.sku,
                    "hsn": "",
                    "quantity": row.quantity,
                    "unit": row.unit,
                    "units_per_pack": row.factor,
                    "unit_cost": row.unit_cost,
                    "line_total": None,
                    "source_excerpt": row.source.text,
                    "confidence": row.source.confidence,
                    "ocr_corroborated": True,
                })
            for _, issue_line in local_doc.issues:
                if issue_line and issue_line.text:
                    ocr_lines.append(issue_line.text)
        ocr_text = "\n".join(ocr_lines)

        local_extracted = {
            "document_kind": kind,
            "document_id": local_doc.reference if local_doc else "",
            "document_date": detected.get("document_date") or (
                local_doc.rows[0].day.isoformat() if local_doc and local_doc.rows else None
            ),
            "issuer": local_doc.issuer if local_doc else "",
            "issuer_gstin": (local_doc.einvoice or {}).get("seller_gstin", "") if local_doc else "",
            "buyer_name": "",
            "buyer_gstin": "",
            "invoice_total": (local_doc.einvoice or {}).get("total_value") if local_doc else None,
            "taxable_value": None,
            "tax_amount": None,
            "payment_terms": "",
            "notes": local_error or "",
            "einvoice": local_doc.einvoice if local_doc else None,
            "items": local_items,
        }

        # Stage 2: Multi-tier Vision + Text LLM cascade (primary Vision -> secondary Vision -> Text+OCR -> Local OCR)
        provider = "local_ocr_only"
        model = "RapidOCR-two-pass + ZBar-QR"
        extracted = local_extracted
        llm_error = None
        llm_fallback_used = False
        failed_providers = []
        fallback_chain = [{
            "tier": "local_ocr",
            "provider": "local",
            "model": "RapidOCR-two-pass + ZBar-QR",
            "mode": "local_ocr",
            "ok": local_doc is not None and len(local_items) > 0,
            "items": len(local_items),
            "error": local_error,
        }]
        llm_consent = vault.is_cloud_llm_allowed()
        consent_blocked = not llm_consent["allowed"]
        if payload.get("allow_llm", True) is not False and not consent_blocked:
            try:
                llm_res = extract_scan_with_llm(name, raw, ocr_text=ocr_text)
                if llm_res is not None:
                    fallback_chain.extend(llm_res.get("fallback_chain") or [])
                    llm_fallback_used = bool(llm_res.get("fallback_used"))
                    failed_providers = list(llm_res.get("failed_providers") or [])
                    if llm_res.get("extracted"):
                        provider = llm_res["provider"]
                        model = llm_res["model"]
                        merged = dict(llm_res["extracted"])
                        merged["einvoice"] = local_extracted.get("einvoice")
                        if not merged.get("items") and local_items:
                            merged["items"] = local_items
                        if not merged.get("document_id") and local_extracted["document_id"]:
                            merged["document_id"] = local_extracted["document_id"]
                        if not merged.get("document_date") and local_extracted["document_date"]:
                            merged["document_date"] = local_extracted["document_date"]
                        if not merged.get("issuer") and local_extracted["issuer"]:
                            merged["issuer"] = local_extracted["issuer"]
                        extracted = merged
                        kind = extracted.get("document_kind") or kind
                    else:
                        llm_fallback_used = True
                        failed_providers = list(dict.fromkeys(
                            c["provider"] for c in (llm_res.get("fallback_chain") or []) if not c.get("ok") and c.get("provider")
                        ))
                        llm_error = llm_res.get("error")
            except Exception as exc:
                llm_fallback_used = True
                llm_error = str(exc)[:200]

        extracted["fallback_chain"] = fallback_chain
        saved = vault.save_scan_extraction(name, raw, kind, provider, model, extracted, ocr_text=ocr_text)
        return {
            "scan": saved,
            "detected": detected,
            "llm": llm_status(),
            "llm_error": llm_error,
            "llm_consent_blocked": consent_blocked,
            "fallback_used": llm_fallback_used,
            "failed_providers": failed_providers,
            "fallback_chain": fallback_chain,
            "local_rows": len(local_items),
        }

    def probe_llm_handler(self):
        payload = self.body(MAX_VERIFY) if int(self.headers.get("Content-Length", "0") or "0") > 0 else {}
        if not isinstance(payload, dict):
            raise DocumentError("Send a JSON object for LLM probe.")
        provider = payload.get("provider")
        if provider is not None and not isinstance(provider, str):
            raise DocumentError("Provider filter must be a string.")
        return probe_all_providers(provider_filter=provider)

    def read_scan_detail(self, scan_id):
        rec = dict(self.vault().get_scan_extraction(scan_id))
        raw = rec.pop("raw_bytes", b"")
        rec["content"] = base64.b64encode(raw).decode("ascii") if raw else ""
        return {"scan": rec}

    def read_history(self, query=None):
        q = query or {}
        search_q = str((q.get("q") or [""])[0])[:300]
        kind = str((q.get("kind") or [""])[0])[:32]
        origin = str((q.get("origin") or [""])[0])[:32]
        photos_only = str((q.get("photos_only") or [""])[0]).lower() in {"1", "true", "yes"}
        return self.vault().document_history(query=search_q, kind=kind, photos_only=photos_only, origin=origin)

    def read_history_item(self, file_hash):
        rec = dict(self.vault().get_history_blob(file_hash))
        raw = rec.pop("raw_bytes", b"")
        rec["content"] = base64.b64encode(raw).decode("ascii") if raw else ""
        return {"item": rec}

    def stream_history_blob(self, file_hash, query=None):
        if not self.local():
            return
        try:
            rec = self.vault().get_history_blob(file_hash)
            raw = rec["raw_bytes"]
            mtype = rec["media_type"]
            as_download = str(((query or {}).get("download") or [""])[0]).lower() in {"1", "true", "yes"}
            disp = content_disposition(rec["file_name"]) if as_download else f"inline; filename=\"{Path(rec['file_name']).name}\""
            self.respond(
                200,
                raw,
                mtype,
                {"Content-Disposition": disp, "X-StockProof-SHA256": file_hash},
            )
        except CaseNotFound as exc:
            self.respond(404, {"error": str(exc)})
        except DocumentError as exc:
            self.respond(400, {"error": str(exc)})
        except sqlite3.Error:
            self.respond(503, {"error": "The case vault is unavailable. Retry, and keep your original documents."})

    def redact_preview_handler(self):
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
            raise DocumentError("Provide plain text up to 20,000 characters to test PII redaction.")
        sample = payload["text"]
        if len(sample) > 20_000:
            raise DocumentError("Redaction preview text must be 20,000 characters or fewer.")
        report = inspect_redaction(sample)
        return {**report, "categories": list(REDACTION_CATEGORIES)}

    def set_llm_consent_handler(self):
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict) or not isinstance(payload.get("grant"), bool):
            raise DocumentError("Send {\"grant\": true} or {\"grant\": false} to update external LLM consent.")
        return self.vault().set_workspace_llm_consent(payload["grant"])

    def withdraw_any_consent_handler(self):
        payload = self.body(MAX_VERIFY)
        if (not isinstance(payload, dict)
                or not isinstance(payload.get("subject_id"), str)
                or not isinstance(payload.get("consent_id"), str)):
            raise DocumentError("Provide subject_id and consent_id to withdraw consent.")
        return self.vault().withdraw_consent(payload["subject_id"], payload["consent_id"])

    def erase_all_privacy_handler(self):
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict):
            raise DocumentError("Send a JSON confirmation request.")
        return self.vault().erase_all_local_data(
            payload.get("confirm", ""), double_confirm=bool(payload.get("double_confirm", False)))

    def _build_assistant_snapshot(self, client_report=None, active_title="", extra=None):
        snapshot = {"active_case_title": str(active_title or "")[:120]}
        if isinstance(client_report, dict):
            compact_stock = []
            for row in (client_report.get("stock") or [])[:50]:
                if not isinstance(row, dict):
                    continue
                compact_stock.append({
                    "sku": row.get("sku"),
                    "name": row.get("name"),
                    "base_unit": row.get("base_unit"),
                    "opening": row.get("opening"),
                    "purchases": row.get("purchases"),
                    "sales": row.get("sales"),
                    "returns": row.get("returns"),
                    "net": row.get("net"),
                    "balance": row.get("balance"),
                    "salvage": row.get("salvage"),
                })
            compact_review = [
                {
                    "item": r.get("item") or r.get("sku") or "",
                    "reason": r.get("reason") or "",
                    "resolution": r.get("resolution") or "",
                    "file": (r.get("source") or {}).get("file") or "",
                }
                for r in (client_report.get("review") or [])[:25]
                if isinstance(r, dict)
            ]
            snapshot["report"] = {
                "status": client_report.get("status"),
                "start": client_report.get("start"),
                "end": client_report.get("end"),
                "coverage_attested": client_report.get("coverage_attested"),
                "counted_rows": client_report.get("counted_rows"),
                "stock": compact_stock,
                "review": compact_review,
                "excluded_count": len(client_report.get("excluded") or []),
                "checklist": (client_report.get("checklist") or [])[:12],
                "gstr2b": (
                    {
                        "file": client_report["gstr2b"].get("file"),
                        "matched_count": client_report["gstr2b"].get("matched_count"),
                        "missing_from_uploads_count": client_report["gstr2b"].get("missing_from_uploads_count"),
                        "missing_from_gstr2b_count": client_report["gstr2b"].get("missing_from_gstr2b_count"),
                        "missing_from_uploads": (client_report["gstr2b"].get("missing_from_uploads") or [])[:10],
                    }
                    if isinstance(client_report.get("gstr2b"), dict)
                    else None
                ),
            }
        vault = getattr(self.server, "vault", None)
        if vault is not None:
            snapshot["cases"] = [
                {
                    "id": c["id"][:12],
                    "title": c["title"],
                    "status": c["status"],
                    "versions": c["versions"],
                    "start": c["start"],
                    "end": c["end"],
                }
                for c in vault.list()[:20]
            ]
            snapshot["scans"] = [
                {
                    "file_name": s["file_name"],
                    "document_kind": s["document_kind"],
                    "document_id": s["document_id"],
                    "document_date": s["document_date"],
                    "issuer": s["issuer"],
                    "invoice_total": s["invoice_total"],
                    "item_count": s["item_count"],
                    "provider": s["provider"],
                }
                for s in vault.list_scan_extractions(limit=20)
            ]
            snapshot["broker"] = vault.broker_summary()
            priv = vault.privacy_overview()
            snapshot["privacy_counts"] = priv["counts"]
        if isinstance(extra, dict):
            snapshot["focus_context"] = extra
        return snapshot

    def llm_chat_handler(self):
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict):
            raise DocumentError("Send a JSON chat request.")
        vault = getattr(self.server, "vault", None)
        consent_ok = vault.is_cloud_llm_allowed()["allowed"] if vault is not None else True
        allow_llm = (payload.get("allow_llm", True) is not False) and consent_ok
        snapshot = self._build_assistant_snapshot(
            client_report=payload.get("report"),
            active_title=payload.get("active_case_title", ""),
            extra=payload.get("extra"),
        )
        rag_citations = []
        question_str = str(payload.get("question") or "")
        if vault is not None and question_str.strip():
            hist_records = vault.all_history_records()
            if hist_records:
                chunks = build_rag_chunks(hist_records)
                hits = retrieve_rag(question_str, chunks, top_k=6)
                by_hash = {r["file_hash"]: r for r in hist_records}
                rag_citations = build_rag_citations(hits, by_hash)[:4]
                if rag_citations:
                    snapshot["rag_citations"] = [
                        {
                            "file_name": c["file_name"],
                            "is_photo": c["is_photo"],
                            "document_kind": c["document_kind"],
                            "document_id": c["document_id"],
                            "document_date": c["document_date"],
                            "issuer": c["issuer"],
                            "invoice_total": c["invoice_total"],
                            "origins": c["origins"],
                            "snippets": c["snippets"][:2],
                        }
                        for c in rag_citations
                    ]
        res = answer_merchant_chat(
            question_str,
            snapshot,
            lang_code=payload.get("language", "en-IN"),
            history=payload.get("history"),
            allow_llm=allow_llm,
        )
        res["citations"] = rag_citations
        res["llm_consent_blocked"] = not consent_ok
        return res

    def rag_query_handler(self):
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict):
            raise DocumentError("Send a JSON RAG query request.")
        vault = self.vault()
        consent_ok = vault.is_cloud_llm_allowed()["allowed"]
        allow_llm = (payload.get("allow_llm", True) is not False) and consent_ok
        records = vault.all_history_records()
        res = answer_history_rag(
            payload.get("question", ""),
            records,
            lang_code=payload.get("language", "en-IN"),
            kind_filter=str(payload.get("kind") or "")[:32],
            photos_only=bool(payload.get("photos_only", False)),
            top_k=max(1, min(int(payload.get("top_k", 8) or 8), 20)),
            allow_llm=allow_llm,
        )
        res["llm_consent_blocked"] = not consent_ok
        return res

    def llm_assist_handler(self):
        payload = self.body(MAX_VERIFY)
        if not isinstance(payload, dict) or not isinstance(payload.get("mode"), str):
            raise DocumentError("Specify an AI assist mode.")
        mode = payload["mode"].strip()
        lang = payload.get("language", "en-IN")
        vault = getattr(self.server, "vault", None)
        consent_ok = vault.is_cloud_llm_allowed()["allowed"] if vault is not None else True
        allow_llm = (payload.get("allow_llm", True) is not False) and consent_ok

        if mode == "suggest_sku":
            res = assist_sku_suggestion(
                payload.get("review_item"),
                payload.get("catalog_products"),
                lang_code=lang,
                allow_llm=allow_llm,
            )
            res["llm_consent_blocked"] = not consent_ok
            return res

        prompts = {
            "explain_report": "Give a clear, complete summary of the current stock reconciliation report, including every product balance, any held items needing review, and any GSTR-2B or readiness checks.",
            "explain_sku": f"Explain step by step how the stock balance for SKU {str(payload.get('sku') or '')[:48]} was calculated from opening stock, purchases, sales, and supplier returns.",
            "explain_cover": "Explain the shop stock ledger position, documented stock value at invoice cost versus policy sum insured, underinsurance or valuation gaps, and missing weekly records.",
            "summarize_scans": "Summarize all stored camera and document scans in the archive, including suppliers, invoice numbers, dates, item counts, and totals.",
        }
        if mode not in prompts:
            raise DocumentError("Unsupported AI assist mode.")
        snapshot = self._build_assistant_snapshot(
            client_report=payload.get("report"),
            active_title=payload.get("active_case_title", ""),
            extra=payload.get("extra"),
        )
        res = answer_merchant_chat(
            prompts[mode],
            snapshot,
            lang_code=lang,
            allow_llm=allow_llm,
        )
        res["mode"] = mode
        res["llm_consent_blocked"] = not consent_ok
        return res

    def do_POST(self):
        global _demo_state
        path, _ = self.parsed_path()
        if path == "/api/demo-command":
            origin = self.headers.get("Origin", "")
            if not (origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:")):
                self.respond(403, {"error": "Local access only."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0 or length > 8192:
                    self.respond(400, {"error": "Request too large."})
                    return
                raw = self.rfile.read(length)
                body = json.loads(raw)
                DEMO_KEYS = {"view", "lang", "action", "seq"}
                filtered = {k: v for k, v in body.items() if k in DEMO_KEYS and isinstance(v, (str, int, type(None)))}
                _demo_state = {**_demo_state, **filtered, "seq": _demo_state["seq"] + 1}
                origin = self.headers.get("Origin", "")
                cors = {}
                if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
                    cors["Access-Control-Allow-Origin"] = origin
                self.respond(200, _demo_state, extra_headers=cors)
            except Exception as exc:
                self.respond(400, {"error": str(exc)})
            return
        elif path == "/api/reconcile":
            self.guarded(lambda: decode_request(self.body(MAX_REQUEST)), heavy=True)
        elif path == "/api/detect-kind":
            self.detect_kind_route()
        elif path == "/api/scans":
            self.guarded(self.ingest_scan_handler, heavy=True)
        elif path == "/api/llm/probe":
            self.guarded(self.probe_llm_handler, heavy=True)
        elif path == "/api/llm/chat":
            self.guarded(self.llm_chat_handler, heavy=True)
        elif path == "/api/llm/assist":
            self.guarded(self.llm_assist_handler, heavy=True)
        elif path == "/api/llm/provider-order":
            if not self.local():
                return
            payload = self.body(4096)
            if isinstance(payload, dict) and isinstance(payload.get("priority"), str):
                os.environ["STOCKPROOF_LLM_PRIORITY"] = payload["priority"].strip()
                from stockproof.llm_vision import _configured_providers
                refreshed = _configured_providers()
                self.respond(200, {"ok": True, "active_order": [p["id"] for p in refreshed]})
            else:
                self.respond(400, {"error": "Send {priority: 'provider1,provider2,...'}"})
            return
        elif path == "/api/rag/query":
            self.guarded(self.rag_query_handler, heavy=True)
        elif path == "/api/privacy/redact-preview":
            self.guarded(self.redact_preview_handler)
        elif path == "/api/privacy/llm-consent":
            self.guarded(self.set_llm_consent_handler)
        elif path == "/api/privacy/withdraw-consent":
            self.guarded(self.withdraw_any_consent_handler)
        elif path == "/api/privacy/revoke-all-shares":
            self.guarded(lambda: self.vault().revoke_all_shares_and_withdraw())
        elif path == "/api/privacy/purge-scans":
            self.guarded(lambda: self.vault().purge_scan_archive(), heavy=True)
        elif path == "/api/privacy/erase-all":
            self.guarded(self.erase_all_privacy_handler, heavy=True)
        elif match := TRASH_PATH.fullmatch(path):
            trash_id, action = match.groups()
            if action == "restore":
                self.guarded(lambda: self.vault().restore_from_trash(trash_id))
            else:
                self.respond(404, {"error": "Page not found."})
        elif path == "/api/cases":
            self.guarded(self.save_case, heavy=True)
        elif match := CASE_PATH.fullmatch(path):
            case_id, _, _, share_tag, share_token, extra_tag = match.groups()
            if extra_tag is None and share_tag == "shares" and share_token is None:
                self.guarded(lambda: self.create_case_share(case_id))
            elif extra_tag is None and share_tag == "consents" and share_token is None:
                self.guarded(lambda: self.record_case_consent(case_id))
            else:
                self.respond(404, {"error": "Page not found."})
        elif match := SHARE_API_PATH.fullmatch(path):
            token, action, sub = match.groups()
            if action == "comments" and sub is None:
                self.guarded(lambda: self.add_share_comment(token))
            else:
                self.respond(404, {"error": "Page not found."})
        elif path == "/api/verify":
            self.guarded(lambda: self.vault().verify(self.body(MAX_VERIFY)))
        elif path == "/api/verify-bundle":
            self.guarded(self.verify_bundle_handler, heavy=True)
        elif path == "/api/import-bundle":
            self.guarded(self.import_bundle_handler, heavy=True)
        elif path == "/api/shops":
            self.guarded(self.create_shop)
        elif match := SHOP_PATH.fullmatch(path):
            shop_id, action, sub_id = match.groups()
            if action == "documents" and sub_id is None:
                self.guarded(lambda: self.add_shop_document(shop_id), heavy=True)
            elif action == "aliases" and sub_id is None:
                self.guarded(lambda: self.add_shop_alias_handler(shop_id))
            elif action is None and sub_id is None:
                self.guarded(lambda: self.update_shop_handler(shop_id))
            else:
                self.respond(404, {"error": "Page not found."})
        else:
            self.respond(404, {"error": "Page not found."})

    def do_DELETE(self):
        path, _ = self.parsed_path()
        match = CASE_PATH.fullmatch(path)
        if match:
            case_id, ver_tag, _, share_tag, share_token, extra_tag = match.groups()
            if ver_tag is None and share_tag is None and extra_tag is None:
                self.guarded(lambda: self.vault().delete(case_id) or {"deleted": case_id})
                return
            if share_tag == "shares" and share_token is not None:
                self.guarded(lambda: self.vault().revoke_share(case_id, share_token))
                return
            if share_tag == "consents" and share_token is not None:
                self.guarded(lambda: self.vault().withdraw_consent(case_id, share_token))
                return
        shop_match = SHOP_PATH.fullmatch(path)
        if shop_match:
            shop_id, action, sub_id = shop_match.groups()
            if action is None and sub_id is None:
                self.guarded(lambda: self.vault().delete_shop(shop_id) or {"deleted": shop_id})
                return
            if action == "documents" and sub_id is not None:
                self.guarded(lambda: self.vault().delete_ledger_entry(shop_id, sub_id) or {"deleted": sub_id})
                return
            if action == "aliases" and sub_id is not None:
                self.guarded(lambda: self.vault().delete_shop_alias(shop_id, sub_id) or {"deleted": sub_id})
                return
        scan_match = SCAN_PATH.fullmatch(path)
        if scan_match:
            self.guarded(lambda: self.vault().delete_scan_extraction(scan_match.group(1)))
            return
        trash_match = TRASH_PATH.fullmatch(path)
        if trash_match:
            trash_id, action = trash_match.groups()
            if action is None:
                self.guarded(lambda: self.vault().permanent_delete_from_trash(trash_id))
                return
        self.respond(404, {"error": "Page not found."})


def _read_bounded(path, limit, label):
    if not path.is_file():
        raise DocumentError(f"{label} not found: {path.name}")
    size = path.stat().st_size
    if size > limit:
        raise DocumentError(f"{label} exceeds the {limit // (1024 * 1024) or 1} MB size limit.")
    return path.read_bytes()


def _write_atomic(dest, data):
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.partial")
    try:
        partial.write_bytes(data)
        os.replace(partial, dest)
    finally:
        if partial.exists():
            partial.unlink()


def _cli_verify(argv):
    parser = argparse.ArgumentParser(prog="python -m stockproof verify",
                                     description="Verify a sealed StockProof JSON export or .zip evidence bundle against the local vault.")
    parser.add_argument("export_file", type=Path, help="Path to the exported StockProof JSON or .zip bundle file.")
    parser.add_argument("--database", type=Path, default=ROOT.parent / ".runtime" / "stockproof.sqlite3")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    try:
        is_zip = args.export_file.suffix.lower() == ".zip"
        limit = MAX_REQUEST if is_zip else MAX_VERIFY
        raw = _read_bounded(args.export_file, limit, "Evidence bundle" if is_zip else "Evidence file")
        args.database.parent.mkdir(parents=True, exist_ok=True)
        vault = Vault(args.database)
        if is_zip:
            result = vault.verify_bundle(raw)
        else:
            export = json.loads(raw.decode("utf-8"))
            result = vault.verify(export)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError, DocumentError, sqlite3.Error) as exc:
        err = {"error": str(exc)}
        print(json.dumps(err, indent=2) if args.as_json else f"Verification error: {exc}")
        return 1
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Verdict: {result['verdict']}")
        print(f"Case {result['case_id']} / Version {result['version']} / Seal {result['seal']}")
    if result["registered"]:
        return 0
    return 2 if result["intact"] else 1


def _cli_reconcile(argv):
    parser = argparse.ArgumentParser(
        prog="python -m stockproof reconcile",
        description="Run offline StockProof reconciliation from files, optionally sealing into the vault and exporting a ZIP bundle or CSV schedule.",
    )
    parser.add_argument("--catalog", type=Path, required=True, help="Path to the UTF-8 catalog CSV.")
    parser.add_argument("--start", required=True, help="Opening calendar date (YYYY-MM-DD or DD/MM/YYYY).")
    parser.add_argument("--end", required=True, help="Cutoff calendar date (YYYY-MM-DD or DD/MM/YYYY).")
    parser.add_argument("--file", action="append", required=True, dest="files",
                        help="Input file as 'kind:path' (opening|invoice|sale|return) or plain path for auto-detection.")
    parser.add_argument("--overrides", type=Path, default=None,
                        help="Optional JSON file mapping row_id to {sku, note} manual SKU review decisions.")
    parser.add_argument("--gstr2b", type=Path, default=None,
                        help="Optional GSTR-2B purchase register (CSV or XLSX) to cross-check uploaded purchase invoices.")
    parser.add_argument("--attested", action="store_true", help="Attest that inputs cover all stock movement in the period.")
    parser.add_argument("--save-title", default=None, help="Seal and save the reconciled report under this case title.")
    parser.add_argument("--out-bundle", type=Path, default=None,
                        help="Write a verifiable ZIP evidence bundle (requires --save-title).")
    parser.add_argument("--out-csv", type=Path, default=None,
                        help="Write a formula-safe stock schedule CSV to this path.")
    parser.add_argument("--database", type=Path, default=ROOT.parent / ".runtime" / "stockproof.sqlite3")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    try:
        if args.out_bundle and not args.save_title:
            raise DocumentError("--out-bundle requires --save-title so the exported bundle carries a sealed version.")
        if not 1 <= len(args.files) <= MAX_FILES:
            raise DocumentError(f"Provide 1 to {MAX_FILES} source files.")
        overrides = {}
        if args.overrides:
            loaded = json.loads(_read_bounded(args.overrides, MAX_VERIFY, "Overrides file").decode("utf-8-sig"))
            if not isinstance(loaded, dict) or len(loaded) > 250:
                raise DocumentError("--overrides must be a JSON object with up to 250 manual SKU matches.")
            overrides = loaded
        catalog_text = _read_bounded(args.catalog, 256 * 1024, "Catalog CSV").decode("utf-8-sig")
        uploads = []
        total_bytes = 0
        for spec in args.files:
            prefix, sep, rest = spec.partition(":")
            if sep and prefix.lower() in {"opening", "invoice", "sale", "return"}:
                kind, path = prefix.lower(), Path(rest)
                raw = _read_bounded(path, MAX_FILE_BYTES, f"Source file {path.name}")
            else:
                path = Path(spec)
                raw = _read_bounded(path, MAX_FILE_BYTES, f"Source file {path.name}")
                detected = detect_document_kind(path.name, raw, allow_ocr=True)
                if not detected["kind"]:
                    raise DocumentError(f"Could not detect document kind for {path.name}. Prefix with kind:path.")
                kind = detected["kind"]
            total_bytes += len(raw)
            if total_bytes > MAX_TOTAL:
                raise DocumentError("Keep combined source files within 18 MB.")
            check_upload(path.name, kind, raw)
            uploads.append((path.name, kind, raw))
        gstr2b_input = None
        if args.gstr2b:
            g_raw = _read_bounded(args.gstr2b, MAX_FILE_BYTES, f"GSTR-2B file {args.gstr2b.name}")
            validate_gstr2b_upload(args.gstr2b.name, g_raw)
            total_bytes += len(g_raw)
            if total_bytes > MAX_TOTAL:
                raise DocumentError("Keep combined source files within 18 MB.")
            gstr2b_input = (args.gstr2b.name, g_raw)
        report = reconcile(uploads, catalog_text, args.start, args.end, bool(args.attested), overrides, gstr2b=gstr2b_input)
        output = report
        bundle_written = None
        csv_written = None
        if args.save_title:
            args.database.parent.mkdir(parents=True, exist_ok=True)
            vault = Vault(args.database)
            reconcile_args = {
                "start": args.start, "end": args.end, "catalog": catalog_text,
                "coverage_attested": bool(args.attested), "overrides": overrides,
                "gstr2b": gstr2b_input,
            }
            saved, _ = vault.save(args.save_title, uploads, reconcile_args, report)
            output = saved
            if args.out_bundle:
                _, zip_bytes = vault.export_case_bundle(saved["seal"]["case_id"], saved["seal"]["version"])
                _write_atomic(args.out_bundle, zip_bytes)
                bundle_written = str(args.out_bundle)
        if args.out_csv:
            csv_text = format_stock_schedule_csv(output, args.save_title or "", output.get("seal"))
            _write_atomic(args.out_csv, csv_text.encode("utf-8"))
            csv_written = str(args.out_csv)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError, DocumentError, sqlite3.Error) as exc:
        err = {"error": str(exc)}
        print(json.dumps(err, indent=2) if args.as_json else f"Reconciliation error: {exc}")
        return 1

    if args.as_json:
        payload = {
            **output,
            **({"bundle_path": bundle_written} if bundle_written else {}),
            **({"csv_path": csv_written} if csv_written else {}),
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"Status: {output['status']} / {output['counted_rows']} counted rows ({output['start']} to {output['end']})")
        for item in output["stock"]:
            bal = item["balance"] if item["balance"] is not None else f"{item['net']} net"
            print(f"- {item['sku']} ({item['name']}): {bal} {item['base_unit']}")
        if "seal" in output:
            print(f"Sealed v{output['seal']['version']} / {output['seal']['seal']}")
        if bundle_written:
            print(f"Bundle written: {bundle_written}")
        if csv_written:
            print(f"CSV written: {csv_written}")
    return 0 if output["status"] == "reconciled" else 2


def _cli_audit(argv):
    parser = argparse.ArgumentParser(prog="python -m stockproof audit",
                                     description="Verify audit chain, sealed version chains and blob hashes in a vault.")
    parser.add_argument("--database", type=Path, default=ROOT.parent / ".runtime" / "stockproof.sqlite3")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    if not args.database.is_file():
        msg = f"Vault file not found: {args.database}"
        print(json.dumps({"ok": False, "error": msg}, indent=2) if args.as_json else msg)
        return 1
    try:
        report = Vault(args.database).integrity_check()
    except sqlite3.Error as exc:
        msg = f"Vault could not be read: {exc}"
        print(json.dumps({"ok": False, "error": msg}, indent=2) if args.as_json else msg)
        return 1
    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        status = "OK" if report["ok"] else "FAILED"
        print(
            f"Vault audit: {status} / {report['cases']} cases, {report['versions_checked']} versions, "
            f"{report['blobs_checked']} blobs, {report['audit_entries']} audit entries"
        )
        for problem in report["problems"]:
            print(f"- {problem}")
    return 0 if report["ok"] else 1


def _cli_backup(argv):
    parser = argparse.ArgumentParser(
        prog="python -m stockproof backup",
        description="Write a transactionally consistent, integrity-verified SQLite backup of the local vault.",
    )
    parser.add_argument("destination", type=Path, help="Output path for the .sqlite3 backup file.")
    parser.add_argument("--database", type=Path, default=ROOT.parent / ".runtime" / "stockproof.sqlite3")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    if not args.database.is_file():
        msg = f"Vault file not found: {args.database}"
        print(json.dumps({"ok": False, "error": msg}, indent=2) if args.as_json else msg)
        return 1
    try:
        info = Vault(args.database).backup_to_file(args.destination)
    except (OSError, DocumentError, sqlite3.Error) as exc:
        msg = f"Backup failed: {exc}"
        print(json.dumps({"ok": False, "error": msg}, indent=2) if args.as_json else msg)
        return 1
    if args.as_json:
        print(json.dumps(info, indent=2))
    else:
        print(
            f"Vault backup written: {info['destination']} ({info['size']} bytes / SHA-256 {info['sha256']}) / "
            f"{info['cases']} cases, {info['versions_checked']} versions verified"
        )
    return 0


def _cli_llm_probe(argv):
    parser = argparse.ArgumentParser(
        prog="python -m stockproof llm-probe",
        description="Ping configured LLM provider API keys, list live available Vision/Text models, and optionally test extracting a scan.",
    )
    parser.add_argument("--provider", default=None, help="Filter to one provider (e.g. nvidia, groq, gemini, openrouter, openai, local).")
    parser.add_argument("--test-file", type=Path, default=None, help="Optional invoice image/PDF to run live extraction against.")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    load_local_dotenv()
    probe = probe_all_providers(provider_filter=args.provider)
    test_result = None
    if args.test_file:
        raw = _read_bounded(args.test_file, MAX_FILE_BYTES, f"Test file {args.test_file.name}")
        ocr_text = ""
        try:
            doc = parse_document(args.test_file.name, "invoice", raw)
            ocr_text = "\n".join(r.source.text for r in doc.rows)
        except DocumentError:
            ocr_text = ""
        test_result = extract_scan_with_llm(args.test_file.name, raw, ocr_text=ocr_text, provider_filter=args.provider)
    if args.as_json:
        print(json.dumps({"probe": probe, "test_result": test_result}, indent=2))
    else:
        print(f"Configured providers: {probe['configured_count']} (healthy: {probe['healthy_count']})")
        for p in probe["providers"]:
            state = "OK" if p["ok"] else f"ERROR ({p['error']})"
            print(f"- {p['name']} [{p['provider']}]: {state} / {p['latency_ms']} ms / {p['total_models']} models")
            if p["ok"]:
                print(f"  Selected vision: {p['selected_vision']}")
                print(f"  Selected text:   {p['selected_text']}")
                if p["vision_models"]:
                    print(f"  Vision models:   {', '.join(p['vision_models'][:8])}")
        if test_result:
            ext = test_result["extracted"]
            print(f"\nLive extraction [{test_result['provider']}:{test_result['model']} / {test_result.get('mode')} / {test_result['latency_ms']} ms]:")
            print(f"  Document: {ext['document_id']} / Date: {ext['document_date']} / Issuer: {ext['issuer']} ({ext['issuer_gstin']})")
            print(f"  Items ({len(ext['items'])}):")
            for it in ext["items"]:
                print(f"   * {it['item']} | qty={it['quantity']} {it['unit']} x {it['units_per_pack'] or '1'} | rate={it['unit_cost']} | ocr_ok={it['ocr_corroborated']}")
    return 0 if probe["healthy_count"] > 0 else 2


def main(argv=None):
    load_local_dotenv()
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list[:1] == ["verify"]:
        raise SystemExit(_cli_verify(args_list[1:]))
    if args_list[:1] == ["reconcile"]:
        raise SystemExit(_cli_reconcile(args_list[1:]))
    if args_list[:1] == ["audit"]:
        raise SystemExit(_cli_audit(args_list[1:]))
    if args_list[:1] == ["backup"]:
        raise SystemExit(_cli_backup(args_list[1:]))
    if args_list[:1] == ["llm-probe"]:
        raise SystemExit(_cli_llm_probe(args_list[1:]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--database", type=Path, default=ROOT.parent / ".runtime" / "stockproof.sqlite3",
                        help="SQLite file for saved cases. It stays on this device.")
    args = parser.parse_args(args_list)
    os.environ.setdefault("STOCKPROOF_OCR_LLM_FALLBACK", "1")
    args.database.parent.mkdir(parents=True, exist_ok=True)
    with StockProofServer(("127.0.0.1", args.port), Handler) as server:
        server.vault = Vault(args.database)
        print(f"StockProof is running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
