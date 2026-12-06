#!/usr/bin/env bash
# Run from Git Bash and keep this terminal open while the monitor is running.
set -euo pipefail

if [[ $# -ne 1 ]]; then
    printf 'Usage: bash start-port-forwards.sh <path-to-kubeconfig>\n' >&2
    exit 2
fi

qpc_config=$1
if [[ ! -r "$qpc_config" ]]; then
    printf 'Could not read the kubeconfig at %s\n' "$qpc_config" >&2
    exit 2
fi

forward_pids=()
cleanup() {
    for pid in "${forward_pids[@]}"; do
        kill "$pid" 2>/dev/null || true
    done
    wait || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

while read -r service ports; do
    printf 'Starting %s at %s\n' "$service" "${ports%:*}"
    kubectl --kubeconfig "$qpc_config" -n test-cloud1 port-forward \
        --address 127.0.0.1 "service/$service" "$ports" &
    forward_pids+=("$!")
done <<'SERVICES'
fgscreeningservice 18070:8070
fgamount 18071:8071
fgvelocity 18072:8072
fgblocklist 18073:8073
fgcardtotal 18074:8074
fgcountrytally 18075:8071
SERVICES

wait -n || true
printf 'A port-forward stopped. Check the output above and restart this script.\n' >&2
exit 1
