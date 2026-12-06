# FraudGuard Card Total

This C# service adds up each card's transaction amounts in one batch. With `CARD_TOTAL_LIMIT=8400`, a total of `8400` passes. A total of `8401` flags every transaction for that card with `card total over limit`.

- `GET /health` checks that the service is running.
- `POST /check` accepts a JSON `items` string of comma-separated transactions and returns a `reasons` array in the same order. A `null` entry means the transaction passed this check.

## Run with Docker Desktop

From the repository folder, build and start the container.

```bash
docker build -t fgcardtotal:local .
docker run --rm --name fgcardtotal-local -e CARD_TOTAL_LIMIT=8400 -p 127.0.0.1:18074:8074 fgcardtotal:local
```

In a second terminal in the same folder, run the HTTP tests.

```bash
python ci_http_check.py http://127.0.0.1:18074
```

GitLab CI runs the C# unit tests and the container HTTP tests. A passing pipeline on the default branch publishes the image. Use port `8074` and set `CARD_TOTAL_LIMIT=8400` in Rancher.
