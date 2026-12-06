"""Exercise the running coordinator over HTTP using predictable check replies."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

COORDINATOR = "http://127.0.0.1:8070"
VALID_ITEMS = "6000-4567-DE,3000-4567-UK,100-4567-FR,100-8888-UK"
ITEMS = "6000-4567-DE,9000-12-US,3000-4567-UK,100-4567-FR,100-8888-UK"
LARGE_ITEM = "6000-4567-DE"
LARGE_COUNT = 20000
LARGE_ITEMS = ",".join([LARGE_ITEM] * LARGE_COUNT)
REASONS = {
    "/amount/check": ["amount over threshold", None, None, None],
    "/blocklist/check": ["card on blocklist"] * 3 + [None],
    "/velocity/check": ["card velocity"] * 3 + [None],
    "/cardtotal/check": ["card total over limit"] * 3 + [None],
}


class CheckFixture(BaseHTTPRequestHandler):
    reject_card_total = False

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path not in REASONS or body not in ({"items": VALID_ITEMS}, {"items": LARGE_ITEMS}):
            self.send_error(400, "Expected the entire valid batch")
            return
        if self.path == "/cardtotal/check" and self.reject_card_total:
            self.send_error(503, "Simulated check failure")
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        reasons = REASONS[self.path]
        if body["items"] == LARGE_ITEMS:
            reasons = [reasons[0]] * LARGE_COUNT
        self.wfile.write(json.dumps({"reasons": reasons}).encode())


def request_json(path, payload=None):
    req = Request(COORDINATOR + path)
    if payload is not None:
        req = Request(req.full_url, data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    try:
        response = urlopen(req, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def wait_until_ready():
    deadline = monotonic() + 20
    while monotonic() < deadline:
        try:
            if request_json("/health") == (200, {"status": "ok"}):
                return
        except (URLError, TimeoutError):
            pass
        sleep(0.25)
    raise RuntimeError("The coordinator did not respond to /health")


def main():
    with ThreadingHTTPServer(("127.0.0.1", 18075), CheckFixture) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            wait_until_ready()
            assert request_json("/screen") == (400, {"error": "Missing required query parameter 'items'."})
            assert request_json("/screen", {}) == (400, {"error": "Missing required JSON field 'items'."})
            assert request_json("/screen", {"items": []}) == (400, {"error": "JSON field 'items' must be a string."})
            assert request_json("/?items=") == (200, {"results": [], "total_checked": 0, "flagged": 0})
            assert request_json("/screen", {"items": "0" * (1024 * 1024)}) == (
                413, {"error": "Request body exceeds 1 MiB."}
            )

            path = "/screen?" + urlencode({"items": ITEMS})
            status, result = request_json("/screen", {"items": ITEMS})
            assert status == 200, result
            assert result["total_checked"] == 5 and result["flagged"] == 3
            batch_reason = "card on blocklist; card velocity; card total over limit"
            assert result["results"] == [
                {"transaction": "6000-4567-DE", "decision": "SUSPICIOUS",
                 "reason": "amount over threshold; " + batch_reason},
                {"transaction": "9000-12-US", "decision": "ERROR", "reason": "malformed transaction"},
                {"transaction": "3000-4567-UK", "decision": "SUSPICIOUS", "reason": batch_reason},
                {"transaction": "100-4567-FR", "decision": "SUSPICIOUS", "reason": batch_reason},
                {"transaction": "100-8888-UK", "decision": "OK"},
            ]
            assert request_json(path) == (status, result)
            assert request_json("/", {"items": ITEMS}) == (status, result)

            large_status, large_result = request_json("/screen", {"items": LARGE_ITEMS})
            assert large_status == 200, large_result
            assert large_result["total_checked"] == large_result["flagged"] == LARGE_COUNT
            assert large_result["results"] == [{
                "transaction": LARGE_ITEM,
                "decision": "SUSPICIOUS",
                "reason": "amount over threshold; " + batch_reason,
            }] * LARGE_COUNT

            CheckFixture.reject_card_total = True
            assert request_json("/screen", {"items": ITEMS}) == (
                502, {"error": "Screening unavailable because the card total check failed."}
            )
            print("Coordinator HTTP tests passed")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    main()
