"""Run the known-answer monitor on a local schedule and keep its history in SQLite."""

import argparse
import json
import os
import sqlite3
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from monitor import build_checks, run_check
from notifications import DesktopNotifier, NotificationError


PENDING_RUN_LIMIT = 50
HISTORY_LIMIT = 100
DASHBOARD = Path(__file__).with_name("dashboard.html")
SCHEMA = """
    CREATE TABLE IF NOT EXISTS readings (
        run_id TEXT NOT NULL,
        name TEXT NOT NULL,
        timestamp_utc TEXT NOT NULL,
        passed INTEGER NOT NULL,
        http_status INTEGER,
        elapsed_ms REAL NOT NULL,
        latency_limit_ms INTEGER NOT NULL,
        qpc_student TEXT,
        detail TEXT NOT NULL,
        alert TEXT,
        PRIMARY KEY (run_id, name)
    )
"""
SAVE_READING = """
    INSERT INTO readings (
        run_id, name, timestamp_utc, passed, http_status, elapsed_ms,
        latency_limit_ms, qpc_student, detail, alert
    ) VALUES (
        :run_id, :name, :timestamp_utc, :passed, :http_status, :elapsed_ms,
        :latency_limit_ms, :qpc_student, :detail, :alert
    )
    ON CONFLICT (run_id, name) DO NOTHING
"""


class History:
    def __init__(self, path):
        self.path = path

    def save(self, runs):
        with closing(sqlite3.connect(self.path, timeout=0.25)) as db, db:
            db.execute(SCHEMA)
            db.execute("CREATE INDEX IF NOT EXISTS readings_by_time ON readings(timestamp_utc)")
            for readings in runs:
                db.executemany(SAVE_READING, readings)

    def recent(self, start, end):
        query = """
            SELECT * FROM readings
            WHERE (? IS NULL OR timestamp_utc >= ?)
              AND (? IS NULL OR timestamp_utc <= ?)
            ORDER BY timestamp_utc DESC, run_id DESC, name
            LIMIT ?
        """
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.25)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(query, (start, start, end, end, HISTORY_LIMIT))]


class Monitor:
    def __init__(self, checks, history, interval, notifier):
        self.checks = checks
        self.history = history
        self.interval = interval
        self.notifier = notifier
        self.pending = deque(maxlen=PENDING_RUN_LIMIT)
        self.discarded = 0
        self.run_requested = Event()
        self.stopped = Event()
        self.state = {
            "interval_seconds": interval,
            "latest": [],
            "storage_error": None,
            "queued_runs": 0,
            "discarded_runs": 0,
            "notification_status": self.notifier.status,
        }

    def run_once(self):
        run_id = uuid4().hex
        readings = []
        for check in self.checks:
            reading = run_check(check)
            reading.update(run_id=run_id, qpc_student=reading.get("qpc_student"), alert=None)
            if not reading["passed"]:
                reading["alert"] = reading["detail"]
                print(f"ALERT {reading['timestamp_utc']} {check.name}: {reading['alert']}", flush=True)
            readings.append(reading)

        self.notifier.observe(readings)
        if len(self.pending) == PENDING_RUN_LIMIT:
            self.discarded += 1
        self.pending.append(readings)
        storage_error = None
        try:
            self.history.save(self.pending)
        except sqlite3.Error as error:
            storage_error = str(error)
            print(f"SQLite write failed: {error}. {len(self.pending)} runs queued.", flush=True)
        else:
            self.pending.clear()

        self.state = {
            "interval_seconds": self.interval,
            "latest": readings,
            "storage_error": storage_error,
            "queued_runs": len(self.pending),
            "discarded_runs": self.discarded,
            "notification_status": self.notifier.status,
        }
        passes = sum(reading["passed"] for reading in readings)
        print(f"{readings[0]['timestamp_utc']} {passes}/{len(readings)} checks passed", flush=True)

    def run_forever(self):
        while not self.stopped.is_set():
            self.run_requested.clear()
            self.run_once()
            self.run_requested.wait(self.interval)


def time_parameter(params, key):
    value = params.get(key, [""])[0]
    if not value:
        return None
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        raise ValueError("Include a time zone in history filter dates")
    return timestamp.astimezone(timezone.utc).isoformat(timespec="milliseconds")


class Handler(BaseHTTPRequestHandler):
    def send_data(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, body):
        self.send_data(status, json.dumps(body).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        request = urlsplit(self.path)
        monitor = self.server.monitor
        if request.path == "/":
            self.send_data(200, DASHBOARD.read_bytes(), "text/html; charset=utf-8")
        elif request.path == "/api/status":
            self.send_json(200, monitor.state)
        elif request.path == "/api/history":
            try:
                params = parse_qs(request.query)
                start = time_parameter(params, "from")
                end = time_parameter(params, "to")
                if start and end and start > end:
                    raise ValueError("Start time must be before end time")
                rows = monitor.history.recent(start, end)
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except sqlite3.Error:
                self.send_json(503, {"error": "Saved SQLite history is currently unavailable"})
            else:
                self.send_json(200, {"readings": rows})
        else:
            self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path != "/api/run":
            self.send_json(404, {"error": "Not found"})
        elif self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Expected application/json"})
        else:
            self.server.monitor.run_requested.set()
            self.send_json(202, {"queued": True})

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-alert", action="store_true", help="Show one test pop-up on Windows")
    args = parser.parse_args()
    try:
        notifier = DesktopNotifier()
        if args.test_alert:
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            notifier.send(
                "FraudGuard test alert",
                f"Your Windows desktop notification is working.\n{now}",
                level="warning",
                wait=True,
            )
            print("Windows test alert displayed.", flush=True)
            return
    except (ValueError, NotificationError) as error:
        parser.exit(1, f"{error}\n")

    try:
        path = Path(os.environ["FG_MONITOR_DB"]).expanduser().resolve()
        interval = int(os.environ.get("FG_MONITOR_INTERVAL", "60"))
        port = int(os.environ.get("FG_MONITOR_PORT", "18080"))
        if interval <= 0 or not 1 <= port <= 65535:
            raise ValueError("Use a positive interval and a valid port")
        monitor = Monitor(build_checks(), History(path), interval, notifier)
    except KeyError:
        raise SystemExit("Set FG_MONITOR_DB to the path where SQLite should store its history.")
    except ValueError as error:
        raise SystemExit(f"Invalid monitor configuration: {error}")

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.monitor = monitor
        print(f"Monitor: http://127.0.0.1:{port}", flush=True)
        print(f"SQLite: {path}", flush=True)
        worker = Thread(target=monitor.run_forever, daemon=True)
        worker.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            monitor.stopped.set()
            monitor.run_requested.set()
            if monitor.pending:
                print(f"{len(monitor.pending)} unsaved runs still in memory at shutdown.", flush=True)


if __name__ == "__main__":
    main()
