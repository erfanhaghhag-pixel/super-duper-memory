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

    def request(self, method, path, body=None, token=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        headers = {}
        payload = None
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

    def test_event_persists(self):
        mod.record("test", "hello")
        self.assertEqual(mod.recent_events()[0][2], "hello")

    def test_event_count_is_exact(self):
        for i in range(101):
            mod.record("test", str(i))
        self.assertEqual(mod.event_count(), 101)

    def test_health_endpoint(self):
        status, data = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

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

    def test_invalid_payload_is_rejected(self):
        status, data = self.request(
            "POST", "/event", {"kind": "", "detail": "x"}, self.token
        )
        self.assertEqual(status, 400)
        self.assertEqual(mod.event_count(), 0)


if __name__ == "__main__":
    unittest.main()
