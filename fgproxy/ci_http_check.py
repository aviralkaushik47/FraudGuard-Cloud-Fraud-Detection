"""Use a small fixture backend to check HTTP forwarding through the built proxy."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class Fixture(BaseHTTPRequestHandler):
    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"status": "ok"})
        else:
            self.send_json(200, {"path": self.path})

    def do_POST(self):
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Expected JSON"})
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "items" not in body:
            self.send_json(400, {"error": "Missing items"})
            return
        self.send_json(200, {"path": self.path, "items": body["items"]})


def request(path, status, payload=None, method="GET"):
    base = os.environ.get("PROXY_URL", "http://proxy:8080")
    data = None if payload is None else json.dumps(payload).encode()
    headers = {} if data is None else {"Content-Type": "application/json"}
    req = Request(base + path, data=data, headers=headers, method=method)
    try:
        response = urlopen(req, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == status, (path, response.status, status)
        assert response.headers["X-QPC-Student"] == "12345678", path
        body = response.read()
        return json.loads(body) if body else None


def test_proxy():
    for attempt in range(30):
        try:
            assert request("/health", 200) == {"status": "ok"}
            routes = request("/routes", 200)["routes"]
            if {route["path"]: route["health"] for route in routes} == {
                "/screen": "up", "/tally": "up"
            }:
                break
        except (OSError, URLError):
            pass
        time.sleep(0.5)
    else:
        raise AssertionError("Proxy and both backend routes did not become healthy")

    items = "5000-1234-UK,120-2222-DE"
    for path in ("/screen", "/tally"):
        assert request(path, 200, {"items": items}, "POST") == {"path": path, "items": items}
        assert request(path, 400, {}, "POST") == {"error": "Missing items"}
        request(path, 204, method="OPTIONS")
    assert request("/tally?items=5000-1234-UK", 200) == {"path": "/tally?items=5000-1234-UK"}
    request("/unconfigured", 404)
    print("Proxy HTTP checks passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        ThreadingHTTPServer(
            ("0.0.0.0", int(os.environ.get("FIXTURE_PORT", "8090"))), Fixture
        ).serve_forever()
    else:
        test_proxy()
