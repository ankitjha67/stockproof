"""Run Countercheck on the local machine with `python app.py`."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from countercheck.language import train
from countercheck.triage import DEMO_DAY, LEDGER, SCENARIOS, SHOP, triage


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "web"
ASSETS = {"/": ("index.html", "text/html"), "/styles.css": ("styles.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}


class CaseStore:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS cases (
                id TEXT PRIMARY KEY, created TEXT NOT NULL, title TEXT NOT NULL,
                outcome TEXT NOT NULL, state TEXT NOT NULL, amount INTEGER
            )""")

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def save(self, report, result):
        case_id = "CC-" + hashlib.sha256(report.encode("utf-8")).hexdigest()[:10].upper()
        case = {"id": case_id, "created": datetime.now(timezone.utc).isoformat(),
                "title": result["intent_label"], "outcome": result["title"],
                "state": "Logged" if result["outcome"] == "received" else "Queued",
                "amount": result["fields"]["amount"]}
        with closing(self.connect()) as conn, conn:
            cur = conn.execute("""INSERT OR IGNORE INTO cases
                (id, created, title, outcome, state, amount)
                VALUES (:id, :created, :title, :outcome, :state, :amount)""", case)
            saved = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            return dict(saved), bool(cur.rowcount)

    def list(self):
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM cases ORDER BY created DESC LIMIT 30")]


class Handler(BaseHTTPRequestHandler):
    def send(self, status, payload, media_type="application/json"):
        if media_type == "application/json":
            payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", media_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path in ASSETS:
            file_name, media_type = ASSETS[self.path]
            self.send(200, (STATIC / file_name).read_bytes(), media_type)
        elif self.path == "/api/demo":
            self.send(200, {"shop": SHOP, "date": DEMO_DAY, "scenarios": SCENARIOS, "ledger": LEDGER})
        elif self.path == "/api/cases":
            self.send(200, self.server.store.list())
        else:
            self.send(404, {"error": "Page not found."})

    def do_POST(self):
        if self.path not in {"/api/triage", "/api/cases"}:
            self.send(404, {"error": "Page not found."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 1 <= length <= 8192:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            report = payload.get("report", "") if isinstance(payload, dict) else ""
            report = report.strip() if isinstance(report, str) else ""
            if not 8 <= len(report) <= 600:
                raise ValueError
            report.encode("utf-8")
        except (ValueError, UnicodeError):
            self.send(400, {"error": "Enter a report between 8 and 600 characters."})
            return

        result = triage(report)
        if self.path == "/api/triage":
            self.send(200, result)
        else:
            case, created = self.server.store.save(report, result)
            self.send(201 if created else 200, {"case": case, "created": created})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--database", type=Path, default=ROOT / ".runtime" / "cases.sqlite3")
    args = parser.parse_args()
    train()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.store = CaseStore(args.database)
        print(f"Countercheck is running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
