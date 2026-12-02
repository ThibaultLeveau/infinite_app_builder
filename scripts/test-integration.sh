#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
container="devloop-integration-$$"
cleanup() { docker rm -f "$container" >/dev/null 2>&1 || true; }
trap cleanup EXIT
# A distinct disposable database; never use the application's configured database.
docker run -d --name "$container" \
  -e POSTGRES_DB=devloop_test -e POSTGRES_USER=devloop_test \
  -e POSTGRES_PASSWORD=devloop-test-only \
  -p 127.0.0.1::5432 postgres:17-alpine >/dev/null
for attempt in $(seq 1 30); do
  if docker exec "$container" pg_isready -U devloop_test -d devloop_test >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
port=$(docker port "$container" 5432/tcp | cut -d: -f2)
export DEVLOOP_TEST_DATABASE_URL="postgresql+psycopg://devloop_test:devloop-test-only@127.0.0.1:$port/devloop_test"
uv run --locked pytest -m integration
