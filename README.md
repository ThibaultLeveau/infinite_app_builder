# DevLoop

Foundation for a single-operator continuous application development platform.
The platform lives in `ThibaultLeveau/infinite_app_builder`; the applications it
will eventually work on belong in separate target repositories.

**Current phase: initialization only.** A runnable web shell, health/status API,
PostgreSQL/Alembic baseline, inert worker, CI, and documentation are available.
Objective scheduling, agent execution, GitHub publication, and the end-to-end demo
are **not implemented**. The attached product brief is a future specification,
not a claim that those features exist.

- Development site: <https://dev.thibault-leveau.com> (existing password gate).
- [Usage guide](docs/usage.md) — start, inspect, stop, and troubleshoot the foundation.
- [Technical guide](docs/technical.md) — actual modules, configuration, and checks.
- [Next prompt](docs/next-steps.md) — exact handoff and suggested continuation prompt.
- [Architecture](docs/architecture.md), [roadmap](docs/evolution.md),
  [deployment](docs/deployment.md), [decisions](docs/decisions/001-foundation.md).
- [Agent instructions](AGENTS.md) — required delivery workflow.

## Start locally

Requires Git and Docker with Compose v2.24.4 or newer. From a clean checkout:

```bash
docker compose up --build -d --wait
```

Open <http://localhost:8010> and <http://localhost:8010/documentation/>.
PostgreSQL persists in a named volume; the worker only reports that scheduling is
not implemented. No GitHub/Codex credentials are required or used.

```bash
docker compose logs --tail=50 web worker
docker compose down                 # keeps the database volume
```

## Develop and verify

Install Python 3.13 and [uv](https://docs.astral.sh/uv/getting-started/installation/)
(the validated tool version is 0.13.7), then:

```bash
uv sync --locked
make check
make test
make build
make integration   # uses its own disposable PostgreSQL container
make smoke         # isolated Compose deployment; cleans up its own test volume
```

`make docs` serves the guides at <http://127.0.0.1:8011>.
See the [technical guide](docs/technical.md) for running Python directly and the
[usage guide](docs/usage.md) for the exact expected behavior today.
