"""Run the FraudGuard Task C known-answer checks once, with request timings."""

import argparse
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException
from time import perf_counter
from typing import Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from task_a_batch import make_batch, validate_screen


WORKED_EXAMPLE = (
    ("5000-1234-UK", "card total over limit"),
    ("6000-4567-DE", "amount over threshold; card on blocklist"),
    ("200-4567-US", "card on blocklist"),
    ("100-2222-FR", "card velocity"),
    ("150-2222-FR", "card velocity"),
    ("120-2222-DE", "card velocity"),
    ("5500-1234-UK", "card total over limit"),
    ("300-8888-UK", None),
)
EXPECTED_TALLY = {
    "counts": {"UK": 3, "DE": 2, "US": 1, "FR": 2},
    "amounts": {"UK": 10800, "DE": 6120, "US": 200, "FR": 250},
    "watch": {"country": "DE", "count": 2, "amount": 6120},
    "total_checked": 8,
}
DIRECT_RULES = (
    ("amount", 18071, "5600-1234-UK,5601-5678-DE",
     [None, "amount over threshold"], "5600 accepted and 5601 flagged"),
    ("blocklist", 18073, "100-3456-UK,100-1234-DE",
     ["card on blocklist", None], "listed card flagged and clean card accepted"),
    ("velocity", 18072, "100-1234-UK,100-1234-DE,100-2222-UK,100-2222-DE,100-2222-US",
     [None, None] + ["card velocity"] * 3, "two uses accepted and three uses flagged"),
    ("cardtotal", 18074, "4200-1234-UK,4200-1234-DE,4200-2222-UK,4201-2222-DE",
     [None, None] + ["card total over limit"] * 2, "total 8400 accepted and 8401 flagged"),
)
LARGE_COUNT = 20_000


@dataclass(frozen=True)
class Check:
    name: str
    url: str
    items: str
    verify: Callable[[dict], str]
    limit_ms: int
    timeout_s: int = 10
    via_proxy: bool = False


def endpoint(env_name, default, route):
    return os.environ.get(env_name, default).rstrip("/") + route


def exact_response(expected, success):
    def verify(payload):
        if payload != expected:
            raise ValueError("Response did not match the known answer")
        return success
    return verify


def build_checks():
    small_limit = int(os.environ.get("FG_SMALL_LIMIT_MS", "2500"))
    large_limit = int(os.environ.get("FG_LARGE_LIMIT_MS", "6000"))
    if small_limit <= 0 or large_limit <= 0:
        raise ValueError("Latency limits must be positive integers")

    checks = [
        Check(
            name,
            endpoint(f"FG_{name.upper()}_URL", f"http://127.0.0.1:{port}", "/check"),
            items,
            exact_response({"reasons": reasons}, detail),
            small_limit,
        )
        for name, port, items, reasons, detail in DIRECT_RULES
    ]

    worked_items = ",".join(transaction for transaction, _ in WORKED_EXAMPLE)
    worked_rows = [
        {"transaction": transaction, "decision": "SUSPICIOUS", "reason": reason}
        if reason else {"transaction": transaction, "decision": "OK"}
        for transaction, reason in WORKED_EXAMPLE
    ]
    verify_screen = exact_response(
        {"results": worked_rows, "total_checked": 8, "flagged": 7},
        "8 checked, 7 flagged, all decisions and reasons matched",
    )
    verify_tally = exact_response(EXPECTED_TALLY, "8 checked, DE count 2, DE amount 6120")
    proxy_screen = endpoint("FG_PROXY_URL", "http://proxy.40407952.qpc.qubcloud.uk", "/screen")
    proxy_tally = endpoint("FG_PROXY_URL", "http://proxy.40407952.qpc.qubcloud.uk", "/tally")
    large_items = make_batch(LARGE_COUNT)
    large_transactions = large_items.split(",")

    def verify_large(payload):
        if payload.get("total_checked") != LARGE_COUNT:
            raise ValueError("Expected 20000 checked")
        detail = validate_screen(payload, large_transactions)
        if detail != "OK":
            raise ValueError(detail)
        return "20000 checked, 18000 flagged, all decisions and reasons matched"

    checks.extend([
        Check("direct-screen", endpoint("FG_SCREEN_URL", "http://127.0.0.1:18070", "/screen"),
              worked_items, verify_screen, small_limit),
        Check("direct-tally", endpoint("FG_TALLY_URL", "http://127.0.0.1:18075", "/tally"),
              worked_items, verify_tally, small_limit),
        Check("proxy-screen", proxy_screen, worked_items, verify_screen, small_limit, via_proxy=True),
        Check("proxy-tally", proxy_tally, worked_items, verify_tally, small_limit, via_proxy=True),
        Check("proxy-large", proxy_screen, large_items, verify_large, large_limit, 20, via_proxy=True),
    ])
    return checks


def run_check(check):
    request = Request(
        check.url, data=json.dumps({"items": check.items}).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    result = {
        "name": check.name,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "passed": False,
        "http_status": None,
        "latency_limit_ms": check.limit_ms,
    }
    started = perf_counter()
    try:
        with urlopen(request, timeout=check.timeout_s) as response:
            result["http_status"] = response.status
            if check.via_proxy:
                result["qpc_student"] = response.headers.get("X-QPC-Student")
            raw = response.read()
    except HTTPError as error:
        result["http_status"] = error.code
        result["detail"] = f"Service returned HTTP {error.code}"
        if check.via_proxy:
            result["qpc_student"] = error.headers.get("X-QPC-Student")
        error.close()
    except (HTTPException, OSError) as error:
        result["detail"] = f"Could not complete the request: {error}"
    result["elapsed_ms"] = round((perf_counter() - started) * 1000, 1)

    if "detail" in result:
        return result
    if result["http_status"] != 200:
        result["detail"] = f"Expected HTTP 200, got {result['http_status']}"
        return result
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeError):
        result["detail"] = "Invalid JSON response"
        return result

    try:
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object")
        result["detail"] = check.verify(payload)
        if check.via_proxy and not result["qpc_student"]:
            raise ValueError("Missing X-QPC-Student header")
        if result["elapsed_ms"] > check.limit_ms:
            raise ValueError(f"Request exceeded the {check.limit_ms} ms latency limit")
        result["passed"] = True
    except (ValueError, AttributeError, TypeError) as error:
        result["detail"] = str(error)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    checks = build_checks()
    parser.add_argument("--only", choices=[check.name for check in checks])
    args = parser.parse_args()

    results = []
    for check in checks:
        if args.only is None or check.name == args.only:
            result = run_check(check)
            results.append(result)
            print(json.dumps(result), flush=True)
    passed = sum(result["passed"] for result in results)
    print(f"{passed}/{len(results)} checks passed")
    return int(passed != len(results))


if __name__ == "__main__":
    raise SystemExit(main())
