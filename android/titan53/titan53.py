#!/usr/bin/env python3
"""TITAN 53 local starter core for Android/Termux.

This is an experimental local event service, not the complete TITAN 53
architecture. It binds only to loopback and makes no outbound connections.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import secrets
import sqlite3
import threading

ROOT = Path(__file__).resolve().parent
DB = ROOT / "titan53.sqlite3"
TOKEN_FILE = ROOT / ".owner_token"
HOST = "127.0.0.1"
PORT = int(os.environ.get("TITAN53_PORT", "8765"))
MAX_BODY_BYTES = 4096
LOCK = threading.Lock()

if not 1 <= PORT <= 65535:
    raise ValueError("TITAN53_PORT must be between 1 and 65535")


def owner_token():
    """Load or create the local owner token; call only when starting the server."""
    if TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            try:
                TOKEN_FILE.chmod(0o600)
            except OSError:
                pass
            return token

    token = secrets.token_urlsafe(32)
    # Restrict access at file creation where supported, then enforce it again.
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(TOKEN_FILE, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
        try:
            TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    return token


@contextmanager
def database():
    """Open, initialize, commit/rollback, and always close one connection."""
    db = sqlite3.connect(DB, timeout=10)
    try:
        db.execute(
            """CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                kind TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def record(kind, detail):
    with LOCK, database() as db:
        db.execute(
            "INSERT INTO events(kind, detail) VALUES (?, ?)",
            (kind, detail),
        )


def event_count():
    with LOCK, database() as db:
        return db.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def recent_events(limit=50):
    limit = max(1, min(int(limit), 500))
    with LOCK, database() as db:
        return db.execute(
            "SELECT id, kind, detail, created_at FROM events "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()


class Handler(BaseHTTPRequestHandler):
    server_version = "TITAN53Local/1.2"

    def respond(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self.respond(200, {
                "ok": True,
                "service": "TITAN53-local",
                "device_scope": "localhost-only",
            })
        if self.path == "/status":
            try:
                return self.respond(200, {
                    "ok": True,
                    "events": event_count(),
                })
            except sqlite3.Error:
                return self.respond(500, {"error": "storage_error"})
        return self.respond(404, {"error": "not_found"})

    def do_POST(self):
        if self.path != "/event":
            return self.respond(404, {"error": "not_found"})

        token = getattr(self.server, "owner_token", "")
        if not token or self.headers.get("Authorization", "") != "Bearer " + token:
            return self.respond(401, {"error": "owner_auth_required"})

        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "0")
        except ValueError:
            return self.respond(400, {"error": "invalid_content_length"})
        if length < 1:
            return self.respond(400, {"error": "body_size_invalid"})
        if length > MAX_BODY_BYTES:
            return self.respond(413, {"error": "body_size_invalid"})

        try:
            body_bytes = self.rfile.read(length)
            if len(body_bytes) != length:
                return self.respond(400, {"error": "incomplete_body"})
            body = json.loads(body_bytes)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self.respond(400, {"error": "invalid_json"})

        if not isinstance(body, dict):
            return self.respond(400, {"error": "json_object_required"})

        kind, detail = body.get("kind"), body.get("detail")
        if (
            not isinstance(kind, str)
            or not isinstance(detail, str)
            or not kind.strip()
            or len(kind) > 40
            or len(detail) > 1000
        ):
            return self.respond(400, {"error": "kind/detail_invalid"})

        try:
            record(kind.strip(), detail)
        except sqlite3.Error:
            return self.respond(500, {"error": "storage_error"})
        return self.respond(201, {"ok": True, "stored": True})

    def log_message(self, *_):
        # Do not write request details or authorization tokens to shared logs.
        pass


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    token = owner_token()
    server = LocalServer((HOST, PORT), Handler)
    server.owner_token = token
    print(f"TITAN 53 local core: http://{HOST}:{PORT}/health")
    print(f"Owner token saved at: {TOKEN_FILE}")
    print("This service is localhost-only. Stop with Ctrl+C.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping TITAN 53 local core...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
