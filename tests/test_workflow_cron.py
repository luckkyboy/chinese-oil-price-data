from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

from oilprice.workflow_decision import ADJUSTMENT_DAY_TIMES, CATCH_UP_TIMES


CRON_ROOT = Path(__file__).resolve().parents[1] / "ops/github-runner"
spec = importlib.util.spec_from_file_location("workflow_cron_dispatch", CRON_ROOT / "dispatch.py")
dispatch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)


class WorkflowCronTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(dispatch.os.environ, {
            "GITHUB_REPOSITORY": "owner/repo", "GITHUB_TOKEN": "test-secret",
            "GITHUB_REF": "main", "GITHUB_WORKFLOW": "daily-fetch.yml",
        }, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.busy_patch = patch.object(dispatch, "workflow_busy", return_value=False)
        self.busy = self.busy_patch.start()
        self.addCleanup(self.busy_patch.stop)

    def test_dispatch_sends_beijing_time_and_only_automatic_input(self) -> None:
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch.object(dispatch, "datetime") as clock, \
                patch.object(dispatch, "urlopen", return_value=response) as send:
            clock.now.return_value = datetime(2026, 11, 27, 11, 0, 1, tzinfo=ZoneInfo("Asia/Shanghai"))
            dispatch.dispatch()
        clock.now.assert_called_once_with(ZoneInfo("Asia/Shanghai"))
        request = send.call_args.args[0]
        self.assertEqual(request.full_url,
                         "https://api.github.com/repos/owner/repo/actions/workflows/daily-fetch.yml/dispatches")
        self.assertEqual(json.loads(request.data), {
            "ref": "main", "inputs": {"triggered_at": "2026-11-27 11:00:01"},
        })
        self.assertEqual(request.get_header("Authorization"), "Bearer test-secret")

    def test_post_network_error_is_not_retried(self) -> None:
        response = MagicMock()
        response.__enter__.return_value.status = 204
        with patch.object(dispatch, "urlopen", side_effect=[URLError("timeout"), response]) as send, \
                patch.object(dispatch.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "not retried"):
                dispatch.dispatch()
        send.assert_called_once()
        sleep.assert_not_called()

    def test_permission_error_is_not_retried_and_does_not_expose_token(self) -> None:
        error = HTTPError("https://api.github.com", 403, "test-secret", {}, None)
        with patch.object(dispatch, "urlopen", side_effect=error) as send, \
                patch.object(dispatch.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "HTTP 403") as raised:
                dispatch.dispatch()
        self.assertNotIn("test-secret", str(raised.exception))
        send.assert_called_once()
        sleep.assert_not_called()

    def test_server_errors_stop_after_three_attempts(self) -> None:
        error = HTTPError("https://api.github.com", 503, "unavailable", {}, None)
        self.busy.side_effect = error
        with patch.object(dispatch, "urlopen") as send, \
                patch.object(dispatch.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
                dispatch.dispatch()
        send.assert_not_called()
        self.assertEqual(self.busy.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_busy_workflow_skips_without_post(self) -> None:
        self.busy.return_value = True
        with patch.object(dispatch, "urlopen") as send:
            dispatch.dispatch()
        send.assert_not_called()

    def test_active_statuses_are_checked_across_all_branches(self) -> None:
        import io
        self.busy_patch.stop()
        for active in ("in_progress", "queued", "requested", "waiting", "pending", None):
            calls = []
            def answer(request, **kwargs):
                calls.append(request.full_url)
                runs = [{"id": 123}] if f"status={active}&" in request.full_url else []
                return io.BytesIO(json.dumps({"workflow_runs": runs}).encode())
            with self.subTest(active=active), patch.object(dispatch, "urlopen", side_effect=answer):
                self.assertEqual(dispatch.workflow_busy("https://api.github.com/workflow", {}), active is not None)
                self.assertTrue(all("branch=" not in url for url in calls))

    def test_malformed_check_response_prevents_dispatch(self) -> None:
        import io
        self.busy_patch.stop()
        with patch.object(dispatch, "urlopen", return_value=io.BytesIO(b'{}')) as send:
            with self.assertRaisesRegex(RuntimeError, "Invalid workflow status"):
                dispatch.dispatch()
        self.assertEqual(send.call_args.args[0].get_method(), "GET")
        send.assert_called_once()

    def test_missing_configuration_fails_before_network(self) -> None:
        with patch.dict(dispatch.os.environ, {"GITHUB_TOKEN": ""}), \
                patch.object(dispatch, "urlopen") as send, self.assertRaises(ValueError):
            dispatch.dispatch()
        send.assert_not_called()

    def test_cron_configuration_preserves_only_required_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "private/environment.json"
            with patch.object(dispatch, "CONFIG_PATH", path), \
                    patch.dict(dispatch.os.environ, {"UNRELATED_SECRET": "not-for-cron"}):
                dispatch.configure_cron()
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(saved), set(dispatch.CONFIG_KEYS))
            self.assertEqual(saved["GITHUB_TOKEN"], "test-secret")
            self.assertEqual(saved["GITHUB_REF"], "main")
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)

    def test_container_cron_times_match_workflow_decision_slots(self) -> None:
        slots = set()
        for line in (CRON_ROOT / "crontab").read_text().splitlines():
            if not line or line.startswith("#") or "=" in line:
                continue
            minute, hours, day, month, weekday, user, command = line.split(maxsplit=6)
            self.assertEqual((day, month, weekday), ("*", "*", "*"))
            self.assertEqual(user, "root")
            self.assertIn("/usr/bin/python3 /opt/oilprice-cron/dispatch.py --cron", command)
            for hour in hours.split(","):
                slots.add(f"{int(hour):02d}:{int(minute):02d}")
        self.assertEqual(slots, ADJUSTMENT_DAY_TIMES | CATCH_UP_TIMES)


if __name__ == "__main__":
    unittest.main()
