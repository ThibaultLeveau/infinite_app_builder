#!/usr/bin/env bash
# Local foreground runner; Compose services and saved data survive Ctrl-C.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose up --build -d --wait
docker build -q -f Dockerfile.runner -t local/devloop-runner:development .
uv sync --locked
uv run --locked python scripts/local-runner.py
