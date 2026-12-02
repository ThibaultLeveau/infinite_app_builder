# Technical guide

The workspace uses the existing Python/FastAPI/Jinja/PostgreSQL stack. Durable
records and server-rendered forms extend the foundation without introducing a
frontend framework, execution service, or credential store.

## Modules and request flow

| Path | Responsibility |
| --- | --- |
| `web/app.py` | App factory, headers, errors, health, static documentation |
| `web/pages.py`, `web/templates/`, `web/static/` | HTML forms, shared layout and small navigation enhancement |
| `web/api.py` | Versioned API and OpenAPI contracts |
| `web/security.py` | Verified operator assertion, separate API key, signed CSRF tokens, body limits |
| `workflow/contracts.py`, `workflow/workspace.py` | Shared validation and workspace application operations |
| `storage/models.py`, `storage/workspace.py` | Records, transactions, locks, constraints and retry receipts |
| `storage/database.py` | Engine lifecycle and migration-aware readiness |
| `settings.py` | Validated environment configuration; secrets masked in repr |
| `worker.py` | Separate idle readiness process; no scheduler |
| `agents/` | Validated role-output contracts and prompts; no connected or running agents |
| `integrations/`, `execution/` | Reserved boundaries; no live adapters or execution |
| `docs_theme/` | Matching MkDocs layout, CSS and local search |

HTML and API requests pass operator checks before accessing workspace data.
Browser writes also pass Origin and signed CSRF checks. Validated inputs enter
`Workspace`, then a repository transaction. A successful form redirects with 303
to the saved record. Invalid forms preserve submitted non-secret values and show
a useful message. Neither entry point invokes an agent or scheduler.

Python 3.13 and dependencies are locked by `uv.lock`; the validated uv version is
0.13.7. PostgreSQL uses major version 17. Application assets are local; Swagger’s
optional reference UI retains its CDN assets. Plain HTML forms work without
JavaScript. HTMX is not loaded because this release does not need partial updates.

## Configuration

`Settings` reads `DEVLOOP_` variables and optionally `.env`; environment wins.
Do not print rendered Compose configuration or completed environment files.

| Variable | Default / effect |
| --- | --- |
| `DEVLOOP_MODE` | `demo` only; live mode fails validation |
| `DEVLOOP_ENVIRONMENT` | `local`, `development`, or `test`; hosted web requires access secrets |
| `DEVLOOP_DATABASE_URL` | PostgreSQL psycopg URL, masked |
| `DEVLOOP_PUBLIC_BASE_URL` | `http://localhost:8010`; exact browser origin for CSRF; no path or credentials |
| `DEVLOOP_ALLOWED_HOSTS` | Local hostnames by default; host-header allowlist |
| `DEVLOOP_OPERATOR_PROXY_SECRET` | Hosted web’s trusted Caddy assertion secret, minimum 32 characters |
| `DEVLOOP_CSRF_SECRET` | Hosted web’s signing key, minimum 32 characters; local mode uses an ephemeral key |
| `DEVLOOP_OPERATOR_API_TOKEN` | Separate optional API credential, minimum 32 characters; required by the production overlay |
| `DEVLOOP_REVISION` | Source revision built into the image; default `development` |
| `DEVLOOP_DOCS_DIR` | `site`; image uses `/app/site` |
| `DEVLOOP_LOG_LEVEL` | `INFO`; worker logging level |
| `DEVLOOP_WORKER_POLL_SECONDS` | 60; bounded 1–3600 seconds |

Compose-only variables include `DEVLOOP_PORT=8010`, `DEVLOOP_DB_PORT=55432`,
`DEVLOOP_POSTGRES_PASSWORD` and the immutable `DEVLOOP_IMAGE`. Local Compose
constructs its database URL using the `db` service. Production removes published
ports and gives only web the operator/CSRF secrets; worker and migration receive
no operator credentials. Integration profile fields are database records, not
process environment settings. References are not resolved in this release.

## Develop without rebuilding

```bash
uv sync --locked
cp .env.example .env
docker compose up -d db
uv run --locked alembic upgrade head
make build
uv run --locked uvicorn devloop.web.app:create_app --factory --reload --host 127.0.0.1 --port 8010
```

Use the canonical hostname from `DEVLOOP_PUBLIC_BASE_URL` in the browser so Origin
checks match. `make docs` serves the guides alone on `127.0.0.1:8011`; the workspace
link refers to that server’s root in standalone docs mode. In the packaged app,
`/documentation/` and `/` share the correct domain.

The wheel contains Python, templates and assets. The release image also contains
migrations, the Alembic configuration and built docs; a wheel is not a complete
deployment artifact. Never create schemas at application startup.

## Data lifecycle

Migration `0002_workspace` follows the unchanged `0001_foundation` baseline.

| Entity | Lifecycle and constraints |
| --- | --- |
| Projects | UUID, unique case-folded name, description, optional explicit repository, version |
| Folders | UUID, project FK, unique case-folded name per project; one level |
| Chats | UUID, project FK, optional composite folder/project FK, title and version |
| Messages | UUID, chat FK, nonempty plain text up to 12,000 characters, timestamp |
| Loop settings | One row per project, bounded iteration/time/interval fields, version; no executable state |
| Integration profiles | Exactly the allowed kinds; structured validated JSONB metadata and references, version |
| Mutation receipts | UUID key, SHA256 input/operation fingerprint, JSONB response snapshot and timestamp |

All workspace data is retained indefinitely in this iteration. No UI/API deletion
or archival is provided. Receipts contain a copy of the successful response,
which can include message text, and require the same protection as messages.
There is no scheduled receipt cleanup; deleting receipts would permit old requests
to execute again. Row cascade rules support a future deliberate lifecycle action,
not an exposed deletion feature. Do not manually delete records casually.

Every mutation atomically claims its receipt key with PostgreSQL conflict handling.
Concurrent retries wait for the first transaction and replay its committed result.
Rollback removes the claim together with the failed change. Parent/record locks
serialize relevant mutations; version checks prevent stale settings updates.
A separate composite FK enforces folder ownership even if application validation
is bypassed. Name comparisons use Python case-folding with a database unique key.

Use pre-deployment custom-format backups and the restore procedure in
[deployment](deployment.md#backup-and-restore). Keep daily operator backups and
retain at least 30 days plus the backup before each release; do not delete the
last known-good backup. Store encrypted off-host copies under the operator’s
backup policy before relying on this workspace for irreplaceable content. An
automated off-host destination is not configured by this change. Local backups
alone do not protect against host loss.

Migration downgrade removes product tables and data. Deployment never downgrades
automatically. The old foundation image will fail readiness against the new head;
prefer a reviewed forward fix. Restore is an explicit recovery operation.

## Checks

```bash
make check
make test
make build
make integration
make smoke
```

Unit checks cover HTTP contracts, operator authentication, CSRF, masked errors,
input limits and unsupported modes. Integration checks use a uniquely named
PostgreSQL container on a random loopback port and refuse any database other than
`devloop_test`. They exercise migration/readiness, a new app instance, the inert
worker, saved HTML/API flows, ownership constraints, concurrent retries and stale
versions. Cleanup removes only that disposable container.

Smoke checks build the real image in an isolated Compose project, exercise pages,
docs, health, assets and saves, restart web/worker, and recheck persisted data.
Its cleanup removes only the smoke stack and volume.

For browser verification, use `scripts/browser-check.cjs` with Playwright available
as development tooling. Set `PLAYWRIGHT_MODULE` to its module path and
`DEVLOOP_BROWSER_URL` to a disposable local preview. The script creates synthetic
records and captures screenshots; never point it at a real workspace. The journey
covers projects, folders, saved messages, profiles, loop settings, docs search,
mobile navigation and 320px overflow. See its header for exact invocation.

CI runs check/test/build/integration/smoke on PRs and main with read-only GitHub
permissions and no deployment secrets. CI does not deploy; use the approved
[delivery procedure](deployment.md).
