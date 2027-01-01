import http.client
import importlib.util
import json
import tempfile
import threading
import unittest
from pathlib import Path

CORE = Path(__file__).parents[1] / "titan53.py"
spec = importlib.util.spec_from_file_location("titan53_under_test", CORE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = mod.DB
        mod.DB = Path(self.tmp.name) / "test.sqlite3"
        self.token = "test-owner-token"
        self.server = mod.LocalServer(("127.0.0.1", 0), mod.Handler)
        self.server.owner_token = self.token
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        mod.DB = self.old_db
        self.tmp.cleanup()

    def request(self, method, path, body=None, token=None, raw_body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        headers = {}
        payload = raw_body
        if body is not None:
            payload = json.dumps(body)
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = json.loads(response.read())
        status = response.status
        conn.close()
        return status, data

    def test_owner_token_is_created_and_persisted(self):
        old_token_file = mod.TOKEN_FILE
        try:
            mod.TOKEN_FILE = Path(self.tmp.name) / ".owner_token"
            first = mod.owner_token()
            second = mod.owner_token()
            self.assertTrue(first)
            self.assertEqual(first, second)
            self.assertEqual(mod.TOKEN_FILE.read_text(encoding="utf-8").strip(), first)
            if hasattr(mod.TOKEN_FILE.stat(), "st_mode"):
                self.assertEqual(mod.TOKEN_FILE.stat().st_mode & 0o777, 0o600)
        finally:
            mod.TOKEN_FILE = old_token_file

    def test_event_persists_and_can_be_read(self):
        mod.record("test", "hello")
        self.assertEqual(mod.recent_events()[0][2], "hello")
        self.assertEqual(mod.event_count(), 1)

    def test_event_count_is_exact(self):
        for i in range(101):
            mod.record("test", str(i))
        self.assertEqual(mod.event_count(), 101)

    def test_health_endpoint(self):
        status, data = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["device_scope"], "localhost-only")

    def test_status_endpoint_returns_exact_count(self):
        mod.record("test", "one")
        mod.record("test", "two")
        status, data = self.request("GET", "/status")
        self.assertEqual(status, 200)
        self.assertEqual(data["events"], 2)

    def test_unknown_route_returns_404(self):
        status, data = self.request("GET", "/missing")
        self.assertEqual(status, 404)
        self.assertEqual(data["error"], "not_found")

    def test_event_requires_owner_token(self):
        status, data = self.request("POST", "/event", {"kind": "x", "detail": "y"})
        self.assertEqual(status, 401)
        self.assertEqual(mod.event_count(), 0)

    def test_authorized_event_is_stored(self):
        status, data = self.request(
            "POST", "/event", {"kind": "note", "detail": "saved"}, self.token
        )
        self.assertEqual(status, 201)
        self.assertEqual(mod.event_count(), 1)
        self.assertEqual(mod.recent_events()[0][2], "saved")

    def test_invalid_payload_is_rejected(self):
        status, data = self.request(
            "POST", "/event", {"kind": "", "detail": "x"}, self.token
        )
        self.assertEqual(status, 400)
        self.assertEqual(mod.event_count(), 0)

    def test_non_object_json_is_rejected(self):
        status, data = self.request(
            "POST", "/event", token=self.token, raw_body='["not","object"]'
        )
        self.assertEqual(status, 400)
        self.assertEqual(mod.event_count(), 0)

    def test_invalid_json_is_rejected(self):
        status, data = self.request(
            "POST", "/event", token=self.token, raw_body="{"
        )
        self.assertEqual(status, 400)
        self.assertEqual(mod.event_count(), 0)

    def test_detail_over_limit_is_rejected(self):
        status, data = self.request(
            "POST",
            "/event",
            {"kind": "note", "detail": "x" * 1001},
            self.token,
        )
        self.assertEqual(status, 400)
        self.assertEqual(mod.event_count(), 0)

    def test_large_body_is_rejected(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        payload = b"x" * (mod.MAX_BODY_BYTES + 1)
        conn.request(
            "POST", "/event", body=payload,
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Length": str(len(payload)),
            },
        )
        response = conn.getresponse()
        data = json.loads(response.read())
        conn.close()
        self.assertEqual(response.status, 413)
        self.assertEqual(data["error"], "body_size_invalid")
        self.assertEqual(mod.event_count(), 0)


if __name__ == "__main__":
    unittest.main()
