#!/usr/bin/env python3
"""TITAN 53 local engineering core for Android/Termux.

This is a bounded local command service, not the complete TITAN 53 architecture
or an operating-system sandbox. It stores an auditable task queue and only runs
predefined local quality checks after an authenticated owner approval.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import hmac
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
import uuid

ROOT = Path(__file__).resolve().parent
DB = ROOT / "titan53.sqlite3"
TOKEN_FILE = ROOT / ".owner_token"
HOST = "127.0.0.1"
PORT = int(os.environ.get("TITAN53_PORT", "8765"))
MAX_BODY_BYTES = 4096
MAX_OUTPUT_CHARS = 12000
TASK_TIMEOUT_SECONDS = 90
LOCK = threading.RLock()

ACTIONS = {
    "compile": [sys.executable, "-m", "compileall", "-q", "titan53.py", "tests"],
    "unit_tests": [
        sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"
    ],
}

if not 1 <= PORT <= 65535:
    raise ValueError("TITAN53_PORT must be between 1 and 65535")


def owner_token():
    """Load or create the local owner token; call only when starting the server."""
    if TOKEN_FILE.is_symlink():
        raise RuntimeError("Refusing to use a symlink as the owner-token file")
    if TOKEN_FILE.exists():
        if not TOKEN_FILE.is_file():
            raise RuntimeError("Owner-token path is not a regular file")
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            TOKEN_FILE.chmod(0o600)
            return token

    token = secrets.token_urlsafe(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(TOKEN_FILE, flags, 0o600)
    except FileExistsError:
        if TOKEN_FILE.is_symlink() or not TOKEN_FILE.is_file():
            raise RuntimeError("Unsafe owner-token file")
        existing = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if not existing:
            raise RuntimeError("Owner-token file is empty")
        TOKEN_FILE.chmod(0o600)
        return existing
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(token + "\n")
    TOKEN_FILE.chmod(0o600)
    return token


@contextmanager
def database():
    """Open, initialize, commit/rollback, and always close one connection."""
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute(
            """CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                kind TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                action TEXT NOT NULL,
                state TEXT NOT NULL,
                reject_reason TEXT NOT NULL DEFAULT '',
                exit_code INTEGER,
                output TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                started_at TEXT,
                finished_at TEXT
            )"""
        )
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _record(db, kind, detail):
    db.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))


def record(kind, detail):
    with LOCK, database() as db:
        _record(db, kind, detail)


def event_count():
    with LOCK, database() as db:
        return db.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def recent_events(limit=50):
    limit = max(1, min(int(limit), 500))
    with LOCK, database() as db:
        return db.execute(
            "SELECT id, kind, detail, created_at FROM events ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()


def _task_dict(row, include_output=True):
    result = dict(row)
    if not include_output:
        result.pop("description", None)
        result.pop("output", None)
        result.pop("reject_reason", None)
    return result


def create_task(title, description, action):
    task_id = uuid.uuid4().hex
    with LOCK, database() as db:
        db.execute(
            "INSERT INTO tasks(id,title,description,action,state) VALUES (?,?,?,?,?)",
            (task_id, title, description, action, "awaiting_approval"),
        )
        _record(db, "task_created", task_id + ":" + action)
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return _task_dict(row)


def get_task(task_id):
    with LOCK, database() as db:
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return _task_dict(row) if row else None


def list_tasks(limit=50):
    limit = max(1, min(int(limit), 100))
    with LOCK, database() as db:
        rows = db.execute(
            "SELECT * FROM tasks ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [_task_dict(row, include_output=False) for row in rows]


def task_state_counts():
    with LOCK, database() as db:
        rows = db.execute("SELECT state, COUNT(*) AS n FROM tasks GROUP BY state").fetchall()
        return {row["state"]: row["n"] for row in rows}


def _run_allowed_action(action):
    """Run one fixed quality command; arbitrary shell commands are never accepted."""
    command = ACTIONS.get(action)
    if command is None:
        raise ValueError("Action is not allowlisted")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TASK_TIMEOUT_SECONDS,
            check=False,
        )
        output = (completed.stdout or "")[-MAX_OUTPUT_CHARS:]
        return completed.returncode, output, False
    except subprocess.TimeoutExpired as exc:
        raw = exc.stdout or ""
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        return 124, (str(raw) + "\nTask timed out.")[-MAX_OUTPUT_CHARS:], True
    except OSError as exc:
        return 126, ("Execution error: " + str(exc))[-MAX_OUTPUT_CHARS:], False


def approve_and_run(task_id):
    """Atomically claim an awaiting task, run its fixed action, and persist the result."""
    with LOCK, database() as db:
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            return None, "not_found"
        if row["state"] != "awaiting_approval":
            return _task_dict(row), "state_conflict"
        if row["action"] not in ACTIONS:
            return _task_dict(row), "action_not_allowed"
        db.execute(
            "UPDATE tasks SET state='running', started_at=CURRENT_TIMESTAMP, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=? AND state='awaiting_approval'",
            (task_id,),
        )
        _record(db, "task_approved_and_started", task_id + ":" + row["action"])
        action = row["action"]

    exit_code, output, timed_out = _run_allowed_action(action)
    state = "succeeded" if exit_code == 0 else "failed"
    with LOCK, database() as db:
        db.execute(
            "UPDATE tasks SET state=?, exit_code=?, output=?, finished_at=CURRENT_TIMESTAMP, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=? AND state='running'",
            (state, exit_code, output, task_id),
        )
        _record(db, "task_finished", task_id + ":" + state)
        final = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        result = _task_dict(final)
    return result, "timed_out" if timed_out else "ok"


def reject_task(task_id, reason):
    with LOCK, database() as db:
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            return None, "not_found"
        if row["state"] != "awaiting_approval":
            return _task_dict(row), "state_conflict"
        db.execute(
            "UPDATE tasks SET state='rejected', reject_reason=?, finished_at=CURRENT_TIMESTAMP, "
            "updated_at=CURRENT_TIMESTAMP WHERE id=? AND state='awaiting_approval'",
            (reason, task_id),
        )
        _record(db, "task_rejected", task_id)
        final = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return _task_dict(final), "ok"


class Handler(BaseHTTPRequestHandler):
    server_version = "TITAN53Local/2.0"

    def respond(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        token = getattr(self.server, "owner_token", "")
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + token
        return bool(token) and hmac.compare_digest(
            supplied.encode("utf-8"), expected.encode("utf-8")
        )

    def read_json(self, required=True):
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "0")
        except (ValueError, OverflowError):
            return None, (400, "invalid_content_length")
        if length < 0 or (required and length == 0):
            return None, (400, "body_size_invalid")
        if length > MAX_BODY_BYTES:
            return None, (413, "body_size_invalid")
        if length == 0:
            return {}, None
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                return None, (400, "incomplete_body")
            value = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, (400, "invalid_json")
        if not isinstance(value, dict):
            return None, (400, "json_object_required")
        return value, None

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            return self.respond(200, {
                "ok": True,
                "service": "TITAN53-local",
                "device_scope": "localhost-only",
            })
        if path == "/status":
            try:
                return self.respond(200, {
                    "ok": True,
                    "events": event_count(),
                    "tasks": task_state_counts(),
                })
            except sqlite3.Error:
                return self.respond(500, {"error": "storage_error"})

        if path == "/events":
            if not self.authorized():
                return self.respond(401, {"error": "owner_auth_required"})
            try:
                return self.respond(200, {
                    "events": [dict(item) for item in recent_events(100)]
                })
            except sqlite3.Error:
                return self.respond(500, {"error": "storage_error"})

        if path == "/tasks" or path.startswith("/tasks/"):
            if not self.authorized():
                return self.respond(401, {"error": "owner_auth_required"})
            if path == "/tasks":
                return self.respond(200, {"tasks": list_tasks()})
            task_id = path.removeprefix("/tasks/")
            if len(task_id) != 32 or any(ch not in "0123456789abcdef" for ch in task_id):
                return self.respond(404, {"error": "not_found"})
            task = get_task(task_id)
            return self.respond(200, {"task": task}) if task else self.respond(404, {"error": "not_found"})

        return self.respond(404, {"error": "not_found"})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/event", "/tasks") and not path.startswith("/tasks/"):
            return self.respond(404, {"error": "not_found"})
        if not self.authorized():
            return self.respond(401, {"error": "owner_auth_required"})

        body, error = self.read_json(required=(path != "/tasks/" and not path.endswith("/approve")))
        if error:
            return self.respond(error[0], {"error": error[1]})

        if path == "/event":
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

        if path == "/tasks":
            title = body.get("title")
            description = body.get("description", "")
            action = body.get("action")
            if (
                not isinstance(title, str) or not title.strip() or len(title) > 120
                or not isinstance(description, str) or len(description) > 2000
                or not isinstance(action, str) or action not in ACTIONS
            ):
                return self.respond(400, {
                    "error": "task_invalid",
                    "allowed_actions": sorted(ACTIONS),
                })
            try:
                task = create_task(title.strip(), description, action)
            except sqlite3.Error:
                return self.respond(500, {"error": "storage_error"})
            return self.respond(201, {"task": task, "approval_required": True})

        parts = path.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "tasks":
            return self.respond(404, {"error": "not_found"})
        task_id, operation = parts[1], parts[2]
        if len(task_id) != 32 or any(ch not in "0123456789abcdef" for ch in task_id):
            return self.respond(404, {"error": "not_found"})
        if operation == "approve":
            try:
                task, result = approve_and_run(task_id)
            except sqlite3.Error:
                return self.respond(500, {"error": "storage_error"})
            if result == "not_found":
                return self.respond(404, {"error": "not_found"})
            if result == "state_conflict":
                return self.respond(409, {"error": "task_not_awaiting_approval", "task": task})
            if result == "action_not_allowed":
                return self.respond(403, {"error": "action_not_allowed"})
            status = 200 if task["state"] == "succeeded" else 500
            return self.respond(status, {"task": task, "runner": result})
        if operation == "reject":
            reason = body.get("reason")
            if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
                return self.respond(400, {"error": "reason_invalid"})
            try:
                task, result = reject_task(task_id, reason.strip())
            except sqlite3.Error:
                return self.respond(500, {"error": "storage_error"})
            if result == "not_found":
                return self.respond(404, {"error": "not_found"})
            if result == "state_conflict":
                return self.respond(409, {"error": "task_not_awaiting_approval", "task": task})
            return self.respond(200, {"task": task})
        return self.respond(404, {"error": "not_found"})

    def log_message(self, *_):
        # Avoid writing request details or authorization tokens to shared logs.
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
    print("Only allowlisted compile/unit-test actions can run, after owner approval.")
    print("Localhost only. Stop with Ctrl+C.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping TITAN 53 local core...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
