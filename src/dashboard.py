"""Loopback-only dashboard. Serve a fixed asset list and read-only events API."""
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).with_name("web")
ASSETS = {
    "/": ("text/html", "index.html"),
    "/dashboard.css": ("text/css", "dashboard.css"),
    "/dashboard.js": ("text/javascript", "dashboard.js"),
}
MAX_ROWS = 5000
HOST = "127.0.0.1"


def read_events(path):
    """Read the newest events. mode=ro prevents creating an empty DB by mistake."""
    if not path.is_file():
        raise FileNotFoundError("Event log unavailable.")
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1.5)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(events)")}
        required = {"id", "timestamp", "event_type", "file_path"}
        if not required.issubset(columns):
            raise ValueError("Missing events table or columns. Check your VIGIL installation.")
        # Rows recorded before v0.4 may have no score. Never infer LOW from NULL.
        score = "risk_score" if "risk_score" in columns else "NULL"
        level = "risk_level" if "risk_level" in columns else "NULL"
        query = f"""
            SELECT id, timestamp, event_type, file_path,
                   {score} AS risk_score, {level} AS risk_level
            FROM events ORDER BY id DESC LIMIT ?
        """
        rows = db.execute(query, (MAX_ROWS + 1,)).fetchall()
    return {
        "events": [dict(row) for row in rows[:MAX_ROWS]],
        "limited": len(rows) > MAX_ROWS,
        "legacy": "NULL" in (score, level),
    }


class Dashboard(BaseHTTPRequestHandler):
    """Serve only the interface and the event feed, never the project folder."""

    def log_message(self, *args):
        pass

    def reply(self, status, mime, data):
        body = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; connect-src 'self'; "
                         "script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != f"{HOST}:{self.server.server_port}":
            return self.reply(403, "text/plain", "Invalid host")
        if self.path in ASSETS:
            mime, name = ASSETS[self.path]
            return self.reply(200, mime, (WEB / name).read_text(encoding="utf-8"))
        if self.path != "/api/events":
            return self.reply(404, "text/plain", "Not found")
        if self.headers.get("X-Vigil") != "dashboard":
            return self.reply(403, "text/plain", "Open the dashboard instead.")
        try:
            payload = self.server.monitor.payload()
        except (FileNotFoundError, ValueError) as error:
            return self.reply(503, "application/json", json.dumps({"error": str(error)}))
        except (OSError, sqlite3.Error):
            return self.reply(503, "application/json", json.dumps(
                {"error": "Cannot read SQLite. Check the file and permissions, then retry."}))
        self.reply(200, "application/json", json.dumps(payload))


def create_server(monitor, port=8766):
    server = ThreadingHTTPServer((HOST, port), Dashboard)
    server.monitor = monitor
    return server
