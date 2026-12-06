import json
import re
from http.client import HTTPException
from urllib.request import Request, urlopen

TRANSACTION_FORMAT = re.compile(r"0*[1-9][0-9]*-[0-9]{4}-[A-Z]{2}")


class CheckServiceError(Exception):
    """A check could not return a complete set of reasons."""


def get_check_reasons(name, url, payload, expected_count, timeout):
    try:
        request = Request(
            f"{url.rstrip('/')}/check",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=timeout) as response:
            data = json.load(response)

        reasons = data.get("reasons") if isinstance(data, dict) else None
        if (
            not isinstance(reasons, list)
            or len(reasons) != expected_count
            or any(
                reason is not None and (not isinstance(reason, str) or not reason.strip())
                for reason in reasons
            )
        ):
            raise ValueError("Expected one reason or null per transaction")
    except (OSError, HTTPException, ValueError) as error:
        raise CheckServiceError(name) from error

    return reasons


def screen_batch(items, checks, timeout):
    transactions = items.split(",") if items else []
    results = []
    valid_positions = []
    valid_transactions = []

    for position, transaction in enumerate(transactions):
        cleaned = transaction.strip()
        result = {"transaction": transaction, "decision": "OK"}
        if TRANSACTION_FORMAT.fullmatch(cleaned):
            valid_positions.append(position)
            valid_transactions.append(cleaned)
        else:
            result.update(decision="ERROR", reason="malformed transaction")
        results.append(result)

    flagged = 0
    if valid_transactions:
        #each service sees the same full valid batch so the two batch-wide rules can count correctly
        payload = json.dumps({"items": ",".join(valid_transactions)}).encode("utf-8")
        reasons_by_check = [
            get_check_reasons(name, url, payload, len(valid_transactions), timeout)
            for name, url in checks
        ]

        #use the original positions to put the results back around any malformed entries
        for position, reasons in zip(valid_positions, zip(*reasons_by_check), strict=True):
            matches = [reason for reason in reasons if reason is not None]
            if matches:
                results[position].update(decision="SUSPICIOUS", reason="; ".join(matches))
                flagged += 1

    return {"results": results, "total_checked": len(results), "flagged": flagged}
