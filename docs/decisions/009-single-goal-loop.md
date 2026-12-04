# ADR 009: reset to one autonomous Codex goal loop

- Date: 2026-12-04
- Status: accepted by Thibault: **« J’approuve cette architecture »**
- Tracking: [issue #56](https://github.com/ThibaultLeveau/infinite_app_builder/issues/56)

## Request and approval

Thibault requested a total reset except configured connections, deletion of old
project code, and one workflow: plan the next feature, develop with a Codex Goal
at extra-high reasoning, release, repeat until stopped. He explicitly approved
editing, commands and tests in an isolated container, with credentials retained
by their existing owners and no access to the host. There is no local time,
token, call, correction or successful-cycle delay budget.

This supersedes the product and development execution choices in ADRs 002, 003,
007 and 008. Those documents remain historical. Connection ownership and the
operator access design from ADRs 002 and 004–006 remain in force.

## Decision

Keep FastAPI/Jinja, PostgreSQL, the separate worker, trusted host runner,
connector and publisher. Remove the old workflow catalog, fixture engine, chats,
operator-decision documents and multi-role graph. A project has one objective,
an explicit target, persisted progress/releases and one Start/Stop control.

The connector runs the pinned Codex app-server with native Goals enabled and
the connected model at `xhigh`. The development objective is a short product
request; Codex owns implementation, debugging and verification. The platform
does not partition files or prescribe feature implementation steps. No local
goal deadline, token budget or maximum continuation count is sent.

Native tools that could access the connector filesystem remain disabled.
Threads and turns explicitly select empty native environments. The model's
JavaScript dispatcher composes Goal/dynamic-tool calls without Node, filesystem
or network access; disabling that dispatcher prevents current models using tools.
Application-owned dynamic tools send commands and image reads through PostgreSQL
to the existing trusted runner. Only its disposable container executes target
commands. The container has no credentials, database network, host mounts, host
home or Docker socket. It is unprivileged with a read-only root and writable
temporary workspace. CPU, memory, process and artifact bounds protect the host;
they do not impose a deadline on the development session. Network access is not
granted to target commands. Browser/Node tooling is packaged in the runner image.

PostgreSQL owns desired state, cycle identity, commands, checkpoints, snapshots,
release evidence and usage. Native Codex history stays in the connector's existing
protected state volume; PostgreSQL retains its thread ID and goal status. Leases
detect abandoned consumers, not long work. Stop fences new effects and terminates
the isolated execution before ownership is released. Restart resumes the same
candidate and goal after cleanup, without charging a retry as another release.

One verified release completes one cycle. The publisher alone owns GitHub
issue/branch/PR/merge writes and respects exact-head checks and branch protection.
The connector alone performs the fixed SSH static release recipe. A model's
completion statement cannot authorize publishing or replace actual verification.
Only a matching deployed revision and public readiness complete the iteration.
No backend recipe, arbitrary host command or proxy change is introduced.

## Reset and alternatives

Back up the database, separate credential volumes, owned target release folders
and Git history before removing project data/code. Reset only inventoried
DevLoop-owned targets. Preserve connection identities, verification and secrets,
the operator gate, shared proxy routes and recovery backups. Old project code is
removed from active branches/releases; recovery history is not force-rewritten.

Continuing tools-disabled JSON file proposals would preserve the behavior the
operator rejected. Giving shell access to the connector would expose credentials.
A new hosted execution platform or credential proxy is unnecessary: dynamic
tools reuse the existing runner/queue and preserve credential separation.

## Consequences and verification

The platform now owns native Goal resumption and command/candidate recovery.
Provider quotas remain external. Authentication failures and ambiguous external
writes must be visible and cannot become fabricated success. There is no promise
that any arbitrary objective is achievable. Validate actual Codex tool use,
long-session cancellation, isolation, restart and repeated real releases before
claiming delivery. Record results in issue #56.
