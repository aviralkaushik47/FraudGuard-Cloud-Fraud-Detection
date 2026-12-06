# FraudGuard reverse proxy

Task B.1 starts with one proxy container listening on port 8080. The proxy selects and calls the configured backend for each exact request path. Its standard-library HTTP client sends the request and the proxy returns the backend status and body.

| Path | QPC destination |
|---|---|
| `/screen` | `http://fgscreeningservice:8070/screen` |
| `/tally` | `http://fgcountrytally:8071/tally` |
| `GET /routes` | Current paths, backend URLs and last known health |
| `GET /health` | Proxy readiness |

## Settings

| Environment variable | Default |
|---|---|
| `QPC_STUDENT` | Required. The proxy uses this for the `X-QPC-Student` response header. |
| `PORT` | 8080 |
| `ROUTES_FILE` | `routes.json` |
| `UPSTREAM_TIMEOUT_SECONDS` | 15 |
| `RELOAD_INTERVAL_SECONDS` | 2 |
| `HEALTH_INTERVAL_SECONDS` | 5 |
| `HEALTH_TIMEOUT_SECONDS` | 2 |

During a reload the proxy validates the whole file before applying it. If validation fails or the file is temporarily unavailable, requests continue using the last valid route table. Health probes run separately. A new route shows `unknown` until its first probe, then `up` or `down` with a UTC timestamp.

The proxy accepts GET and POST on configured paths and handles browser preflight requests. It passes through backend application errors such as a missing `items` field. If it cannot connect to the backend it returns JSON with HTTP 502. If the backend times out before sending headers it returns JSON with HTTP 504. Its request body limit is 1 MiB, matching Task A.


