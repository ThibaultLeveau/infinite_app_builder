#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
container="devloop-integration-$$"
backup=$(mktemp /tmp/devloop-integration-XXXXXX.dump)
cleanup() {
  docker rm -f "$container" >/dev/null 2>&1 || true
  docker image rm "local/devloop-runner:integration-$$" >/dev/null 2>&1 || true
  rm -f -- "$backup"
}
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
export DEVLOOP_RUNNER_IMAGE="local/devloop-runner:integration-$$"
docker build -q -f Dockerfile.runner -t "$DEVLOOP_RUNNER_IMAGE" .
uv run --locked pytest -m integration
# Verify the same custom-format backup used by deployment restores product data.
docker exec "$container" pg_dump -U devloop_test -d devloop_test -Fc > "$backup"
docker exec "$container" createdb -U devloop_test devloop_restore
docker exec -i "$container" pg_restore -U devloop_test --no-owner --no-acl -d devloop_restore < "$backup"
for table in projects folders chats messages loop_settings integrations mutations workflow_runs workflow_nodes workflow_edges workflow_attempts workflow_events workflow_publications workflow_capacity workflow_heartbeats; do
  original=$(docker exec "$container" psql -U devloop_test -d devloop_test -Atc "SELECT count(*) FROM $table")
  restored=$(docker exec "$container" psql -U devloop_test -d devloop_restore -Atc "SELECT count(*) FROM $table")
  [[ "$original" == "$restored" ]] || { echo "Restore mismatch: $table" >&2; exit 1; }
done
echo 'PASS disposable backup/restore: all workspace table counts match'
