import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


#use the local service by default. A different URL can be passed on the command line
BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8072"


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
        #read error responses too so the missing-items test can check the JSON body
        with error:
            return error.code, json.load(error)


def main():
    #give the container a moment to start accepting requests before checking batches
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

    #check both sides of the limit, then verify the response for missing input
    status, body = post_check({"items": "100-2222-UK,150-2222-DE"})
    assert status == 200 and body == {"reasons": [None, None]}, (status, body)

    status, body = post_check({"items": "100-2222-UK,90-8888-UK,150-2222-DE,120-2222-FR"})
    reasons = ["card velocity", None, "card velocity", "card velocity"]
    assert status == 200 and body == {"reasons": reasons}, (status, body)

    status, body = post_check({})
    assert status == 400 and body.get("error"), (status, body)
    print("Velocity HTTP tests passed")


if __name__ == "__main__":
    main()
