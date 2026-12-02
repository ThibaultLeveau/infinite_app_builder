# DevLoop

A focused personal workspace for projects, conversations, and continuous
development. The platform lives here; target applications belong in separate
repositories.

**Available:** persistent projects and project folders, saved chats, GitHub/Codex/
remote SSH configuration profiles, and per-project loop settings. The interface
and searchable documentation share a restrained, Codex-inspired design.

**Execution is not available yet.** Chats save messages without AI replies.
Profiles are not connected, loop settings do not schedule work, and the worker
remains inert. Live mode is rejected.

- [Workspace](https://dev.thibault-leveau.com) · [Hosted guides](https://dev.thibault-leveau.com/documentation/)
- [Usage](docs/usage.md) · [API](docs/api.md) · [Technical guide](docs/technical.md)
- [Design system](docs/design.md) · [Architecture](docs/architecture.md) · [Next steps](docs/next-steps.md)
- [Deployment and backups](docs/deployment.md) · [Agent instructions](AGENTS.md)

## Start locally

Requires Git and Docker with Compose v2.24.4 or newer:

```bash
docker compose up --build -d --wait
```

Open <http://localhost:8010> and create your first project. Guides are at
<http://localhost:8010/documentation/>. No integration credentials are needed.
Local ports bind to loopback; do not expose this unauthenticated local mode publicly.
The hosted deployment uses its existing password gate plus verified operator access.

```bash
docker compose logs --tail=50 web worker
docker compose down                 # preserves projects, chats and settings
```

## Develop and verify

Install Python 3.13 and uv (validated version 0.13.7), then:

```bash
uv sync --locked
make check
make test
make build
make integration   # disposable PostgreSQL: transactions, migration and restart
make smoke         # isolated Docker stack: HTTP, docs, saves and restart
```

`make docs` serves the guides at <http://127.0.0.1:8011>.
See the [technical guide](docs/technical.md) for browser verification and direct
Python development. Follow the issue → branch → checks → review → PR → merge →
deploy workflow in `AGENTS.md`.
