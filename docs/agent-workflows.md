# Agent workflows

[ADR 003](decisions/003-agent-workflows.md) records Thibault’s approval for the
isolated runner, separate publisher and disposable fixture first. This delivery
adds running workflows, bounded revision loops and a live graph to the workspace.

## Run the fixture

Open a project’s **Settings → Fixture runs**, choose **New fixture run**, and start a run.
No provider credential is needed. The bundled synthetic task application has two
bugs: completing a task is not persisted, and its completed-task count is wrong.
The run name labels this fixed scope; it is not an arbitrary executable objective.
Each run gets its own disposable Git repository. The platform and saved project
repository are never used as execution targets.

```text
Planner -> Developer: persistence -> Verify -> Review --+
       |                                               |
       +-> Developer: counting ----> Verify -> Review --+-> Integrate & test
                                                            |
                                                       User journeys
                                                            |
                                                    Simulated draft PR

Failed verification / requested changes -> revision -> verification / review
```

Planner, developer, reviewer and user roles have bounded, validated structured
outputs. Fixture implementations are deterministic, with no model calls. The
reviewer runs regression checks; the user role exercises named CLI/library
journeys. These are not browser or model-based assessments. Planner output must
match the two independent fixture tasks; arbitrary graphs are not accepted yet.

Developers demonstrate failing baseline checks, make real source edits and
create actual Git commits. Verification and integration execute real subprocess
checks. The final evidence includes check exits/output, baseline failures, diff
and commit SHA. Only the publisher writes the **simulated** draft record; there
is no GitHub PR URL, external branch, merge or deployment. Local Git objects are
disposable; source artifacts, evidence and commit identities persist in PostgreSQL.

Three scenarios make verification repeatable:

- **Passing change:** both patches pass on their first iteration.
- **Revision loop:** the persistence patch is deliberately incomplete once;
  its actual failed check schedules a corrected second iteration.
- **Persistent failure:** that patch stays incomplete until a limit stops work.

## Concurrency and limits

Every claim uses a short transaction locking the shared capacity row. Global
capacity defaults to four occupied attempts; each project defaults to two.
Project limits apply across its runs, not separately to each run. The runner has
four local execution threads by default. Capacity reductions drain existing jobs;
they do not terminate work. Priority is reconsidered before each new claim,
without preempting active work. Publisher attempts also consume capacity.

Independent branches execute in separate containers. Integration accepts matching
predecessor artifacts and rejects conflicting contents instead of overwriting
them. Fixture runs have separate synthetic targets; shared live-target
serialization is not implemented or needed for this slice.

A run has 1–10 iterations per task, 1–3 infrastructure attempts per step,
1–200 total invocations, and a 1–60 minute deadline. Time starts when queued and
continues while paused. An explicit stop-on-failure option prevents revisions.
Retries follow confirmed cleanup, without backoff in this fixture release.
Failed infrastructure attempts still consume the invocation budget.

The 20-second lease renews during execution. An expired or cancelled job remains
occupied until the broker confirms its container was removed. Results require
current ownership, generation, lease and deadline. Restart reconciliation fences
stale workers and removes orphan containers belonging to this database pool.
Engine unavailability retains occupied slots rather than assuming a job stopped.
A stopping run reaches its final state only after all occupied attempts settle.

**Pause scheduling** stops new claims while active steps may finish. **Resume**
continues with the original deadline. **Cancel run** requests termination and
waits for cleanup. A completed publication may finish a paused run. Terminal runs
are immutable; start a new run to try again. Optimistic version checks can reject
a control if the run changed just before submission; reload and retry.

## Execution boundary

The host broker is trusted infrastructure with Docker access. It only constructs
fixed container commands; it never runs target Python, Git hooks or tests itself.
Jobs receive an immutable image, bounded JSON input and no environment secrets.
They use UID 10001, no network, no host mounts, no Docker socket, a read-only root,
dropped capabilities and no privilege escalation. Limits are 0.5 CPU, 128 MiB
memory, 64 processes, two 16 MiB scratch filesystems, 128 KiB result output and
60 seconds per job by default. Individual fixture subprocesses have 15-second
limits. Startup probes verify effective controls and inaccessible protected paths.

The separate publisher runs trusted platform code only. It validates passing
integration/journey evidence and reconciles a unique per-run simulated publication
before completing the node. Tests interrupt that gap and verify a single record
after retry. This does not claim exactly-once behavior from a future external API.

The broker uses a protected environment file and the existing private database
bridge address on the hosted Linux Docker engine; no database host port is published.
Its installed package and migration metadata live in a per-revision release
directory, independent of edits to the working checkout.
No operator or future publisher secret is forwarded to it. Web, worker and
publisher containers receive no engine socket. See [deployment](deployment.md)
for the user service, restart and backup procedures.

## Live graph and evidence

The graph polls a consistent `/api/v1/runs/{id}` snapshot every 1.5 seconds while
visible. Ordered events have a durable cursor; reconnection reloads authoritative
state. Disconnection is visible and stops activity animation. No business state
is stored in the browser. The canvas supports scrolling, dragging, zoom, Fit,
keyboard selection and **Follow activity**. Selecting evidence stops following.

Revision nodes and failed checks remain visible alongside subsequent iterations.
Select a step for its attempts, check output, findings, diff and commit. The
**All steps** list offers the same selection at narrow widths; without JavaScript
it contains the saved outputs. Reduced-motion preferences disable edge animation.
The activity panel displays 200 events; older events remain available via the API.

## What remains outside this delivery

Live Codex/GitHub/SSH adapters, arbitrary target checkout, browser-based target
QA, periodic scheduling, token/cost accounting, external publication and automatic
release are unavailable. Saved integration profiles remain **Not connected**.
Saved chats do not generate AI replies. A separately selected target and verified
provider configuration are required before any future live activation; new trust
boundaries require agreement under `AGENTS.md`.
