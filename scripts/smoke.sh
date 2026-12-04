#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
project="devloop-smoke-$$"
export DEVLOOP_PORT=0 DEVLOOP_DB_PORT=0
export DEVLOOP_IMAGE="local/devloop:$project"
export DEVLOOP_CONNECTOR_IMAGE="local/devloop-connections:$project"
export DEVLOOP_REVISION=${DEVLOOP_REVISION:-$(git rev-parse HEAD)}
export DEVLOOP_OPERATOR_API_TOKEN=disposable-smoke-operator-token-0000000000
compose=(docker compose --env-file .env.example -p "$project" -f compose.yaml)
runner_pid=''
runner_release=$(mktemp -d /tmp/devloop-smoke-runner-XXXXXX)
cleanup() {
  if [[ -n "$runner_pid" ]]; then kill "$runner_pid" 2>/dev/null || true; wait "$runner_pid" || true; fi
  "${compose[@]}" down --volumes --remove-orphans >/dev/null
  docker image rm "local/devloop-runner:$project" "$DEVLOOP_IMAGE" \
    "$DEVLOOP_CONNECTOR_IMAGE" >/dev/null 2>&1 || true
  rm -rf -- "$runner_release"
}
trap cleanup EXIT
"${compose[@]}" up --build -d --wait --wait-timeout 120
uv run --locked python scripts/verify-codex-capacity.py "$("${compose[@]}" ps -q connector)"
docker build -q -f Dockerfile.runner -t "local/devloop-runner:$project" .
uv run --locked python scripts/prepare-runner-release.py "$runner_release"
db_address=$(uv run --locked python -c 'from devloop.execution.docker import database_address; import sys; print(database_address(sys.argv[1]))' "$("${compose[@]}" ps -q db)")
start_runner() {
  (cd "$runner_release"; exec env -i PATH="$PATH" PYTHONUNBUFFERED=1 \
    DEVLOOP_REVISION="$DEVLOOP_REVISION" \
    DEVLOOP_DATABASE_URL="postgresql+psycopg://devloop:devloop-local-only@$db_address:5432/devloop" \
    DEVLOOP_RUNNER_IMAGE="local/devloop-runner:$project" \
    .venv/bin/python -I -m devloop.runner) &
  runner_pid=$!
}
start_runner
uv run --locked python scripts/verify-credential-boundaries.py \
  "$("${compose[@]}" ps -q web)" "$("${compose[@]}" ps -q worker)" \
  "$("${compose[@]}" ps -q publisher)" "$("${compose[@]}" ps -q connector)"
"${compose[@]}" exec -T web python - < scripts/verify-processes.py
port=$("${compose[@]}" port web 8000 | cut -d: -f2)
"${compose[@]}" exec -T -e "DEVLOOP_DISPOSABLE_SMOKE=$project" web python - < tests/source_fixture.py
uv run --locked python scripts/verify-http.py "http://127.0.0.1:$port" "$DEVLOOP_REVISION"
uv run --locked python scripts/verify-connections.py "http://127.0.0.1:$port"
uv run --locked python scripts/verify-workflow.py "http://127.0.0.1:$port"
"${compose[@]}" exec -T worker python -m devloop.worker --once
# A restart must preserve schema readiness and the documented routes.
kill "$runner_pid"
wait "$runner_pid"
runner_pid=''
"${compose[@]}" restart web worker publisher connector
"${compose[@]}" up -d --wait --wait-timeout 60
start_runner
uv run --locked python scripts/verify-credential-boundaries.py \
  "$("${compose[@]}" ps -q web)" "$("${compose[@]}" ps -q worker)" \
  "$("${compose[@]}" ps -q publisher)" "$("${compose[@]}" ps -q connector)"
"${compose[@]}" exec -T web python - < scripts/verify-processes.py
port=$("${compose[@]}" port web 8000 | cut -d: -f2)
"${compose[@]}" exec -T -e "DEVLOOP_DISPOSABLE_SMOKE=$project" web python - < tests/source_fixture.py
uv run --locked python scripts/verify-http.py "http://127.0.0.1:$port" "$DEVLOOP_REVISION"
uv run --locked python scripts/verify-connections.py "http://127.0.0.1:$port"
uv run --locked python scripts/verify-workflow.py "http://127.0.0.1:$port"
