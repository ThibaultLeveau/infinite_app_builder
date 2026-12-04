# DevLoop

A focused personal workspace for projects, conversations, and continuous
development. The platform lives here; target applications belong in separate
repositories.

**Available:** persistent projects and project folders, saved chats, GitHub/Codex/
remote SSH configuration profiles, and per-project loop settings. New projects require
verified GitHub and SSH connections, with a remote folder picker, searchable
repository selection and repository creation by name and visibility.
**Workspace settings → Integrations** now guides real GitHub App access, ChatGPT/Codex
sign-in and response verification, and pinned-key SSH checks. **GitHub publishing**
creates reviewed issues, text-file commits on new branches, and real draft PRs. See
[Connect your tools](docs/integrations.md). The interface
and searchable documentation share a restrained, Codex-inspired design.

**Each development cycle aims for one verified release.** Internal corrections stay
within that release; Development shows the latest delivery and the concrete blockers.
Optional review suggestions are carried into later planning instead of expanding
the current release. Failed checks go directly to one Codex correction owner who can
repair the whole candidate, with grouped failures and recent repair history.

**Every project has a changelog.** Recent verified deliveries appear on its overview;
the full history explains what changed and how to try it. Continuous-improvement
agents proactively seek substantial, discoverable features, guided by your objective,
decisions and recent releases. Start a configured workflow explicitly; it continues
until paused or a blocker needs attention. Choose **No time or usage limits** in
Development, or **Remove cycle limits** on an existing workflow, to keep a project
working without cycle deadlines, model-call or correction caps. Other projects
retain their saved limits.

**Concurrent fixture workflows are available.** Watch parallel agents, actual
isolated checks and bounded revisions in a live, inspectable graph. Pause, resume,
cancel and configure global/project concurrency. Agents are deterministic;
Git changes and subprocess evidence are real; draft publication is simulated.
Project conversations save priority decisions (or notes), without invented AI replies. Explicitly configured static application
workflows use real providers independently of fixture runs. See [agent workflows](docs/agent-workflows.md).

**Five workflow templates** can be inspected and saved with a project's application
objective: continuous improvement, feature delivery, bug repair, quality/tests and
performance. They execute the issue-to-deployment path for explicitly configured static
applications. Continuous improvement repeats cycles until paused, with an optional zero success delay and up to three developers owning complete outcomes. See [workflow templates](docs/workflow-templates.md).

- [Workspace](https://dev.thibault-leveau.com) · [Hosted guides](https://dev.thibault-leveau.com/documentation/)
- [Usage](docs/usage.md) · [API](docs/api.md) · [Technical guide](docs/technical.md)
- [Design system](docs/design.md) · [Architecture](docs/architecture.md) · [Next steps](docs/next-steps.md)
- [Deployment and backups](docs/deployment.md) · [Agent instructions](AGENTS.md)

## Start locally

Requires Git, Python 3.13, uv and Docker with Compose v2.24.4 or newer:

```bash
make demo
```

Open <http://localhost:8010>, connect GitHub and SSH in Settings, and create your first project. Guides are at
<http://localhost:8010/documentation/>. Starting the stack needs no provider credentials; new projects require verified GitHub and SSH.
Choose a project’s **Settings → Fixture runs → New fixture run**. Keep the foreground runner open while
jobs execute. Ctrl-C stops the runner cleanly; Compose and persisted data remain.
For workspace-only use, `docker compose up --build -d --wait` starts the app
without the host runner; workflow pages report **Runner unavailable**.
Local ports bind to loopback; do not expose this unauthenticated local mode publicly.
The hosted deployment uses its existing password gate plus verified operator access.

```bash
docker compose logs --tail=50 web worker publisher
docker compose down                 # preserves projects, chats and settings
```

## Develop and verify

Install Python 3.13 and uv (validated version 0.13.7), then:

```bash
uv sync --locked
make check
make test
make build
make integration   # disposable PostgreSQL and real isolated jobs: leases, limits, recovery
make smoke         # isolated stack: HTTP, real fixture workflow and persisted restart
```

`make docs` serves the guides at <http://127.0.0.1:8011>.
See the [technical guide](docs/technical.md) for browser verification and direct
Python development. Follow the issue → branch → checks → review → PR → merge →
deploy workflow in `AGENTS.md`.
