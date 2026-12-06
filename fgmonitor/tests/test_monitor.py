"""Unit tests for known-answer validation, persistence, and alert transitions."""

import io
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from monitor import Check, exact_response, run_check
from monitor_service import History, Monitor
from notifications import DesktopNotifier


WHEN = "2026-12-04T12:00:00.000+00:00"


class Response(io.BytesIO):
    def __init__(self, payload, headers=None):
        super().__init__(json.dumps(payload).encode())
        self.status = 200
        self.headers = headers or {}


def reading(passed, run_id="run-1"):
    return {
        "run_id": run_id,
        "name": "amount",
        "timestamp_utc": WHEN,
        "passed": passed,
        "http_status": 200 if passed else 502,
        "elapsed_ms": 100,
        "latency_limit_ms": 200,
        "qpc_student": None,
        "detail": "Known answer matched" if passed else "Service returned HTTP 502",
        "alert": None,
    }


class CheckTests(unittest.TestCase):
    def test_payload_and_latency(self):
        expected = {"reasons": [None, "amount over threshold"]}
        check = Check("amount", "http://localhost/check", "5600-1234-UK,5601-5678-DE",
                      exact_response(expected, "Known answer matched"), 200)
        with patch("monitor.urlopen", return_value=Response(expected)) as open_response, \
             patch("monitor.perf_counter", side_effect=[1.0, 1.1]):
            result = run_check(check)
        sent_body = json.loads(open_response.call_args.args[0].data)
        self.assertEqual(sent_body, {"items": check.items})
        self.assertTrue(result["passed"])
        self.assertEqual(result["elapsed_ms"], 100)

        with patch("monitor.urlopen", return_value=Response({"reasons": [None, None]})):
            self.assertFalse(run_check(check)["passed"])
        with patch("monitor.urlopen", return_value=Response(expected)), \
             patch("monitor.perf_counter", side_effect=[1.0, 1.3]):
            slow = run_check(check)
        self.assertFalse(slow["passed"])
        self.assertIn("latency limit", slow["detail"])

    def test_proxy_requires_evidence_header(self):
        check = Check("proxy", "http://localhost/screen", "1-1234-UK",
                      exact_response({"ok": True}, "Expected result"), 2500, via_proxy=True)
        with patch("monitor.urlopen", return_value=Response({"ok": True})):
            self.assertEqual(run_check(check)["detail"], "Missing X-QPC-Student header")
        with patch("monitor.urlopen", return_value=Response({"ok": True}, {"X-QPC-Student": "ci"})):
            self.assertEqual(run_check(check)["qpc_student"], "ci")


class HistoryTests(unittest.TestCase):
    def test_restart_filter_and_no_duplicate_rows(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            History(path).save([[reading(True)], [reading(False, "run-2")], [reading(True)]])
            reopened = History(path)
            self.assertEqual(len(reopened.recent(WHEN, WHEN)), 2)
            self.assertEqual(reopened.recent(None, "2026-12-03T12:00:00.000+00:00"), [])

    def test_storage_lock_buffers_failed_check_and_flushes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            history = History(path)
            history.save([[reading(True)]])
            notifier = Mock(status="Alerts enabled")
            monitor = Monitor([SimpleNamespace(name="amount")], history, 60, notifier)

            with closing(sqlite3.connect(path)) as locked:
                locked.execute("BEGIN EXCLUSIVE")
                with patch("monitor_service.run_check", return_value=reading(False)):
                    monitor.run_once()
                self.assertEqual(monitor.state["queued_runs"], 1)
                self.assertEqual(notifier.observe.call_args.args[0][0]["alert"],
                                 "Service returned HTTP 502")
                locked.rollback()

            with patch("monitor_service.run_check", return_value=reading(True)):
                monitor.run_once()
            self.assertEqual(monitor.state["queued_runs"], 0)
            stored = history.recent(None, None)
            self.assertEqual(len(stored), 3)
            self.assertTrue(any(row["alert"] == "Service returned HTTP 502" for row in stored))


class NotificationTests(unittest.TestCase):
    def test_notifies_once_per_failure_then_recovery(self):
        notifier = DesktopNotifier()
        notifier.enabled = True
        with patch.object(notifier, "send") as send:
            notifier.observe([reading(True)])
            notifier.observe([reading(False)])
            notifier.observe([reading(False)])
            notifier.observe([reading(True)])
        self.assertEqual([call.args[0] for call in send.call_args_list],
                         ["FraudGuard alert", "FraudGuard recovery"])


if __name__ == "__main__":
    unittest.main()
