#!/usr/bin/env bash
# Deploy only a clean, reviewed main. Proxy setup is a separate one-time operation.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(git branch --show-current) == main ]] || { echo 'Deploy from main.' >&2; exit 1; }
[[ -z $(git status --porcelain) ]] || { echo 'Working tree must be clean.' >&2; exit 1; }
[[ $(git rev-parse HEAD) == "$(git rev-parse origin/main)" ]] || { echo 'Update main first.' >&2; exit 1; }
[[ -f .env.production ]] || { echo 'Create .env.production as documented.' >&2; exit 1; }
[[ $(stat -c %a .env.production) == 600 ]] || { echo '.env.production must have mode 600.' >&2; exit 1; }
docker network inspect multisite_proxy >/dev/null
umask 077
mkdir -p .deployment/backups
export DEVLOOP_REVISION=$(git rev-parse HEAD)
export DEVLOOP_IMAGE="local/devloop:$DEVLOOP_REVISION"
export DEVLOOP_CONNECTOR_IMAGE="local/devloop-connections:$DEVLOOP_REVISION"
compose=(docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml)
"${compose[@]}" config --quiet
docker build --build-arg "REVISION=$DEVLOOP_REVISION" -t "$DEVLOOP_IMAGE" .
docker build --target connector --build-arg "REVISION=$DEVLOOP_REVISION" -t "$DEVLOOP_CONNECTOR_IMAGE" .
runner_image="local/devloop-runner:$DEVLOOP_REVISION"
docker build --build-arg "REVISION=$DEVLOOP_REVISION" -f Dockerfile.runner -t "$runner_image" .
uv sync --locked
runner_release=".deployment/runner-releases/$DEVLOOP_REVISION"
uv run --locked python scripts/prepare-runner-release.py "$runner_release"
# Preserve the previous release and database before changing the schema.
if [[ -f .deployment/current-image ]]; then
  cp .deployment/current-image .deployment/previous-image
fi
# Stop only this project's processes during migration. A failure leaves them stopped.
if systemctl --user list-unit-files devloop-runner.service --no-legend | rg -q '^devloop-runner.service'; then
  systemctl --user stop devloop-runner.service
fi
"${compose[@]}" stop web worker publisher connector
if [[ -n $("${compose[@]}" ps -q db) ]]; then
  backup=".deployment/backups/$(date -u +%Y%m%dT%H%M%SZ).dump"
  "${compose[@]}" exec -T db pg_dump -U devloop -d devloop -Fc > "$backup"
  [[ -s "$backup" ]]
fi
if [[ -n $("${compose[@]}" ps -aq connector) ]]; then
  credential_backup=".deployment/backups/$(date -u +%Y%m%dT%H%M%SZ)-connections.tar"
  "${compose[@]}" run --rm --no-deps --entrypoint tar connector -C /var/lib/devloop-connections -cf - . > "$credential_backup"
  [[ -s "$credential_backup" ]]
fi
if docker volume inspect devloop_github_credentials >/dev/null 2>&1; then
  github_backup=".deployment/backups/$(date -u +%Y%m%dT%H%M%SZ)-github.tar"
  "${compose[@]}" run --rm --no-deps --entrypoint tar publisher -C /var/lib/devloop-github -cf - . > "$github_backup"
  [[ -s "$github_backup" ]]
fi
"${compose[@]}" up -d --wait db
"${compose[@]}" run --rm --no-deps migrate
"${compose[@]}" up -d --no-build --wait --wait-timeout 120
"${compose[@]}" exec -T worker python -m devloop.worker --once
uv run --locked python scripts/runner-service.py --image "$runner_image" --revision "$DEVLOOP_REVISION" \
  --database-container "$("${compose[@]}" ps -q db)"
install -Dm 644 .deployment/devloop-runner.service "$HOME/.config/systemd/user/devloop-runner.service"
loginctl enable-linger --no-ask-password "$(id -un)"
systemctl --user daemon-reload
systemctl --user enable devloop-runner.service
systemctl --user restart devloop-runner.service
sleep 3
systemctl --user is-active --quiet devloop-runner.service
uv run --locked python scripts/verify-credential-boundaries.py \
  "$("${compose[@]}" ps -q web)" "$("${compose[@]}" ps -q worker)" \
  "$("${compose[@]}" ps -q publisher)" "$("${compose[@]}" ps -q connector)"
"${compose[@]}" exec -T web python - < scripts/verify-processes.py
"${compose[@]}" exec -T web python -c \
  'import json, os, urllib.request; data=json.load(urllib.request.urlopen("http://127.0.0.1:8000/health/ready")); assert data["status"] == "ready" and data["revision"] == os.environ["DEVLOOP_REVISION"]; print(data)'
printf '%s\n' "$DEVLOOP_IMAGE" > .deployment/current-image
printf '%s\n' "$DEVLOOP_REVISION" > .deployment/current-revision
printf '%s\n' "$runner_image" > .deployment/current-runner-image
printf '%s\n' "$DEVLOOP_CONNECTOR_IMAGE" > .deployment/current-connector-image
printf 'Deployed %s. Complete HTTPS verification per docs/deployment.md.\n' "$DEVLOOP_REVISION"
