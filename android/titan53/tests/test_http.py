import importlib.util
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

spec = importlib.util.spec_from_file_location(
    "titan53", Path(__file__).parents[1] / "titan53.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class CoreHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db, self.old_token = mod.DB, mod.TOKEN
        mod.DB = Path(self.tmp.name) / "test.sqlite3"
        mod.TOKEN = "test-owner-token"
        self.server = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        mod.DB, mod.TOKEN = self.old_db, self.old_token
        self.tmp.cleanup()

    def request(self, path, method="GET", body=None, token=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        req = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            response = urlopen(req, timeout=3)
        except HTTPError as exc:
            response = exc
        return response.code, json.loads(response.read().decode("utf-8"))

    def test_health_endpoint(self):
        status, payload = self.request("/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["device_scope"], "localhost-only")

    def test_status_endpoint_starts_empty(self):
        status, payload = self.request("/status")
        self.assertEqual(status, 200)
        self.assertEqual(payload["events"], 0)

    def test_status_endpoint_counts_events(self):
        mod.record("one", "first")
        mod.record("two", "second")
        status, payload = self.request("/status")
        self.assertEqual(status, 200)
        self.assertEqual(payload["events"], 2)

    def test_event_rejects_missing_token(self):
        status, payload = self.request("/event", "POST", {"kind": "test", "detail": "x"})
        self.assertEqual(status, 401)
        self.assertEqual(payload["error"], "owner_auth_required")

    def test_event_rejects_wrong_token(self):
        status, payload = self.request(
            "/event", "POST", {"kind": "test", "detail": "x"}, token="wrong-token"
        )
        self.assertEqual(status, 401)
        self.assertEqual(payload["error"], "owner_auth_required")

    def test_event_accepts_owner_token_and_persists(self):
        status, payload = self.request(
            "/event", "POST", {"kind": "test", "detail": "saved"},
            token="test-owner-token"
        )
        self.assertEqual(status, 201)
        self.assertTrue(payload["stored"])
        self.assertEqual(mod.recent_events()[0][2], "saved")

    def test_event_rejects_malformed_json(self):
        req = Request(
            self.base + "/event",
            data=b"{",
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer test-owner-token",
            },
            method="POST",
        )
        try:
            response = urlopen(req, timeout=3)
        except HTTPError as exc:
            response = exc
        self.assertEqual(response.code, 400)

    def test_unknown_route_returns_404(self):
        status, payload = self.request("/not-a-route")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], "not_found")


if __name__ == "__main__":
    unittest.main()
