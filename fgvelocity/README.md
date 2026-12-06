# FraudGuard Velocity

C++17 service that checks how often a card appears in one batch. With `VELOCITY_LIMIT=2`, three or more appearances flag every transaction for that card with `card velocity`.

## API

- `GET /health` checks that the service is running.
- `POST /check` accepts a comma-separated `items` string in JSON and returns one reason per transaction. `null` means the transaction passed this check. Missing `items` returns HTTP `400`.

## Run with Docker Desktop

Run these commands from the repository folder.

```powershell
docker build -t fgvelocity:local .
docker run --rm --name fgvelocity -e VELOCITY_LIMIT=2 -p 127.0.0.1:8072:8072 fgvelocity:local
```

Run the HTTP tests in a second terminal in the same folder.

```powershell
python .\ci_http_check.py
```

GitLab CI runs the unit and HTTP tests. A passing pipeline on the default branch publishes the image for Rancher. Set `VELOCITY_LIMIT=2` and use port `8072` when deploying it.
