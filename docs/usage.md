# Use your workspace

Start with a project. Give related ideas a folder, and save conversations you can
return to when you are ready for the next step.

## Create a project

1. Open the workspace and choose **Create your first project** or **New project**.
2. Enter a project name. Add a description and a GitHub `owner/repository` if useful.
3. Choose **Create project**. Your project appears in the sidebar and workspace.

Repository selection is optional and saves metadata only. DevLoop itself cannot
be selected as a target. Select your intended separate application explicitly;
no repository is inferred or contacted.

Use the settings icon on a project to change its name, description or repository.
A name must be unique across projects, ignoring case. Stale saves from another
tab are rejected so they do not silently overwrite newer settings.

## Organize with folders

Choose **New folder** on a project and give it a name. Folder names are unique
within that project, ignoring case. Select a folder to filter its conversations,
or **All conversations** to see the entire project.

Folders organize chats in DevLoop. They do not create local or remote filesystem
directories. This release supports one folder level under a project.

## Start a chat

Choose **New chat**, select a folder if needed, write your first message and
choose **Start chat**. The first message supplies the initial title. Use
conversation settings to rename the chat or move it to another folder in the
same project. Choose **Save message** to append more context.

**Chats save your messages only.** No assistant reply is generated, and no command
runs on your computer or remote host. The composer and conversation status state
this explicitly. Reloading or restarting the application preserves saved messages.
Message timestamps are displayed in UTC. Enter plain text; HTML is escaped.

Forms protect against duplicate submission. Retrying the same action with the
same request key returns the original result, including after a server restart.
Each new intentional submission receives a new key.

## Integration profiles

Use **Settings → Integrations** for the guided real setup: GitHub App authorization
and repository selection, ChatGPT/Codex sign-in and a response check, then SSH
key authorization and host verification. Follow [Connect your tools](integrations.md)
for the complete steps and recovery instructions. A connection is marked verified
only after the provider check succeeds. Setup does not start a coding workflow.

Legacy saved profiles remain at `/settings/profiles` for compatibility. Their
credential references are not resolved or adopted by the new service.

## Configure a project loop

Open a project’s **Loop settings**. Save:

- The instruction describing what future iterations should work toward.
- Manual or interval cadence, with an interval from 5 minutes to 7 days.
- A limit of 1–100 iterations per run and 1–480 minutes per run.
- Whether the preferred policy is to stop after a failed check.
- Maximum concurrent jobs (1–16), enforced across all fixture runs in this project.

**Save loop settings** starts no work. Project concurrency applies immediately to
future claims; cadence, instruction and other limits remain preferences for
future live execution. Fixture runs specify their own limits when started.

## Watch a workflow run

Open the project’s **Workflows**, choose **New fixture run**, and start it. The
bundled task application needs completion persistence and a completed-task count.
Two developer branches can work in parallel, subject to project/global capacity.
The default scenario deliberately fails one check so you can watch a second
iteration appear. Agents are deterministic, Git edits and checks are real, and
draft publication is simulated. The saved project repository is not contacted.

Use the live graph’s **Follow activity**, zoom and Fit controls. Select any step
to inspect its attempts, checks, review evidence and Git diff. **All steps** is a
readable alternative on small screens. Failed iterations remain in the history.

**Pause scheduling** stops new jobs; active jobs may finish. **Resume scheduling**
uses the original deadline. **Cancel run** waits for container cleanup. Time spent
queued or paused consumes the time budget. **Global limit** adjusts capacity
across all projects; lowering a limit lets occupied slots drain. Reload before
retrying a stale control. See [agent workflows](agent-workflows.md) for precise
limits, isolation and the three verification scenarios.

## Start, stop and restart locally

```bash
git clone https://github.com/ThibaultLeveau/infinite_app_builder.git
cd infinite_app_builder
make demo
```

Open <http://localhost:8010>. The database listens on `127.0.0.1:55432`; web listens
on `127.0.0.1:8010`. Change `DEVLOOP_DB_PORT` / `DEVLOOP_PORT` if needed. No provider
credentials are required. Python 3.13, uv and Docker Compose are required. The
migration service exits successfully after upgrading; worker and publisher remain
running in Compose. Keep the foreground host runner open for isolated execution.
Ctrl-C stops it cleanly. `docker compose up --build -d --wait` starts the workspace
without the runner; `make demo` starts it again.

```bash
docker compose down
docker compose up -d --wait
```

The named database volume preserves records. `down --volumes` destroys them and
is not part of normal operation. There are no delete/archive actions in this
iteration; retain records until a deliberate data lifecycle operation is added.

## Access the hosted workspace

Use the existing domain username/password at
<https://dev.thibault-leveau.com>. The same gate protects the app, guides, assets,
API and health endpoints. DevLoop checks a separate server-side proxy assertion;
the browser never receives that secret or the proxy’s Basic password.

Browser forms include CSRF protection. If a form has expired, reload it before
saving. Scripts can use the separate operator API key; see the [API guide](api.md).
Local mode has no login and must remain loopback-only.

The existing `/admin/`, `/sport/`, `/task/`, and `/patrimoine/` handlers remain
owned by the shared infrastructure.

## Troubleshooting

| Symptom | What it means / next step |
| --- | --- |
| Public page returns 401 | Use the existing domain credentials; do not reset shared access just for a check |
| Signed-in workspace returns 401 | Operator proxy assertion is missing or mismatched; follow deployment checks |
| Save asks you to reload | CSRF token expired, origin differs from the canonical URL, or another tab changed the record |
| Name is already used | Choose a different project/folder name; matching ignores case |
| Connection needs attention | Follow the specific next step in Settings; see [connection recovery](integrations.md#review-and-recovery) |
| Chat has no AI reply | Expected: this release saves messages only |
| Loop settings save but nothing runs | Expected: choose Workflows → New fixture run explicitly |
| Runner unavailable / jobs queued | Start `make demo` locally or inspect the hosted runner service; queued time still consumes the deadline |
| Graph says Disconnected | The saved snapshot remains visible; reconnect restores authoritative state |
| Run stays Stopping | The broker must confirm old containers stopped before releasing capacity; inspect runner availability |
| Workspace or readiness returns 503 | Inspect `db` and `migrate` logs and restore database/schema readiness |
| Live mode fails validation | Expected; this release executes only the isolated fixture, live connection verification is separate |

See [deployment](deployment.md) for recovery and [next steps](next-steps.md) for the
remaining implementation boundaries.
