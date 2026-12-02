# Technical guide

## Package and entry points

Python 3.13, FastAPI, Jinja2, SQLAlchemy, psycopg, Alembic, pytest, and MkDocs are
managed by `uv`. `uv.lock` records the exact resolved dependencies. The tested uv
version is 0.13.7; the Dockerfile and CI use that version. PostgreSQL uses major
version 17. Docker Python/PostgreSQL patch tags remain updateable; release images
are tagged with the complete source commit and their actual image ID can be
recorded at deployment. HTMX is planned for the first interactive forms; no unused
JavaScript dependency is loaded by the current read-only page.

| Path | Current implementation |
| --- | --- |
| `src/devloop/web/app.py` | `create_app()` factory, read-only page, status/health routes, static docs |
| `src/devloop/web/templates/` and `static/` | Shared responsive foundation view, CSS, favicon |
| `src/devloop/settings.py` | `Settings`, environment validation, masked database URL |
| `src/devloop/storage/database.py` | SQLAlchemy base/engine and schema-aware readiness |
| `src/devloop/worker.py` | Idle process with signal handling and database checks |
| `migrations/` | Alembic setup and `0001_foundation` baseline |
| `workflow/`, `agents/`, `integrations/`, `execution/` under the package | Reserved packages with responsibility docstrings only |
| `tests/` | HTTP and settings behavior plus PostgreSQL integration test |
| `scripts/` | Integration/smoke verification and deployment |

Run all commands from the repository root. Alembic and readiness resolve the
root `alembic.ini` and migration directory. Installed wheels contain the Python
package/templates/assets; the deployment image additionally includes migrations
and built docs. A wheel alone is not the complete deployment artifact.

## Current request and process flow

`GET /` renders `index.html` through Jinja2. It creates no record and performs no
agent call. `GET /api/v1/status` returns the static foundation capability contract
and image revision. `/health/live` proves the HTTP process responds.
`/health/ready` opens a database connection, runs `SELECT 1`, and compares
`alembic_version` with the heads in the shipped migration chain. Connection errors,
a missing version table, or a revision mismatch return generic HTTP 503 without
connection details. Database connect and statement timeouts are three seconds.
SQLAlchemy connections use pre-ping, and the engine is disposed at process shutdown.

Compose starts `db`, waits for its health check, runs `migrate` to successful
completion, then starts `web` and `worker`. The worker periodically calls the same
database readiness function, logs its inert state, and waits for a signal. It
claims nothing, writes no business data, and cannot publish a PR. `--once` exits
0 for ready and 1 for unavailable.

## API

| Method and route | Response |
| --- | --- |
| `GET /health/live` | 200, `status=ok`, source revision |
| `GET /health/ready` | 200 `ready`, or 503 `unavailable`, with revision |
| `GET /api/v1/status` | name, `phase=foundation`, `mode=demo`, `scheduling_enabled=false`, package version, revision |
| `GET /api/openapi.json` | OpenAPI contract |
| `GET /api/docs` | FastAPI Swagger UI (its default assets require CDN access) |
| `GET /documentation/` | Built MkDocs site |

All business write routes are absent. Static docs and assets are served locally
from the image; Swagger UI is the only optional CDN-dependent view.

## Configuration

`Settings` reads `DEVLOOP_` environment variables, then an optional root `.env`.
Real environment variables take precedence. Secrets are masked in model reprs;
never print a full rendered Compose configuration or environment in logs.

| Name | Default / effect |
| --- | --- |
| `DEVLOOP_MODE` | `demo`; any other value, including `live`, fails validation |
| `DEVLOOP_ENVIRONMENT` | `local`; allowed `local`, `development`, `test` |
| `DEVLOOP_DATABASE_URL` | Local PostgreSQL URL from `.env.example`; only `postgresql+psycopg://` is accepted |
| `DEVLOOP_PUBLIC_BASE_URL` | `http://localhost:8010`; reserved canonical URL metadata, does not configure proxy/DNS |
| `DEVLOOP_ALLOWED_HOSTS` | Comma-separated `localhost,127.0.0.1,testserver`; unexpected Host headers are rejected |
| `DEVLOOP_REVISION` | `development`; built into a release image as its source SHA |
| `DEVLOOP_DOCS_DIR` | `site` relative to current directory; image sets `/app/site` |
| `DEVLOOP_LOG_LEVEL` | `INFO`; worker logging level, one of DEBUG/INFO/WARNING/ERROR |
| `DEVLOOP_WORKER_POLL_SECONDS` | `60`; idle heartbeat interval, 1–3600 seconds |

Compose-only variables: `DEVLOOP_PORT=8010`, `DEVLOOP_DB_PORT=55432`,
`DEVLOOP_POSTGRES_PASSWORD=devloop-local-only`, and
`DEVLOOP_IMAGE=local/devloop:development`. Local Compose constructs the database
URL using its `db` service and password, ignoring a host-mode URL from `.env`.
The production overlay instead requires an explicit secret URL/password, sets the
public domain, removes both host ports, makes the database network internal, and joins web to the existing proxy
network. `DEVLOOP_REVISION` is a build argument; rebuilding is required to change
the recorded revision. Compose locks `DEVLOOP_MODE` to demo during this phase.

## Develop without rebuilding the image

```bash
uv sync --locked
cp .env.example .env
docker compose up -d db
uv run --locked alembic upgrade head
make build
uv run --locked uvicorn devloop.web.app:create_app --factory --reload --host 127.0.0.1 --port 8010
```

In another terminal, `uv run --locked devloop-worker` starts the inert worker.
Use `uv run --locked devloop-worker --once` for one readiness check.
`make docs` runs MkDocs on port 8011. With direct Python mode, build docs before
opening `/documentation/`; the Docker build always does this automatically.

## Persistence and migrations

`0001_foundation` deliberately creates no product tables. Alembic's
`alembic_version` table is the only persisted schema state. There are no objective,
task, run, lease, event, or remote-publication entities yet. Models must be added
explicitly in milestone 1 with constraints and additive migrations. Import their
metadata into the migration environment before using autogeneration.

```bash
uv run --locked alembic current
uv run --locked alembic upgrade head
uv run --locked alembic revision -m "describe the schema change"
```

Do not mutate schemas at application import/startup or use `create_all()` in the
production path. See [deployment](deployment.md) for backup and restoration.

## Verification

```bash
make check
make test
make build
make integration
make smoke
```

`make integration` creates a uniquely named disposable PostgreSQL container on a
random loopback port; cleanup removes only that container. It checks uninitialized,
current, mismatched, downgraded, and upgraded schema readiness, a new app instance,
and the worker CLI. It refuses database names other than `devloop_test`.

`make smoke` creates a distinct Compose project/image and random loopback ports,
builds the actual deployment artifact, checks the page, docs, assets, OpenAPI,
health, source revision, absent write routes, and worker readiness, then restarts
web/worker and rechecks. Its trap deletes only its own test containers and volume.
`make test` excludes the PostgreSQL test so it works without Docker.

CI runs all checks on every PR and on main. It has read-only GitHub permissions
and contains no deployment secrets. Passing CI does not deploy; use the documented
VPS procedure after review and merge.

## Milestone 1 design work still required

The [brief](reference/milestone-1-brief.md) describes the next flow: HTTP objective
submission → transaction → leased task claim → validated planner output → isolated
developer execution → build/test evidence → trusted draft-PR publication.
It is not the current runtime path.

Define stable task/publication IDs, lease ownership checks, run budgets, and crash
reconciliation before adding side effects. For example, when GitHub accepts a PR
but the worker crashes before saving success, the restarted publisher must find
the existing PR by stable task/branch identity and persist that link instead of
creating another PR. No such retry state exists yet. The future technical guide
must name the actual entities/transitions and demonstrate this recovery in tests.

Add new agent roles in `agents/` behind explicit contracts and wire scheduling in
`workflow/`; keep subprocess/provider code in `integrations/` and isolation in
`execution/`. An LLM's output cannot grant itself access or authorize publication.

## Upstream references

The foundation follows the official guides for
[FastAPI containers](https://fastapi.tiangolo.com/deployment/docker/),
[locked uv installation in Docker](https://docs.astral.sh/uv/guides/integration/docker/),
and [Compose startup ordering](https://docs.docker.com/compose/how-tos/startup-order/).
