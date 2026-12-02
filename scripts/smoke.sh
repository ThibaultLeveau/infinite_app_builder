#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
project="devloop-smoke-$$"
export DEVLOOP_PORT=0 DEVLOOP_DB_PORT=0
export DEVLOOP_IMAGE="local/devloop:$project"
export DEVLOOP_REVISION=${DEVLOOP_REVISION:-$(git rev-parse HEAD)}
export DEVLOOP_OPERATOR_API_TOKEN=disposable-smoke-operator-token-0000000000
compose=(docker compose --env-file .env.example -p "$project" -f compose.yaml)
cleanup() { "${compose[@]}" down --volumes --remove-orphans >/dev/null; }
trap cleanup EXIT
"${compose[@]}" up --build -d --wait --wait-timeout 120
port=$("${compose[@]}" port web 8000 | cut -d: -f2)
uv run --locked python scripts/verify-http.py "http://127.0.0.1:$port" "$DEVLOOP_REVISION"
"${compose[@]}" exec -T worker python -m devloop.worker --once
# A restart must preserve schema readiness and the documented routes.
"${compose[@]}" restart web worker
"${compose[@]}" up -d --wait --wait-timeout 60
port=$("${compose[@]}" port web 8000 | cut -d: -f2)
uv run --locked python scripts/verify-http.py "http://127.0.0.1:$port" "$DEVLOOP_REVISION"
