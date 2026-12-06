# QUBCloud FraudGuard screening coordinator

The coordinator sends each valid batch to Amount, Blocklist, Velocity and Card Total, then combines their reasons in that order. It keeps the original transaction order and returns `results`, `total_checked` and `flagged` for the frontend.

## Endpoints

- Send `POST /screen` with `Content-Type: application/json` and a body such as `{"items":"6000-4567-DE,200-1234-UK"}`. The body limit is 1 MiB.
- `GET /screen?items=6000-4567-DE,200-1234-UK` is still available for short batches. Both request methods also work at `/`.
- `GET /health` returns `{"status":"ok"}`.
- Missing `items` returns HTTP 400 with a JSON error. Malformed entries return `ERROR` with reason `malformed transaction` and are excluded from the batch sent to the checks.
- A network error, timeout or invalid reply from a check returns HTTP 502 for the batch.

## Configuration

| Environment variable | Default |
|---|---|
| `PORT` | `8070` |
| `AMOUNT_URL` | `http://fgamount:8071` |
| `BLOCKLIST_URL` | `http://fgblocklist:8073` |
| `VELOCITY_URL` | `http://fgvelocity:8072` |
| `CARD_TOTAL_URL` | `http://fgcardtotal:8074` |
| `CHECK_TIMEOUT_SECONDS` | `3` |

The default URLs are for Services in the coordinator's Kubernetes namespace. Set the base URLs when running against other addresses. The coordinator appends `/check` to each URL. Each check service owns its rule settings.

## Tests

```bash
python -m pip install -r requirements.txt
python -m pytest -q
```

The GitLab pipeline also builds and starts the coordinator container. Its HTTP test uses controlled replies for the four checks and covers a merged decision, malformed and missing input, a 20,000-transaction POST, and a failed check.
