# Use your workspace

Start with a project. Give related ideas a folder, and save conversations you can
return to when you are ready for the next step.

## Find your way around

The sidebar switches between projects. **All projects** returns to the workspace;
**Recent conversations** belongs to the selected project. **Tools & settings**
contains workflow templates, workspace settings (provider connections) and guides.
On mobile, the labeled **Menu** button opens this sidebar; Escape closes it and
returns focus to the button.

Every project has the same navigation, with the current section highlighted:

| Section | What you will find |
| --- | --- |
| Overview | Project context, three recent conversations and three latest deliveries. |
| Conversations | All saved chats, folder filters and actions to create a chat or folder. |
| Development | The real application's workflow, progress and explicit start/pause/stop controls. |
| Changelog | Verified deliveries and how to try them. |
| Decisions | The direction you give the project. |
| Settings | General project details, loop settings and bundled **Fixture runs**. |

Project navigation stays visible on small screens, arranged in two or three columns.
Navigation links share one selected style; dark buttons identify primary actions
such as **New chat** or **Save project**. Fixture runs use a bundled demo application;
the real selected application is managed in **Development**.

## Create a project

1. In **Workspace settings → Integrations**, connect and verify **GitHub** and **Remote SSH**.
   Both are required for new projects; Codex is optional for this step.
2. Choose **New project**, enter its name and an optional description.
3. Select a remote folder. **Browse selected folder** opens its children; **Parent
   folder** goes up within the configured SSH workspace. You can also open a path.
4. Search the repositories available to your GitHub App and select one, or expand
   **Create a new repository**, enter a name, choose **Private** (the default) or
   **Public**, and choose **Create repository**. Creation uses the connected account.
5. Choose **Create project**. Its verified repository and remote folder are saved.

Repository creation makes an empty repository on GitHub immediately. It remains
there if you cancel the project form. Existing Apps need the **Repository creation:
read and write** permission; see [permission upgrade](integrations.md#repository-creation-permission).
If creation is interrupted, refresh the repository list and check GitHub before
choosing another name. DevLoop will not blindly repeat an attempted creation.

Remote browsing is read-only and stays within the configured SSH root. Symlink
folders are excluded; only readable, writable folders appear. Up to 200 children
are shown per directory; use a precise path for larger directories. Search filters
up to 1,000 accessible repositories after a live refresh. A selection expires after
15 minutes or when its provider configuration changes; refresh and select again.
Without JavaScript, the same form supports source requests and **Show source results**.

The platform repository cannot be selected. Project creation stores context;
it does not clone files, initialize the remote folder or execute target code.
Use project settings to change the name or description. A verified repository
is fixed for that project. Existing projects remain available with their old
metadata; they are not silently assigned a host or repository. A name must be
unique across projects, ignoring case. Stale saves are rejected.

## Discover what changed

Open a project to see its three **Latest updates**, or choose **View changelog**
for the full delivery history. Each new update gives a short explanation of the
change, its benefit and **Try it** instructions. **Open application** opens the
current application; **View changes** opens the corresponding pull request.
Dates are in UTC. **Older updates** pages through history, including without JavaScript.

Only successful, verified application deployments appear. Work in progress, failed
cycles and simulated fixture runs remain in their workflow views. Earlier deliveries
show their original scope title and an explicit historical-note fallback; DevLoop
does not invent retrospective feature descriptions. Projects without deliveries
show an empty state. External/manual releases are not imported.

With **Continuous improvement** running, agents actively compare possible features,
choose a meaningful complete experience and make it discoverable. They use your
objective, priority decisions and recent releases to build on what is already there.
You do not need to prescribe every task. Critical defects can take priority; budgets,
tests, review and release checks still apply. Stopped or paused workflows stay that
way until you explicitly start or resume them in **Development**.

## Organize with folders

Open **Conversations**, choose **New folder** and give it a name. Folder names are unique
within that project, ignoring case. Select a folder to filter its conversations,
or **All conversations** to see the entire project.

Folders organize chats in DevLoop. They do not create local or remote filesystem
directories. This release supports one folder level under a project.

## Start a chat

Choose **New chat**, select a folder if needed, write your first message and
choose **Start chat**. The first message supplies the initial title. Use
conversation settings to rename the chat or move it to another folder in the
same project. Choose **Save message** to append more context.

**Chats save operator decisions by default**, or notes when the decision option is
unchecked. Decisions guide an already running workflow. No assistant reply is
generated, and saving never starts a stopped workflow. Reloading or restarting the application preserves saved messages.
Message timestamps are displayed in UTC. Enter plain text; HTML is escaped.

Forms protect against duplicate submission. Retrying the same action with the
same request key returns the original result, including after a server restart.
Each new intentional submission receives a new key.

## Integration profiles

Use **Workspace settings → Integrations** for the guided real setup: GitHub App authorization
and repository selection, ChatGPT/Codex sign-in and a response check, then SSH
key authorization and host verification. Follow [Connect your tools](integrations.md)
for the complete steps and recovery instructions. A connection is marked verified
only after the provider check succeeds. Setup does not start a coding workflow.

Legacy saved profiles remain at `/settings/profiles` for compatibility. Their
credential references are not resolved or adopted by the new service.

## Configure a project loop

Open a project’s **Settings → Loop settings**. Save:

- A [workflow template](workflow-templates.md) and its application objective,
  or Custom preferences. Previewing a template does not save it.
- The instruction describing what development iterations should work toward.
- Manual or interval cadence, with an interval from 5 minutes to 7 days.
- A limit of 1–100 iterations per run and 1–480 minutes per run.
- Whether the preferred policy is to stop after a failed check.
- Maximum concurrent jobs (1–16), enforced across fixture attempts, Codex turns and static checks in this project.

**Save loop settings** starts no work. Project concurrency applies immediately to
future claims. Application development captures the objective, instruction,
iteration/runtime limits and failure policy at each cycle start. Continuous
improvement schedules bounded cycles with its configured delay; fixture runs
specify their own limits when started.

Open **Development**, save the separate target directory, loopback port and
optional public HTTPS origin, then select **Start workflow** explicitly. See
[workflow templates](workflow-templates.md) for publication, release gates,
model budgets and pause/stop/recovery behavior.

## Follow application development

The **Development** graph follows the latest cycle through **Plan & scope →
Prepare → Develop → Verify & review → Release**. Parallel developers appear as
separate nodes with their actual assignments and states. Moving signals identify
running work; queued jobs and future stages never animate. A failed verification
can return to development, and the next revision resets downstream checks.

Select a node for its stages, assigned files, job history, verification output,
model review and relevant GitHub/application links. **Cycle details & usage** keeps
model settings, budgets and previous revision jobs close by. **Application
objective & workflow** holds the objective and links to priorities and limits.
**Cycle history** opens any of the latest 30 cycles; **Latest cycle · follow live**
returns to the current work. Choosing a historical cycle never starts it.

Updates arrive every three seconds while the page is visible, including while
an inspector is open. Your selection, expanded evidence and keyboard focus stay
in place. **Follow activity** returns the inspector to the active stage. Use Tab
or the arrow keys to navigate nodes, and Enter or Space to inspect one. On narrow
screens the graph flows vertically. With JavaScript disabled, stage details and
the cycle history form remain available; use **Refresh progress** for fresh state.

Turn off **Animate activity** for a still graph. Your system's reduced-motion
preference is respected automatically. Pausing the workflow, hiding the page or
losing its connection stops motion. A connection warning means you are viewing
the last received snapshot; updates resume when the connection returns. The graph
shows saved evidence, not an estimate of remaining time or percentage of effort.

## Watch a workflow run

Open the project’s **Settings → Fixture runs**, choose **New fixture run**, and start it. The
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
on `127.0.0.1:8010`. Change `DEVLOOP_DB_PORT` / `DEVLOOP_PORT` if needed. Provider credentials are not required to start the stack. Connect GitHub and SSH
before creating a new project. Python 3.13, uv and Docker Compose are required. The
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
| Chat has no AI reply | Expected: decisions guide development without an AI chat reply |
| Loop settings save but nothing runs | Choose Development → Start workflow for the configured static target, or Workflows → New fixture run for the bundled demo |
| Runner unavailable / jobs queued | Start `make demo` locally or inspect the hosted runner service; queued time still consumes the deadline |
| Graph says Disconnected | The saved snapshot remains visible; reconnect restores authoritative state |
| Run stays Stopping | The broker must confirm old containers stopped before releasing capacity; inspect runner availability |
| Workspace or readiness returns 503 | Inspect `db` and `migrate` logs and restore database/schema readiness |
| Live mode fails validation | Expected; global live mode remains invalid. Explicit Development controls enable the approved static recipe per project |

See [deployment](deployment.md) for recovery and [next steps](next-steps.md) for the
remaining implementation boundaries.

## Change a project's direction

Open a project conversation and describe the direction you want. **Save as a
project decision** is checked by default. Saving appends that exact request to
the project's decisions; newer requests take priority over conflicting older
requests and agent analysis. Decisions are sent to the connected model and published in the application’s
`DECISIONS.md`. Uncheck it to keep a note in the workspace that does not guide work.
No assistant reply is invented, and saving never starts a stopped workflow.

Open **Decisions** from the project or conversation to review, consolidate or
download `DECISIONS.md`. Replacing the document retains its prior revisions.
The next checked release includes the file in the application repository. A
running workflow discards obsolete unpublished work and starts with your new
direction once running tasks settle. A merge already authorized finishes first;
paused/stopped workflows remain paused/stopped.

In **Development**, stop the workflow to edit its deployment settings, choose
**Simultaneous developers** from one to three, and set **Seconds between completed
cycles** to **0** for immediate repetition. Raise the project concurrency in
**Loop settings** and the global limit in **Workflows → Capacity** to allow three
concurrent tasks. Each developer owns separate files; their combined change must
pass tests, review and release checks. Capacity, provider latency, real checks,
idle backoff and failure reconciliation still take time.

### Temporary Codex interruptions

Codex responses have no individual timeout by default, including for existing
projects. To set one, stop the workflow and enter **Codex response timeout** in
Development → Deployment settings (1–1,440 minutes). Leave it blank to disable
it again, then save. New cycles use the saved setting; saving does not start work.
The overall cycle deadline, model-call budgets and Stop control still apply.
A temporary interruption normally recovers without your help.
Development shows **Queued** with an automatic-retry message and preserves the
work already completed. It retries the affected role after 30 seconds, then
2 minutes, within the cycle's existing limits. You can leave the workflow running;
**Pause workflow** delays the retry and **Stop workflow** cancels it.

If both retries fail, or a budget or permanent error prevents recovery, the cycle
shows **Attention** with the appropriate recovery action. A timeout alone does
not mean that your account needs reconnecting. Reconnect only when an access
error asks for it. Earlier Attention cycles are not restarted automatically by
an application update; use their available recovery control.


### Let a project finish without cycle budgets

Development offers **Remove cycle limits** for a configured project, including an
interrupted one. It preserves the saved work and disables cycle time, call and
correction limits plus the optional Codex response timeout. Reconcile an interrupted
stage afterward. New configurations can select **No time or usage limits for this
project** before saving. Usage remains visible and Pause/Stop keep working. Existing
bounded projects retain their settings; provider account quotas and release checks
still apply. Optional polish cannot replace a feature in a new continuous cycle;
operator decisions and critical defects retain priority.
