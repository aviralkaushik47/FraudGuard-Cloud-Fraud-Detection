import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


#the first argument lets local testing use a different published port
BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8074"


def post_check(payload):
    request = Request(
        f"{BASE_URL}/check",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=3) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        with error:
            return error.code, json.load(error)


def main():
    #give the service time to start before sending the first batch
    deadline = time.monotonic() + 20
    while True:
        try:
            with urlopen(f"{BASE_URL}/health", timeout=2) as response:
                assert response.status == 200, response.status
                assert json.load(response) == {"status": "ok"}
            break
        except (URLError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.5)

    status, body = post_check({"items": "4200-1234-UK,4199-1234-DE"})
    assert status == 200 and body == {"reasons": [None, None]}, (status, body)

    status, body = post_check({"items": "4200-1234-UK,4200-1234-DE"})
    assert status == 200 and body == {"reasons": [None, None]}, (status, body)

    #the same card is now one unit over the limit. Both of its transactions should be flagged
    status, body = post_check({"items": "4200-1234-UK,90-8888-FR,4201-1234-DE"})
    reasons = ["card total over limit", None, "card total over limit"]
    assert status == 200 and body == {"reasons": reasons}, (status, body)

    status, body = post_check({})
    assert status == 400 and body.get("error"), (status, body)
    print("Card Total HTTP tests passed")


if __name__ == "__main__":
    main()
