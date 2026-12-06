# FraudGuard — Cloud-Native Fraud Detection

**A polyglot, containerised transaction screening system with resilient API routing, automated testing and operational monitoring.**

![Go](https://img.shields.io/badge/Go-00ADD8?logo=go&logoColor=white)
![Java](https://img.shields.io/badge/Java-21-ED8B00)
![C++](https://img.shields.io/badge/C%2B%2B-17-00599C?logo=cplusplus&logoColor=white)
![C%23](https://img.shields.io/badge/C%23-.NET%2010-512BD4?logo=dotnet&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-339933?logo=nodedotjs&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?logo=kubernetes&logoColor=white)

## Overview

FraudGuard is a distributed, rule-based application developed as part of my university cloud computing project. It screens batches of synthetic transactions, identifies potentially suspicious activity and produces country-level transaction summaries.

The application separates each fraud rule into an independently containerised microservice. A Python screening coordinator combines rule outcomes, a Go reverse proxy routes requests, and a web frontend displays screening decisions and country statistics. A separate monitoring service validates the system against known answers and records operational history.

This repository brings the nine services together in a single portfolio project. The original development workflow used individual GitLab repositories, automated CI pipelines, Docker images and Kubernetes deployments managed through Rancher.

## Architecture

```mermaid
flowchart TD
    U[Browser frontend] -->|Primary| P[Go primary proxy]
    U -.->|Failover| B[Go backup proxy]
    P --> S[Python screening coordinator]
    B --> S
    P --> T[Node.js country tally]
    B --> T
    S --> A[Go amount check]
    S --> L[Java blocklist check]
    S --> V[C++ velocity check]
    S --> C[C# card total check]
    M[Python monitoring service] -.->|Known-answer checks| P
    M -.->|Direct checks| S
    M -.->|Direct tally check| T
    M --> H[(SQLite history)]
```

The coordinator executes the four screening checks sequentially, then combines their reasons in a consistent order while preserving the original transaction order. The monitoring service also tests each rule service directly.

## Services and technologies

| Service | Technology | Responsibility | Container port |
| --- | --- | --- | --- |
| [fgfrontend](./fgfrontend/) | HTML, CSS, JavaScript, Node.js | Transaction input, screening results, country statistics and proxy failover | 8080 |
| [fgscreeningservice](./fgscreeningservice/) | Python, Flask | Validates transaction batches, coordinates the four checks and merges decisions | 8070 |
| [fgamount](./fgamount/) | Go | Flags transactions above the configured amount threshold | 8071 |
| [fgblocklist](./fgblocklist/) | Java 21, Maven | Flags card identifiers on the configured blocklist | 8073 |
| [fgvelocity](./fgvelocity/) | C++17 | Detects excessive card usage within a batch | 8072 |
| [fgcardtotal](./fgcardtotal/) | C#, ASP.NET Core | Detects excessive cumulative transaction amounts per card | 8074 |
| [fgcountrytally](./fgcountrytally/) | Node.js, Express | Aggregates transaction counts and total amounts by country | 8071 |
| [fgproxy](./fgproxy/) | Go | Reverse proxy, dynamic routes, backend health checks and concurrency isolation | 8080 |
| [fgmonitor](./fgmonitor/) | Python, SQLite | Known-answer checks, latency monitoring, history, dashboard and alerts | 18080 (local) |

Shared container ports do not conflict because each container has its own network namespace.

## Fraud screening rules

The rules are configurable through environment variables. The following settings reproduce the known-answer test configuration.

| Rule | Example setting | Behaviour |
| --- | --- | --- |
| Amount | `THRESHOLD=5600` | Flags amounts greater than 5,600 |
| Blocklist | `BLOCKLIST=3456,4567` | Flags transactions involving listed synthetic card identifiers |
| Velocity | `VELOCITY_LIMIT=2` | Flags all transactions for a card appearing more than twice in the same batch |
| Card total | `CARD_TOTAL_LIMIT=8400` | Flags all transactions for a card whose batch total exceeds 8,400 |

A transaction may trigger multiple checks. The coordinator returns the decision (`OK`, `SUSPICIOUS` or `ERROR`) and associated reasons where applicable. These are deterministic rules, not a machine-learning classification model.

The country tally service independently aggregates valid transactions and reports counts, amounts and a configurable watch-country summary (default: `DE`).

## API

| Method | Endpoint | Description |
| --- | --- | --- |
| POST | `/screen` | Screen a batch of transactions |
| POST | `/tally` | Aggregate transactions by country |
| POST | `/check` | Execute an individual fraud rule on its corresponding service |
| GET | `/health` | Check service availability |
| GET | `/routes` | Inspect the proxy's active routes and backend health |

The transaction format is `amount-card-country`. Multiple transactions are supplied as a comma-separated string under the JSON `items` field. Card identifiers are synthetic four-digit values, not real payment-card numbers.

Example screening request (using the local setup below):

```bash
curl -sS -X POST http://localhost:18090/screen \
  -H 'Content-Type: application/json' \
  -d '{"items":"6000-4567-DE,200-1234-UK"}'
```

Expected response with the example rule configuration:

```json
{
  "results": [
    {
      "transaction": "6000-4567-DE",
      "decision": "SUSPICIOUS",
      "reason": "amount over threshold; card on blocklist"
    },
    {
      "transaction": "200-1234-UK",
      "decision": "OK"
    }
  ],
  "total_checked": 2,
  "flagged": 1
}
```

## Resilience and availability

- **Primary and backup proxies:** the frontend attempts the primary proxy first and can use the backup when the primary is unavailable or returns eligible server errors.
- **Dynamic routing:** routes can be reloaded without restarting the proxy; invalid updates leave the last valid configuration active.
- **Health probes:** the proxy records backend availability separately from normal request handling.
- **Bulkhead isolation:** per-backend concurrency limits restrict the impact of an overloaded service on other routes.
- **Controlled overload:** a saturated backend receives an HTTP 503 response with a `Retry-After` header; the frontend respects this back-off rather than immediately retrying through the backup.
- **Timeout and error handling:** bounded upstream requests and structured gateway errors prevent indefinite waiting and make failures easier to diagnose.

## Local development

### Prerequisites

- Docker Desktop or Docker Engine with Linux container support
- Git Bash (Windows) or a Bash-compatible terminal
- Python 3 for batch testing and the local monitoring dashboard
- A modern web browser

The commands below are a suggested local integration setup based on the service Dockerfiles and configuration in this repository. The university-specific deployment endpoints are not required.

### 1. Configure the frontend

Set `fgfrontend/public/config.json` to the following local configuration **before** building the frontend image:

```json
{
  "proxyUrls": [
    "http://localhost:18090",
    "http://localhost:18091"
  ],
  "requestTimeoutMs": 20000
}
```

Keep the proxy routes in `fgproxy/routes.json` pointing to the internal Docker service names `fgscreeningservice:8070` and `fgcountrytally:8071`, with the corresponding screening, tally and health paths.

### 2. Build the application images

From the root of the repository, run:

```bash
docker network create fraudguard-net

for service in fgamount fgblocklist fgvelocity fgcardtotal fgcountrytally fgscreeningservice fgproxy fgfrontend; do
  docker build -t "$service:local" "./$service" || break
done
```

### 3. Start the microservices

```bash
docker run -d --name fgamount --network fraudguard-net \
  -p 127.0.0.1:18071:8071 -e THRESHOLD=5600 fgamount:local

docker run -d --name fgblocklist --network fraudguard-net \
  -p 127.0.0.1:18073:8073 -e BLOCKLIST=3456,4567 fgblocklist:local

docker run -d --name fgvelocity --network fraudguard-net \
  -p 127.0.0.1:18072:8072 -e VELOCITY_LIMIT=2 fgvelocity:local

docker run -d --name fgcardtotal --network fraudguard-net \
  -p 127.0.0.1:18074:8074 -e CARD_TOTAL_LIMIT=8400 fgcardtotal:local

docker run -d --name fgcountrytally --network fraudguard-net \
  -p 127.0.0.1:18075:8071 -e WATCH_COUNTRY=DE fgcountrytally:local

docker run -d --name fgscreeningservice --network fraudguard-net \
  -p 127.0.0.1:18070:8070 fgscreeningservice:local
```

### 4. Start both proxies and the frontend

```bash
docker run -d --name fgproxy-primary --network fraudguard-net \
  -p 127.0.0.1:18090:8080 -e QPC_STUDENT=portfolio-demo fgproxy:local

docker run -d --name fgproxy-backup --network fraudguard-net \
  -p 127.0.0.1:18091:8080 -e QPC_STUDENT=portfolio-demo fgproxy:local

docker run -d --name fgfrontend --network fraudguard-net \
  -p 127.0.0.1:8080:8080 fgfrontend:local
```

The proxy's legacy `QPC_STUDENT` setting is required by the implementation; the placeholder above is sufficient for a local portfolio demonstration.

Open **http://localhost:8080** to use the frontend. Inspect **http://localhost:18090/routes** to see the proxy route table.

### 5. Run the monitor locally

Open another Git Bash terminal in the repository root:

```bash
cd fgmonitor
export FG_PROXY_URL=http://127.0.0.1:18090
export FG_MONITOR_DB=./monitor.sqlite
python monitor_service.py
```

Open **http://127.0.0.1:18080** for the dashboard. The monitoring process runs on the host so that it can reach the published service ports. Desktop popup notifications are available on Windows.

## Testing and validation

The project includes unit tests, HTTP-level container tests and repeatable end-to-end validation.

- Go unit tests for amount and proxy logic.
- JUnit tests for the Java blocklist.
- C++ rule tests for transaction velocity.
- .NET test executable for cumulative card totals.
- Python tests for the screening coordinator and monitor.
- Node.js tests for the country tally.
- HTTP smoke and integration checks for containerised services.

The original GitLab CI pipelines ran service tests, built container images, validated HTTP behaviour and published tested images to the registry on the default branch. The CI configurations are included for reference; GitHub does not execute GitLab pipelines automatically.

### Repeatable batch testing

From the repository root, use the supplied script to generate synthetic datasets or test the screening and tally APIs:

```bash
python task_a_batch.py generate
python task_a_batch.py post --base-url http://localhost:18090 --route both --csv results.csv
```

The script exercises batches of **1,000, 5,000 and 20,000 transactions**, recording HTTP status, payload size, request latency and validation outcomes. It compares results against known answers rather than merely checking for HTTP 200.

| Batch size | Expected flagged transactions (synthetic test) |
| ---: | ---: |
| 1,000 | 900 |
| 5,000 | 4,500 |
| 20,000 | 18,000 |

These counts are expected outputs of the deterministic test dataset, not real-world fraud rates.

## Monitoring and fault recovery

The monitoring component implements nine known-answer checks covering the four individual rules, direct screening and tally, proxied screening and tally, and a 20,000-transaction proxied screening request.

It records HTTP status, latency, pass/fail results and alerts with UTC timestamps in SQLite. The local dashboard supports current status, manual checks and historical results, with Windows desktop notifications for alerts and recovery.

During the original project outage drill, three proxied checks returned HTTP 503. After restoring the primary proxy, all **nine monitoring checks passed**, and recovery was confirmed. This demonstrated failure detection and operational recovery.

The project also includes Kubernetes deployment examples for primary and backup proxy instances, Services, Ingress routes and ConfigMaps. These templates require environment-specific image names, hostnames, credentials and registry settings before deployment to a new cluster.

## Repository structure

```text
FraudGuard-Cloud-Fraud-Detection/
├── fgamount/             # Amount threshold rule
├── fgblocklist/          # Card blocklist rule
├── fgcardtotal/          # Cumulative card amount rule
├── fgcountrytally/       # Country-level aggregation
├── fgfrontend/           # Browser frontend
├── fgmonitor/            # Monitoring, history and notifications
├── fgproxy/              # Routing, resilience and deployment templates
├── fgscreeningservice/   # Screening coordinator
├── fgvelocity/           # Transaction frequency rule
├── task_a_batch.py       # Synthetic batch generator and API validation
└── README.md
```

## Engineering highlights

- Worked across multiple programming languages and independently deployed services.
- Integrated REST APIs, consistent validation and predictable error handling.
- Used container-based development, CI/CD, Kubernetes Services and Ingress routing.
- Implemented failover, dynamic configuration and backend concurrency isolation.
- Investigated a Kubernetes Service selector mismatch where a pod was ready but unreachable through its Service, corrected the selector and verified end-to-end screening.
- Validated individual rules, large transaction batches and recovery after induced failures.

## Future improvements

- Add a Docker Compose configuration for one-command local startup.
- Port the CI workflows to GitHub Actions for the consolidated repository.
- Add distributed tracing and more comprehensive performance reporting.
- Extend the monitoring dashboard with longer-term metrics and charts.

## Project context

 This version is intended to demonstrate software engineering and cloud computing skills using synthetic data; it is not a production payment processing or fraud detection system.

