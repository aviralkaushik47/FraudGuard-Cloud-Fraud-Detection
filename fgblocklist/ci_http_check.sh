#!/bin/sh
set -eu

base_url="http://127.0.0.1:8073"

health=$(curl -fsS --max-time 2 --retry 15 --retry-connrefused --retry-delay 1 "$base_url/health")
if [ "$health" != '{"status":"ok"}' ]; then
    echo "Unexpected health response $health" >&2
    exit 1
fi

result=$(curl -fsS --max-time 5 -H 'Content-Type: application/json' \
    --data '{"items":"5000-3456-UK,100-1234-DE"}' "$base_url/check")
if [ "$result" != '{"reasons":["card on blocklist",null]}' ]; then
    echo "Unexpected batch response $result" >&2
    exit 1
fi

status=$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' \
    -H 'Content-Type: application/json' --data '{}' "$base_url/check")
if [ "$status" != 400 ]; then
    echo "Expected HTTP 400 for missing items, got $status" >&2
    exit 1
fi

echo "Container HTTP checks passed"
