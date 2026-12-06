import json
from io import BytesIO
from urllib.error import URLError

import pytest

from screening import CheckServiceError, screen_batch

CHECKS = (
    ("amount", "http://amount.local"),
    ("blocklist", "http://blocklist.local"),
    ("velocity", "http://velocity.local"),
    ("card total", "http://cardtotal.local"),
)


def test_filters_then_merges_in_check_order(monkeypatch):
    responses = {
        "http://amount.local/check": ["amount over threshold", None],
        "http://blocklist.local/check": ["card on blocklist", None],
        "http://velocity.local/check": ["card velocity", None],
        "http://cardtotal.local/check": ["card total over limit", None],
    }
    calls = []

    def reply(request, timeout):
        calls.append(request.full_url)
        assert request.get_method() == "POST"
        assert request.get_header("Content-type") == "application/json"
        assert json.loads(request.data) == {"items": "6000-4567-DE,10-0000-UK"}
        assert timeout == 3
        return BytesIO(json.dumps({"reasons": responses[request.full_url]}).encode())

    monkeypatch.setattr("screening.urlopen", reply)

    result = screen_batch("6000-4567-DE,500-12-UK, 10-0000-UK", CHECKS, 3)

    assert calls == list(responses)
    assert result == {
        "results": [
            {
                "transaction": "6000-4567-DE", "decision": "SUSPICIOUS",
                "reason": "amount over threshold; card on blocklist; card velocity; card total over limit",
            },
            {"transaction": "500-12-UK", "decision": "ERROR", "reason": "malformed transaction"},
            {"transaction": " 10-0000-UK", "decision": "OK"},
        ],
        "total_checked": 3,
        "flagged": 1,
    }


def test_empty_batch_skips_every_check(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("An empty batch should not call a check")

    monkeypatch.setattr("screening.urlopen", unexpected_request)
    assert screen_batch("", CHECKS, 3) == {"results": [], "total_checked": 0, "flagged": 0}


def test_all_malformed_batch_skips_every_check(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("A malformed transaction should not reach a check")

    monkeypatch.setattr("screening.urlopen", unexpected_request)
    items = "500-1234,abc-1234-UK,0-1234-UK,12.5-1234-UK,500-1234-uk,500-12-UK,,500-1234-GB-X"
    expected = [
        {"transaction": transaction, "decision": "ERROR", "reason": "malformed transaction"}
        for transaction in items.split(",")
    ]

    assert screen_batch(items, CHECKS, 3) == {"results": expected, "total_checked": 8, "flagged": 0}


@pytest.mark.parametrize("body", [
    b"not JSON",
    b'{"reasons":[]}',
    b'{"reasons":[42]}',
    b'{"reasons":[""]}',
])
def test_invalid_check_response_fails_the_batch(monkeypatch, body):
    monkeypatch.setattr("screening.urlopen", lambda *args, **kwargs: BytesIO(body))
    with pytest.raises(CheckServiceError, match="amount"):
        screen_batch("100-1234-UK", CHECKS, 3)


def test_unreachable_later_check_fails_the_batch(monkeypatch):
    def reply(request, timeout):
        if request.full_url == "http://amount.local/check":
            return BytesIO(b'{"reasons":[null]}')
        raise URLError("connection refused")

    monkeypatch.setattr("screening.urlopen", reply)
    with pytest.raises(CheckServiceError, match="blocklist"):
        screen_batch("100-1234-UK", CHECKS, 3)
