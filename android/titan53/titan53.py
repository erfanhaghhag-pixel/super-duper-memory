#!/usr/bin/env python3
"""TITAN 53 Android/Termux local starter core. Standard-library only."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json, os, secrets, sqlite3, threading

ROOT = Path(__file__).resolve().parent
DB = ROOT / "titan53.sqlite3"
TOKEN_FILE = ROOT / ".owner_token"
HOST, PORT = "127.0.0.1", int(os.environ.get("TITAN53_PORT", "8765"))
LOCK = threading.Lock()

def owner_token():
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(32)
    TOKEN_FILE.write_text(token, encoding="utf-8")
    try: TOKEN_FILE.chmod(0o600)
    except OSError: pass
    return token

TOKEN = owner_token()

def connect():
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    return db

def record(kind, detail):
    with LOCK, connect() as db:
        db.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))

def recent_events(limit=50):
    with LOCK, connect() as db:
        return db.execute("SELECT id,kind,detail,created_at FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

class Handler(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path == "/health": return self.respond(200, {"ok": True, "service": "TITAN53-local", "device_scope": "localhost-only"})
        if self.path == "/status": return self.respond(200, {"ok": True, "events": len(recent_events(100000))})
        return self.respond(404, {"error": "not_found"})
    def do_POST(self):
        if self.path != "/event": return self.respond(404, {"error": "not_found"})
        if self.headers.get("Authorization", "") != "Bearer " + TOKEN:
            return self.respond(401, {"error": "owner_auth_required"})
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 4096)
            body = json.loads(self.rfile.read(length) or b"{}")
            kind, detail = body.get("kind"), body.get("detail")
            if not isinstance(kind, str) or not isinstance(detail, str) or len(kind)>40 or len(detail)>1000:
                return self.respond(400, {"error": "kind/detail invalid"})
            record(kind, detail)
            return self.respond(201, {"ok": True, "stored": True})
        except (ValueError, json.JSONDecodeError): return self.respond(400, {"error": "invalid_json"})
    def log_message(self, *_): pass

if __name__ == "__main__":
    print(f"TITAN 53 local core: http://{HOST}:{PORT}/health")
    print(f"Owner token saved at: {TOKEN_FILE}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
