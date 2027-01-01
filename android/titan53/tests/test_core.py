import http.client
import importlib.util
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

CORE = Path(__file__).parents[1] / "titan53.py"
spec = importlib.util.spec_from_file_location("titan53_under_test", CORE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = mod.DB
        self.old_token_file = mod.TOKEN_FILE
        mod.DB = Path(self.tmp.name) / "test.sqlite3"
        mod.TOKEN_FILE = Path(self.tmp.name) / ".owner_token"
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
        mod.TOKEN_FILE = self.old_token_file
        self.tmp.cleanup()

    def request(self, method, path, body=None, token=None, raw_body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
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

    def create_task(self, action="compile"):
        return self.request(
            "POST", "/tasks",
            {"title": "Check local source", "description": "Owner-requested check", "action": action},
            self.token,
        )

    def test_owner_token_is_created_and_persisted(self):
        first = mod.owner_token()
        second = mod.owner_token()
        self.assertTrue(first)
        self.assertEqual(first, second)
        self.assertEqual(mod.TOKEN_FILE.read_text(encoding="utf-8").strip(), first)
        self.assertEqual(mod.TOKEN_FILE.stat().st_mode & 0o777, 0o600)

    def test_owner_token_refuses_symlink(self):
        target = Path(self.tmp.name) / "target"
        target.write_text("secret", encoding="utf-8")
        link = Path(self.tmp.name) / "token-link"
        link.symlink_to(target)
        mod.TOKEN_FILE = link
        with self.assertRaises(RuntimeError):
            mod.owner_token()

    def test_event_persists_and_can_be_read(self):
        mod.record("test", "hello")
        self.assertEqual(mod.recent_events()[0]["detail"], "hello")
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

    def test_status_endpoint_returns_exact_counts(self):
        mod.record("test", "one")
        self.create_task()
        status, data = self.request("GET", "/status")
        self.assertEqual(status, 200)
        self.assertEqual(data["events"], 2)
        self.assertEqual(data["tasks"]["awaiting_approval"], 1)

    def test_event_ledger_is_owner_only(self):
        mod.record("audit", "owner event")
        status, _ = self.request("GET", "/events")
        self.assertEqual(status, 401)
        status, data = self.request("GET", "/events", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(data["events"][0]["detail"], "owner event")

    def test_unknown_route_returns_404(self):
        status, data = self.request("GET", "/missing")
        self.assertEqual(status, 404)
        self.assertEqual(data["error"], "not_found")

    def test_non_ascii_owner_token_is_rejected_cleanly(self):
        status, data = self.request(
            "POST", "/event", {"kind": "x", "detail": "y"}, token="wrong-ñ"
        )
        self.assertEqual(status, 401)
        self.assertEqual(data["error"], "owner_auth_required")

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
        self.assertEqual(mod.recent_events()[0]["detail"], "saved")

    def test_invalid_event_payload_is_rejected(self):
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
        status, data = self.request("POST", "/event", token=self.token, raw_body="{")
        self.assertEqual(status, 400)
        self.assertEqual(mod.event_count(), 0)

    def test_detail_over_limit_is_rejected(self):
        status, data = self.request(
            "POST", "/event", {"kind": "note", "detail": "x" * 1001}, self.token
        )
        self.assertEqual(status, 400)
        self.assertEqual(mod.event_count(), 0)

    def test_large_body_is_rejected(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        payload = b"x" * (mod.MAX_BODY_BYTES + 1)
        conn.request(
            "POST", "/event", body=payload,
            headers={"Authorization": "Bearer " + self.token, "Content-Length": str(len(payload))},
        )
        response = conn.getresponse()
        data = json.loads(response.read())
        conn.close()
        self.assertEqual(response.status, 413)
        self.assertEqual(data["error"], "body_size_invalid")
        self.assertEqual(mod.event_count(), 0)

    def test_task_creation_requires_owner_token(self):
        status, data = self.request(
            "POST", "/tasks", {"title": "x", "action": "compile"}
        )
        self.assertEqual(status, 401)

    def test_task_is_created_waiting_for_approval(self):
        status, data = self.create_task()
        self.assertEqual(status, 201)
        self.assertTrue(data["approval_required"])
        self.assertEqual(data["task"]["state"], "awaiting_approval")
        self.assertEqual(data["task"]["action"], "compile")

    def test_arbitrary_task_action_is_rejected(self):
        for action in ("shell", ["python", "-c", "print(1)"]):
            status, data = self.request(
                "POST", "/tasks", {"title": "x", "action": action}, self.token
            )
            self.assertEqual(status, 400)
        self.assertEqual(mod.task_state_counts(), {})

    def test_task_list_is_owner_only_and_hides_detail(self):
        self.create_task()
        status, _ = self.request("GET", "/tasks")
        self.assertEqual(status, 401)
        status, data = self.request("GET", "/tasks", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertNotIn("description", data["tasks"][0])
        self.assertNotIn("output", data["tasks"][0])

    def test_task_detail_is_owner_only(self):
        _, created = self.create_task()
        task_id = created["task"]["id"]
        status, _ = self.request("GET", "/tasks/" + task_id)
        self.assertEqual(status, 401)
        status, data = self.request("GET", "/tasks/" + task_id, token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(data["task"]["description"], "Owner-requested check")

    def test_approval_runs_fixed_action_and_persists_result(self):
        _, created = self.create_task("compile")
        task_id = created["task"]["id"]
        with patch.object(mod, "_run_allowed_action", return_value=(0, "compile ok", False)) as runner:
            status, data = self.request(
                "POST", f"/tasks/{task_id}/approve", token=self.token
            )
        runner.assert_called_once_with("compile")
        self.assertEqual(status, 200)
        self.assertEqual(data["task"]["state"], "succeeded")
        self.assertEqual(data["task"]["output"], "compile ok")
        self.assertEqual(data["task"]["exit_code"], 0)

    def test_failed_approval_is_persisted_as_failed(self):
        _, created = self.create_task("unit_tests")
        task_id = created["task"]["id"]
        with patch.object(mod, "_run_allowed_action", return_value=(1, "test failed", False)):
            status, data = self.request("POST", f"/tasks/{task_id}/approve", token=self.token)
        self.assertEqual(status, 500)
        self.assertEqual(data["task"]["state"], "failed")
        self.assertEqual(data["task"]["output"], "test failed")

    def test_task_cannot_be_approved_twice(self):
        _, created = self.create_task()
        task_id = created["task"]["id"]
        with patch.object(mod, "_run_allowed_action", return_value=(0, "ok", False)):
            self.request("POST", f"/tasks/{task_id}/approve", token=self.token)
            status, data = self.request("POST", f"/tasks/{task_id}/approve", token=self.token)
        self.assertEqual(status, 409)
        self.assertEqual(data["task"]["state"], "succeeded")

    def test_reject_task_persists_reason(self):
        _, created = self.create_task()
        task_id = created["task"]["id"]
        status, data = self.request(
            "POST", f"/tasks/{task_id}/reject", {"reason": "Needs revision"}, self.token
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["task"]["state"], "rejected")
        self.assertEqual(data["task"]["reject_reason"], "Needs revision")

    def test_rejected_task_cannot_be_run(self):
        _, created = self.create_task()
        task_id = created["task"]["id"]
        self.request(
            "POST", f"/tasks/{task_id}/reject", {"reason": "No"}, self.token
        )
        with patch.object(mod, "_run_allowed_action") as runner:
            status, data = self.request("POST", f"/tasks/{task_id}/approve", token=self.token)
        runner.assert_not_called()
        self.assertEqual(status, 409)
        self.assertEqual(data["task"]["state"], "rejected")

    def test_invalid_rejection_reason_is_rejected(self):
        _, created = self.create_task()
        task_id = created["task"]["id"]
        status, data = self.request(
            "POST", f"/tasks/{task_id}/reject", {"reason": " "}, self.token
        )
        self.assertEqual(status, 400)

    def test_unknown_task_is_not_found(self):
        status, data = self.request(
            "POST", "/tasks/" + "0" * 32 + "/approve", token=self.token
        )
        self.assertEqual(status, 404)

    def test_only_predefined_actions_exist(self):
        self.assertEqual(set(mod.ACTIONS), {"compile", "unit_tests"})
        with self.assertRaises(ValueError):
            mod._run_allowed_action("arbitrary_shell")


if __name__ == "__main__":
    unittest.main()
