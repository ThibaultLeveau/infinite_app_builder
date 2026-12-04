#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
container="devloop-integration-$$"
network="${container}_database"
backup=$(mktemp /tmp/devloop-integration-XXXXXX.dump)
cleanup() {
  docker rm -f "$container" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  docker image rm "local/devloop-runner:integration-$$" >/dev/null 2>&1 || true
  docker image rm "local/devloop-ssh:integration-$$" >/dev/null 2>&1 || true
  rm -f -- "$backup"
}
trap cleanup EXIT
# A distinct disposable database; never use the application's configured database.
docker network create --internal "$network" >/dev/null
docker run -d --name "$container" \
  --network "$network" \
  --label "com.docker.compose.project=$container" --label com.docker.compose.service=db \
  -e POSTGRES_DB=devloop_test -e POSTGRES_USER=devloop_test \
  -e POSTGRES_PASSWORD=devloop-test-only \
  postgres:17-alpine >/dev/null
for attempt in $(seq 1 30); do
  if docker exec "$container" pg_isready -U devloop_test -d devloop_test >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
[[ -z $(docker port "$container") ]]
address=$(uv run --locked python -c 'from devloop.execution.docker import database_address; import sys; print(database_address(sys.argv[1]))' "$container")
export DEVLOOP_TEST_DATABASE_URL="postgresql+psycopg://devloop_test:devloop-test-only@$address:5432/devloop_test"
export DEVLOOP_RUNNER_IMAGE="local/devloop-runner:integration-$$"
docker build -q -f Dockerfile.runner -t "$DEVLOOP_RUNNER_IMAGE" .
export DEVLOOP_TEST_SSH_IMAGE="local/devloop-ssh:integration-$$"
docker build -q -f tests/fixtures/ssh.Dockerfile -t "$DEVLOOP_TEST_SSH_IMAGE" .
export DEVLOOP_TEST_CADDY_IMAGE=caddy:2.11.4
docker pull -q "$DEVLOOP_TEST_CADDY_IMAGE"
uv run --locked pytest -m integration
# Verify the same custom-format backup used by deployment restores product data.
docker exec "$container" pg_dump -U devloop_test -d devloop_test -Fc > "$backup"
docker exec "$container" createdb -U devloop_test devloop_restore
docker exec -i "$container" pg_restore -U devloop_test --no-owner --no-acl -d devloop_restore < "$backup"
for table in projects folders chats messages loop_settings integrations mutations workflow_runs workflow_nodes workflow_edges workflow_attempts workflow_events workflow_publications workflow_capacity workflow_heartbeats connections connection_jobs connection_service github_publications development_loops development_cycles development_jobs project_decisions; do
  original=$(docker exec "$container" psql -U devloop_test -d devloop_test -Atc "SELECT count(*) FROM $table")
  restored=$(docker exec "$container" psql -U devloop_test -d devloop_restore -Atc "SELECT count(*) FROM $table")
  [[ "$original" == "$restored" ]] || { echo "Restore mismatch: $table" >&2; exit 1; }
done
echo 'PASS disposable backup/restore: all workspace table counts match'
