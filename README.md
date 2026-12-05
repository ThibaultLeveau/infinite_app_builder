# DevLoop

One project, one objective, one switch. DevLoop repeats **plan the next feature →
Codex Goal at extra-high reasoning → verified release** until you stop it.
The platform lives here; applications belong in explicitly selected separate repositories.

Describe an outcome in ordinary language. Codex edits the project, runs commands,
tests and inspects the browser in an isolated container. A native persistent Goal
can continue for hours: there is no local time, token, call or correction budget,
and no delay between successful cycles. Usage is recorded. Provider quotas and
container resource bounds still apply.

Each cycle produces one release only after fresh isolated checks, protected GitHub
merge and public HTTPS verification. Stop cancels execution and preserves the
last completed command's files; Start resumes the same feature and Goal.
To choose the next subject, save a **Priorité pour la prochaine boucle** on the
project page. The next new cycle takes it once; the current cycle continues.

The approved reset removed chats, workflow templates, fixture runs and the old
multi-role engine. Existing GitHub, Codex and SSH connections are preserved.
See [ADR 009](docs/decisions/009-single-goal-loop.md).

- [Workspace](https://dev.thibault-leveau.com) · [Hosted guides](https://dev.thibault-leveau.com/documentation/)
- [Usage](docs/usage.md) · [API](docs/api.md) · [Technical guide](docs/technical.md)
- [Architecture](docs/architecture.md) · [Next steps](docs/next-steps.md)
- [Deployment and backups](docs/deployment.md) · [Agent instructions](AGENTS.md)

## Run locally

Requires Git, Python 3.13, uv and Docker with Compose v2.24.4+:

```bash
make demo
```

Open <http://localhost:8010>. Connect GitHub, Codex and SSH in Settings, then select
a separate repository, SSH child folder and already provisioned HTTPS target.
Create a project with an objective. Creating it does not start execution; select
**Marche** explicitly. Keep the foreground runner open. Ctrl-C stops the runner;
Compose services and persisted data remain. `docker compose down` preserves volumes.
Local ports bind to loopback; the hosted deployment retains its operator gate.

## Develop and verify

```bash
uv sync --locked
make check
make test
make build
make integration
make smoke
```

Integration checks use disposable PostgreSQL, containers and synthetic providers.
They do not access personal accounts. Actual provider verification is recorded
separately in the delivery issue. `make docs` serves the guides on loopback.
Follow the issue → branch → checks → review → PR → CI → merge → deploy workflow
in `AGENTS.md`.
