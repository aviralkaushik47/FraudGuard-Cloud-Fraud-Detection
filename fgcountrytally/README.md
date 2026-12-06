# QUBCloud FraudGuard Country Tally

The country-tally service counts valid transactions and sums their amounts by
country. It processes each batch independently.

## API

Sending comma-separated transactions in the `amount-card-country` format in
the `items` field of a JSON `POST /tally` body. The body limit is 1 MiB. The amount must be a positive whole number, the card
must be four digits and the country must be two uppercase letters.

The body `{"items":"5000-1234-UK,6000-4567-DE,120-2222-DE,500-12-UK"}`
returns this response.

```json
{
  "counts": { "UK": 1, "DE": 2 },
  "amounts": { "UK": 5000, "DE": 6120 },
  "watch": { "country": "DE", "count": 2, "amount": 6120 },
  "total_checked": 4
}
```

The invalid card entry contributes one to `total_checked`. A watch country
with no valid transactions returns a count and amount of zero. A missing
`items` field returns HTTP 400 with a JSON error message. You can still use
`GET /tally?items=...` for short batches.

## Settings

| Setting | Default | Purpose |
| --- | --- | --- |
| `PORT` | `8071` | HTTP listening port |
| `WATCH_COUNTRY` | `DE` | Country reported in the watch summary |

