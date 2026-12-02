#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
project="devloop-smoke-$$"
export DEVLOOP_PORT=0 DEVLOOP_DB_PORT=0
export DEVLOOP_IMAGE="local/devloop:$project"
export DEVLOOP_REVISION=${DEVLOOP_REVISION:-$(git rev-parse HEAD)}
export DEVLOOP_OPERATOR_API_TOKEN=disposable-smoke-operator-token-0000000000
compose=(docker compose --env-file .env.example -p "$project" -f compose.yaml)
runner_pid=''
cleanup() {
  if [[ -n "$runner_pid" ]]; then kill "$runner_pid" 2>/dev/null || true; wait "$runner_pid" || true; fi
  "${compose[@]}" down --volumes --remove-orphans >/dev/null
  docker image rm "local/devloop-runner:$project" >/dev/null 2>&1 || true
}
trap cleanup EXIT
"${compose[@]}" up --build -d --wait --wait-timeout 120
docker build -q -f Dockerfile.runner -t "local/devloop-runner:$project" .
db_port=$("${compose[@]}" port db 5432 | cut -d: -f2)
start_runner() {
  env -i PATH="$PATH" PYTHONUNBUFFERED=1 \
    DEVLOOP_REVISION="$DEVLOOP_REVISION" \
    DEVLOOP_DATABASE_URL="postgresql+psycopg://devloop:devloop-local-only@127.0.0.1:$db_port/devloop" \
    DEVLOOP_RUNNER_IMAGE="local/devloop-runner:$project" \
    .venv/bin/python -m devloop.runner &
  runner_pid=$!
}
start_runner
"${compose[@]}" exec -T web python - < scripts/verify-processes.py
port=$("${compose[@]}" port web 8000 | cut -d: -f2)
uv run --locked python scripts/verify-http.py "http://127.0.0.1:$port" "$DEVLOOP_REVISION"
uv run --locked python scripts/verify-workflow.py "http://127.0.0.1:$port"
"${compose[@]}" exec -T worker python -m devloop.worker --once
# A restart must preserve schema readiness and the documented routes.
kill "$runner_pid"
wait "$runner_pid"
runner_pid=''
"${compose[@]}" restart web worker publisher
"${compose[@]}" up -d --wait --wait-timeout 60
start_runner
"${compose[@]}" exec -T web python - < scripts/verify-processes.py
port=$("${compose[@]}" port web 8000 | cut -d: -f2)
uv run --locked python scripts/verify-http.py "http://127.0.0.1:$port" "$DEVLOOP_REVISION"
uv run --locked python scripts/verify-workflow.py "http://127.0.0.1:$port"
