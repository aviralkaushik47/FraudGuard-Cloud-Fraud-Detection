

## QPC setup

Building the image from this repository and deploying the frontend as a ClusterIP Service on port `8080`. 

| Path | Path type | Service | Service port |
|---|---|---|---:|
| `/` | Prefix | `fgfrontend` | 8080 |
| `/screen` | Exact | `fgscreeningservice` | 8070 |

Both paths use their original request paths. 

## Local setup

```sh
SCREENING_URL=http://localhost:8070 node server.js
```

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `8080` | Port the frontend listens on |
| `SCREENING_URL` | Same origin | Base URL for screening |
| `TALLY_URL` | Disabled | Base URL for the country tally |


