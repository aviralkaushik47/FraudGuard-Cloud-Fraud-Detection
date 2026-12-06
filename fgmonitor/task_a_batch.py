"""Generate repeatable test batches and time their requests using standard Python."""

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SIZES = (1000, 5000, 20000)
FIELDS = (
    "method", "route", "transactions", "request_bytes", "http_status",
    "elapsed_ms", "server", "total_checked", "flagged", "result",
)

# Each group has nine repeat-card entries and one clean card unique to the group.
REPEATED = (
    "3000-1234-DE", "3000-1234-US", "3000-1234-DE",
    "6000-4567-DE", "2500-4567-FR", "200-4567-UK",
    "5000-2222-FR", "3500-2222-UK", "100-2222-DE",
)


def make_batch(size):
    return ",".join(
        transaction
        for group in range(size // 10)
        for transaction in (*REPEATED, f"100-{7000 + group:04d}-UK")
    )


def validate_screen(data, transactions):
    results = data.get("results")
    if not isinstance(results, list) or len(results) != len(transactions):
        return "Unexpected number of screening results"

    repeated_reasons = (
        ["card velocity; card total over limit"] * 3
        + ["amount over threshold; card on blocklist; card velocity; card total over limit"]
        + ["card on blocklist; card velocity; card total over limit"] * 2
        + ["card velocity; card total over limit"] * 3
    )
    flagged = len(transactions) * 9 // 10
    if data.get("flagged") != flagged:
        return f"Expected {flagged} flagged"

    for index, (transaction, result) in enumerate(zip(transactions, results)):
        bucket = index % 10
        reason = repeated_reasons[bucket] if bucket < 9 else None
        decision = "SUSPICIOUS" if reason else "OK"
        if (result.get("transaction"), result.get("decision"), result.get("reason")) != (transaction, decision, reason):
            return f"Unexpected result for transaction {index + 1}"
    return "OK"


def validate_tally(data, transactions):
    counts = Counter()
    amounts = Counter()
    for transaction in transactions:
        amount, _, country = transaction.split("-")
        counts[country] += 1
        amounts[country] += int(amount)

    watch = {"country": "DE", "count": counts["DE"], "amount": amounts["DE"]}
    if (data.get("counts"), data.get("amounts"), data.get("watch")) != (counts, amounts, watch):
        return "Unexpected country counts, amounts or DE watch summary"
    return "OK"


def response_detail(raw):
    text = raw.decode(errors="replace")
    try:
        decoded = json.loads(text)
        if isinstance(decoded, dict) and "error" in decoded:
            return str(decoded["error"])[:200]
    except json.JSONDecodeError:
        pass
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
    return " ".join((title.group(1) if title else text).split())[:200]


def measure(method, base_url, route, size):
    items = make_batch(size)
    path = "/" + route
    headers = {}
    body = None
    if method == "GET":
        path += "?" + urlencode({"items": items})
        payload_bytes = len(path.encode())
    else:
        body = json.dumps({"items": items}, separators=(",", ":")).encode()
        payload_bytes = len(body)
        headers["Content-Type"] = "application/json"

    request = Request(base_url.rstrip("/") + path, data=body, headers=headers, method=method)
    row = {
        "method": method, "route": path.split("?", 1)[0], "transactions": size,
        "request_bytes": payload_bytes, "http_status": "", "server": "",
        "total_checked": "", "flagged": "",
    }
    started = perf_counter()
    try:
        try:
            response = urlopen(request, timeout=45)
        except HTTPError as error:
            response = error
        with response:
            row["http_status"] = response.status
            row["server"] = response.headers.get("Server", "")
            raw = response.read()
    except (URLError, TimeoutError, OSError) as error:
        row["result"] = str(error)[:200]
    row["elapsed_ms"] = round((perf_counter() - started) * 1000, 1)

    if row["http_status"] == 200 and "result" not in row:
        try:
            data = json.loads(raw)
            row["total_checked"] = data.get("total_checked", "")
            row["flagged"] = data.get("flagged", "")
            if row["total_checked"] != size:
                row["result"] = f"Expected total_checked={size}"
            else:
                validate = validate_screen if route == "screen" else validate_tally
                row["result"] = validate(data, items.split(","))
        except (ValueError, AttributeError, TypeError) as error:
            row["result"] = f"Unexpected response: {error}"[:200]
    elif "result" not in row:
        row["result"] = response_detail(raw) or "Empty error response"
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("generate", "get", "post"))
    parser.add_argument("--base-url", help="Deployment URL without /screen or /tally")
    parser.add_argument("--route", choices=("screen", "tally", "both"), default="screen")
    parser.add_argument("--small", action="store_true", help="Include a 10-transaction control run")
    parser.add_argument("--csv", type=Path, help="Save measurements to a CSV file")
    args = parser.parse_args()

    sizes = (10, *SIZES) if args.small else SIZES
    if args.mode == "generate":
        folder = Path("batches")
        folder.mkdir(exist_ok=True)
        for size in sizes:
            path = folder / f"batch-{size}.txt"
            path.write_text(make_batch(size), encoding="ascii")
            print(path)
        return 0

    if not args.base_url:
        parser.error("--base-url is required for get and post")

    routes = ("screen", "tally") if args.route == "both" else (args.route,)
    measurements = []
    for route in routes:
        for size in sizes:
            row = measure(args.mode.upper(), args.base_url, route, size)
            measurements.append(row)
            status = row["http_status"] or "NO RESPONSE"
            print(
                f'{row["method"]} {row["route"]} {size:,} items | {row["request_bytes"]:,} bytes | '
                f'{status} | {row["elapsed_ms"]:.1f} ms | {row["server"] or "-"} | {row["result"]}',
                flush=True,
            )

    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(measurements)
        print(f"Saved {args.csv}")
    return int(args.mode == "post" and any(row["result"] != "OK" for row in measurements))


if __name__ == "__main__":
    raise SystemExit(main())
