.PHONY: setup check format test integration build docs up down logs smoke deploy demo

setup:
	uv sync --locked

check:
	uv lock --check
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	for script in scripts/*.sh; do bash -n "$$script"; done

test:
	uv run --locked pytest -m 'not integration'

integration:
	bash scripts/test-integration.sh

format:
	uv run --locked ruff format .
	uv run --locked ruff check --fix .

build:
	uv run --locked mkdocs build --strict
	uv build

docs:
	uv run --locked mkdocs serve --dev-addr 127.0.0.1:8011

up:
	docker compose up --build -d --wait

down:
	docker compose down

logs:
	docker compose logs --tail=100 -f web worker

smoke:
	bash scripts/smoke.sh

deploy:
	bash scripts/deploy.sh

demo:
	bash scripts/demo.sh
