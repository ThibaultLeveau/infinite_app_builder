# Usage guide

## What is available

The **Overview** page shows “The foundation is ready.” Its **Read the next steps**
and **Explore the setup** links open real documentation. **Documentation** and
**Repository** in the navigation open these guides and GitHub. Cards labelled
**Planned** and **Next milestone** describe future work; they do not execute it.
The footer explicitly says **No agents are running**. The worker process exists
but performs readiness checks only.

There is no objective form, priority queue, pause/resume control, run log, issue,
or draft PR view yet. Demo mode is a safe configuration default, not an already
implemented simulation. Do not follow the original milestone brief as a current
operator walkthrough.

## Start from a clean checkout

Prerequisites: Git, Docker Engine/Desktop, Docker Compose v2.24.4 or newer, and
outbound access to fetch the source and build dependencies. Local startup uses no
GitHub App or Codex credentials. Example database credentials are disposable local
defaults and must not be used for a public deployment.

```bash
git clone https://github.com/ThibaultLeveau/infinite_app_builder.git
cd infinite_app_builder
docker compose up --build -d --wait
```

Compose starts PostgreSQL, runs the baseline migration, then starts the web and
idle worker processes. First-time builds may take a few minutes.

1. Open <http://localhost:8010>. Expect **DevLoop**, the **Foundation** badge, and
   “Your next build starts here.”
2. Open **Documentation** or <http://localhost:8010/documentation/>. Open the usage,
   technical, and next-prompt guides.
3. Inspect the API and health endpoints:

   ```bash
   curl -fsS http://localhost:8010/health/live
   curl -fsS http://localhost:8010/health/ready
   curl -fsS http://localhost:8010/api/v1/status
   ```

   Expect `status: ok`, `status: ready`, and `phase: foundation` with `mode: demo`
   and `scheduling_enabled: false`, respectively. Local revision is `development`
   unless an image revision was supplied. Readiness is false when PostgreSQL or
   the migration revision is unavailable; liveness does not depend on PostgreSQL.
4. Inspect the processes:

   ```bash
   docker compose ps -a
   docker compose logs --tail=50 worker
   ```

   `migrate` exits successfully; this is normal. The worker logs
   `Foundation worker idle; scheduling is not implemented` and periodically
   `database_ready=True; scheduling_enabled=false`.

The database listens only on `127.0.0.1:55432`; the application only on
`127.0.0.1:8010`. If occupied, override `DEVLOOP_DB_PORT` / `DEVLOOP_PORT` in `.env`
(or in the command environment). `.env.example` lists supported local defaults.

## Stop and restart

```bash
docker compose down
docker compose up -d --wait
```

The PostgreSQL named volume survives `down`, so the migration revision survives a
restart. There is no business data yet. Avoid `down --volumes` except when you
intentionally want to delete that specific local database.

## Hosted development site

Open <https://dev.thibault-leveau.com> with the domain's existing development
username/password. Authentication is owned by the VPS Caddy configuration, not
DevLoop. The same gate protects assets, API, health, and documentation. Without
credentials, `401` with a Basic authentication challenge is expected. The app
never receives the proxy password. Credential recovery is an operator task; do
not reset shared access settings just to run a check.

The old `/admin/`, `/sport/`, `/task/`, and `/patrimoine/` routes remain owned by
existing infrastructure. DevLoop takes over the domain root and otherwise
unmatched paths. Their legacy application status is outside this project.

## Future demo and live mode

The future sample objective is **“Let me complete a task and keep it completed
after reload.”** Milestone 1 must begin with a fixture that fails the regression
check and end with an inspectable real diff, passing tests, and an explicitly
simulated draft PR. See [the next prompt](next-steps.md) and
[the reference brief](reference/milestone-1-brief.md). None of these steps is
available in the foundation UI.

Live mode is deliberately rejected by validated settings. Codex authentication,
GitHub App installation/permissions, target repository selection, configured
build/test commands, publisher isolation, and retry/reconciliation behavior will
be documented alongside their implementation. There is currently no supported
way to make the application write to GitHub or run target code. Do not add tokens
now or mistake this repository's maintainer GitHub workflow for a product feature.

## Troubleshooting today

| Symptom | Where to inspect | Recovery |
| --- | --- | --- |
| The image does not build | Compose build output; network and registry access | Restore dependency access, rerun with the committed lockfile; do not silently update it |
| Local URL is unreachable | `docker compose ps -a`, `docker compose logs web` | Check loopback port conflicts; change `DEVLOOP_PORT` and recreate web |
| Readiness returns 503 | `docker compose logs db migrate`; `docker compose run --rm migrate` | Restore database connectivity or apply the committed migrations, then retry |
| Worker shows no tasks | Worker logs and page footer | Expected: scheduling is not implemented; continue with milestone 1 |
| Public domain returns 401 | Browser authentication prompt | Use the existing development access credentials |
| Public domain returns 502 after login | Caddy route and `devloop` web health | Follow [deployment checks](deployment.md); confirm proxy network and alias |
| Documentation missing in direct Python mode | Presence of `site/index.html` | Run `make build` before starting the server |
| `DEVLOOP_MODE=live` fails | Settings validation at startup | Use `demo`; live adapters are future work |

Queued objectives, failing target checks, exhausted run limits, and publisher
authentication failures will need their own recovery procedures in milestone 1.
They are not current error states because that workflow does not exist yet.
