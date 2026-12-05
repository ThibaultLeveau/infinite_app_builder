#!/usr/bin/env bash
# Full UI journeys against isolated PostgreSQL and explicitly synthetic providers.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -z "${DEVLOOP_BROWSER_IMAGE:-}" ]]; then
  : "${PLAYWRIGHT_MODULE:?Set PLAYWRIGHT_MODULE or DEVLOOP_BROWSER_IMAGE}"
fi
container="devloop-browser-$$"
network="${container}_database"
task_browser_root=$(mktemp -d /tmp/devloop-9-browser-XXXXXX)
web_pid='' connector_pid='' publisher_pid=''
cleanup() {
  mkdir -p "${DEVLOOP_SCREENSHOTS:-/tmp/devloop-9-screenshots}"
  cp "$task_browser_root/"*.log "${DEVLOOP_SCREENSHOTS:-/tmp/devloop-9-screenshots}/" 2>/dev/null || true
  if [[ -n "$web_pid" ]]; then kill "$web_pid" 2>/dev/null || true; wait "$web_pid" || true; fi
  if [[ -n "$connector_pid" ]]; then kill "$connector_pid" 2>/dev/null || true; wait "$connector_pid" || true; fi
  if [[ -n "$publisher_pid" ]]; then kill "$publisher_pid" 2>/dev/null || true; wait "$publisher_pid" || true; fi
  docker rm -f "$container" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  rm -rf -- "$task_browser_root"
}
trap cleanup EXIT
docker network create --internal "$network" >/dev/null
docker run -d --name "$container" --network "$network" \
  --label "com.docker.compose.project=$container" --label com.docker.compose.service=db \
  -e POSTGRES_DB=devloop_test -e POSTGRES_USER=devloop_test \
  -e POSTGRES_PASSWORD=devloop-test-only postgres:17-alpine >/dev/null
for attempt in $(seq 1 30); do
  if docker exec "$container" pg_isready -U devloop_test -d devloop_test >/dev/null 2>&1; then break; fi
  sleep 1
done
address=$(uv run --locked python -c 'from devloop.execution.docker import database_address; import sys; print(database_address(sys.argv[1]))' "$container")
export DEVLOOP_DATABASE_URL="postgresql+psycopg://devloop_test:devloop-test-only@$address:5432/devloop_test"
export DEVLOOP_ENVIRONMENT=test DEVLOOP_PUBLIC_BASE_URL=http://127.0.0.1:18719
export DEVLOOP_CONNECTION_STATE_DIR="$task_browser_root/credentials"
export DEVLOOP_GITHUB_STATE_DIR="$task_browser_root/github"
export DEVLOOP_BROWSER_FIXTURE="$DEVLOOP_CONNECTION_STATE_DIR/browser-fixture.json"
export DEVLOOP_BROWSER_URL="$DEVLOOP_PUBLIC_BASE_URL" DEVLOOP_BROWSER_ALLOW_TEST_DATA=1
uv run --locked alembic upgrade head
uv run --locked python tests/fixtures/connection-browser.py web > "$task_browser_root/web.log" 2>&1 &
web_pid=$!
uv run --locked python tests/fixtures/connection-browser.py connector > "$task_browser_root/connector.log" 2>&1 &
connector_pid=$!
uv run --locked python tests/fixtures/connection-browser.py publisher > "$task_browser_root/publisher.log" 2>&1 &
publisher_pid=$!
for attempt in $(seq 1 30); do
  if [[ -s "$DEVLOOP_BROWSER_FIXTURE" ]] && curl -fsS "$DEVLOOP_PUBLIC_BASE_URL/api/v1/connections" | python3 -c 'import json,sys; assert json.load(sys.stdin)["service_available"]' 2>/dev/null; then break; fi
  sleep 1
done
[[ -s "$DEVLOOP_BROWSER_FIXTURE" ]] || { echo "Synthetic connector did not become ready" >&2; exit 1; }
browser_check() {
  if [[ -n "${DEVLOOP_BROWSER_IMAGE:-}" ]]; then
    screenshot_dir="${DEVLOOP_SCREENSHOTS:-/tmp/devloop-56-browser}"
    mkdir -p "$screenshot_dir"
    docker run --rm --init --network host --read-only --tmpfs /tmp:size=256m,mode=1777 \
      --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
      --mount "type=bind,src=$PWD/scripts,dst=/scripts,readonly" \
      --mount "type=bind,src=$DEVLOOP_BROWSER_FIXTURE,dst=/fixture.json,readonly" \
      --mount "type=bind,src=$screenshot_dir,dst=/screenshots" \
      -e DEVLOOP_BROWSER_URL -e DEVLOOP_BROWSER_ALLOW_TEST_DATA \
      -e PLAYWRIGHT_MODULE=/opt/browser/node_modules/playwright-core \
      -e CHROMIUM_EXECUTABLE=/usr/bin/chromium -e DEVLOOP_BROWSER_FIXTURE=/fixture.json \
      -e DEVLOOP_SCREENSHOTS=/screenshots --entrypoint node "$DEVLOOP_BROWSER_IMAGE" \
      "/scripts/$1"
  else
    node "scripts/$1"
  fi
}
browser_check browser-connections.cjs
browser_check browser-project-sources.cjs
browser_check browser-check.cjs
browser_check browser-priority.cjs
