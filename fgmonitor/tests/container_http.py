"""Exercise the running monitor image over HTTP with synthetic loopback services."""

import json
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen


RULES = ("amount", "blocklist", "velocity", "cardtotal")
BLOCKLIST = {"3456", "4567", "5678", "6789"}
MONITOR = "http://127.0.0.1:18080"
FIXTURE_HEADER = "ci-fixture"


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        items = request["items"].split(",")
        rows = [(int(a), card, country) for a, card, country in (item.split("-") for item in items)]
        counts = Counter(card for _, card, _ in rows)
        totals = Counter()
        country_counts = Counter()
        country_amounts = Counter()
        for amount, card, country in rows:
            totals[card] += amount
            country_counts[country] += 1
            country_amounts[country] += amount

        reasons = [
            (
                "amount over threshold" if amount > 5600 else None,
                "card on blocklist" if card in BLOCKLIST else None,
                "card velocity" if counts[card] > 2 else None,
                "card total over limit" if totals[card] > 8400 else None,
            )
            for amount, card, _ in rows
        ]
        target, endpoint = self.path.strip("/").split("/")
        if endpoint == "check":
            result = {"reasons": [row[RULES.index(target)] for row in reasons]}
        elif endpoint == "screen":
            results = []
            for item, matches in zip(items, reasons):
                flagged = [reason for reason in matches if reason]
                row = {"transaction": item, "decision": "OK"}
                if flagged:
                    row.update(decision="SUSPICIOUS", reason="; ".join(flagged))
                results.append(row)
            result = {
                "results": results, "total_checked": len(items),
                "flagged": sum(row["decision"] == "SUSPICIOUS" for row in results),
            }
        elif endpoint == "tally":
            result = {
                "counts": country_counts, "amounts": country_amounts, "total_checked": len(items),
                "watch": {"country": "DE", "count": country_counts["DE"], "amount": country_amounts["DE"]},
            }
        else:
            self.send_error(404)
            return

        body = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if target == "proxy":
            self.send_header("X-QPC-Student", FIXTURE_HEADER)
        self.end_headers()
        self.wfile.write(body)


def get_json(path):
    with urlopen(MONITOR + path, timeout=2) as response:
        return json.load(response)


def wait_for(description, probe, predicate):
    deadline = monotonic() + 45
    last = None
    while monotonic() < deadline:
        try:
            last = probe()
            if predicate(last):
                return last
        except OSError as error:
            last = error
        sleep(0.1)
    raise AssertionError(f"{description}: {last}")


def main():
    with ThreadingHTTPServer(("127.0.0.1", 19080), Fixture) as fixture:
        worker = Thread(target=fixture.serve_forever, daemon=True)
        worker.start()
        try:
            wait_for("Dashboard HTTP 200", lambda: get_json("/api/status"), lambda state: "latest" in state)
            with urlopen(MONITOR, timeout=2) as response:
                assert response.status == 200 and b"Saved SQLite history" in response.read()

            request = Request(MONITOR + "/api/run", method="POST",
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=2) as response:
                assert response.status == 202

            readings = wait_for(
                "All nine checks should pass",
                lambda: get_json("/api/status")["latest"],
                lambda readings: len(readings) == 9 and all(row["passed"] for row in readings),
            )
            large = next(row for row in readings if row["name"] == "proxy-large")
            assert large["qpc_student"] == FIXTURE_HEADER
            assert "20000 checked, 18000 flagged" in large["detail"]

            query = urlencode({"from": readings[0]["timestamp_utc"], "to": readings[-1]["timestamp_utc"]})
            history = get_json("/api/history?" + query)["readings"]
            saved = {row["name"] for row in history if row["run_id"] == large["run_id"]}
            assert saved == {row["name"] for row in readings}, history
            print("HTTP test passed: dashboard, manual run, all nine checks and saved SQLite history.")
        finally:
            fixture.shutdown()
            worker.join(timeout=5)


if __name__ == "__main__":
    main()
