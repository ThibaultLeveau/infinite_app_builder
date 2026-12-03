# Next steps

## Delivered state

- Repository: <https://github.com/ThibaultLeveau/infinite_app_builder>
- Workspace: `/home/deploy/projects/dev.thibault-leveau.com`
- Site: <https://dev.thibault-leveau.com>
- Guides: <https://dev.thibault-leveau.com/documentation/>
- Workflow delivery: [issue #5](https://github.com/ThibaultLeveau/infinite_app_builder/issues/5), [PR #6](https://github.com/ThibaultLeveau/infinite_app_builder/pull/6)

The workspace now supports **concurrent fixture workflows and a live iteration
graph**, alongside saved projects, folders, chats, profiles and loop preferences.
Thibault approved the isolated host runner and separate trusted publisher with a
disposable fixture first; [ADR 003](decisions/003-agent-workflows.md) records that
approval. Do not ask again for this already approved boundary.

The fixture planner splits two independent changes. Developers, verification,
review, integration and named user journeys produce real isolated subprocess
checks, diffs and Git commits. Agents are deterministic; draft publication is
simulated. Persistent state includes capacity limits, leases, bounded revisions
and retries, priorities, deadlines, cancellation, ordered events and publication
reconciliation. The graph exposes actual state and evidence, with responsive and
keyboard access. Every operation has a versioned API.

Read `AGENTS.md`, README, architecture, technical guide and all six ADRs before
changes. Issue/PR evidence is authoritative for verification and deployment.
`.deployment/current-revision`, image labels and the status API identify the
running release; the issue records actual rollout results and unavailable checks.

The deployment follow-up resolves the existing private database bridge address
instead of publishing a host port, and installs the broker/migrations separately
per revision. The production service must never use the editable working checkout.

## Remaining limits

Real provider setup is delivered in [issue #9](https://github.com/ThibaultLeveau/infinite_app_builder/issues/9):
GitHub App access/repository selection and reviewed real publishing, Codex device sign-in and a fixed
response test, and SSH identity/workspace verification. Credentials require the
operator to complete authorization through the wizard. No personal developer
credentials or live targets are adopted implicitly. Live target execution remains
invalid; arbitrary Codex replies and autonomous publication remain unavailable.
Operator-reviewed issues and commits with draft PRs are available. Chats save user messages only. The fixture run
name labels fixed scope, not an arbitrary natural-language task. User journeys
exercise the fixture library/CLI, not a target web browser.

Periodic cadence, arbitrary/dependent task graphs, live-target serialization,
model cost budgets, preview environments and automatic merge/deploy remain
planned. Saving loop preferences still reports `execution_enabled=false`; only
project concurrency is actively used by explicit fixture runs. Execution stops
at a simulated draft publication.

All records and evidence are retained indefinitely. Deletion/archive, nested
folders, multiple SSH hosts, run-list pagination beyond the latest 100, event
retention policies and automated off-host backups remain future work.

## Connection delivery

Thibault approved the dedicated connection service/protected credential model and
initially selected **real connections and verification only**. He subsequently
approved operator-reviewed real GitHub publishing under ADR 005; autonomous
coding remains separate. Do not ask again for either approved boundary. Follow [ADR 004](decisions/004-real-connections.md)
and the [setup guide](integrations.md). Issue #9 records checks and deployment;
provider authorization must still be completed by the operator before claiming
that their personal accounts/host are connected.

## Suggested next slice

Explicitly select a separate target and define one real provider workflow.
Reuse the verified runner, publisher separation, operator/API access and durable
state. Specify credential provisioning, network policy, target base revision,
commands, evidence, external publication reconciliation and release limits before
live activation. Any additional trust/service boundary still needs agreement.
Do not treat saved configuration or the original
[milestone brief](reference/milestone-1-brief.md) as authorization for live effects.

## GitHub setup follow-up

Issue #9 also tracks the reported GitHub manifest rejection: the required nested
webhook URL is now included with delivery disabled. A restart control generates a
fresh form for an already-started registration; browser coverage validates the
outgoing form payload. Thibault has requested real issue/commit/PR writes beyond
the earlier connection-only scope and explicitly approved real publishing.
[ADR 005](decisions/005-github-publishing.md) records the dedicated publisher
credential boundary. Reconnect GitHub to approve write permissions, verify a
separate target, then use **GitHub publishing** to review and publish. Automatic
code generation, merge and target deployment remain unavailable.

## SSH setup follow-up

Issue #9 tracks an authorization failure when an existing `authorized_keys` file
had no final newline. The copyable command now starts each key on its own line,
repairs file/directory permissions and remains safe to rerun. Resumed setup uses
the updated command without rotating the dedicated key. Verification separates
key rejection from directory and Git failures, with authored recovery messages.
The real OpenSSH regression executes the actual setup command as the selected
user against an existing unterminated key and verifies both keys still work.

## Project sources

[Issue #14](https://github.com/ThibaultLeveau/infinite_app_builder/issues/14) delivers
mandatory GitHub/SSH connections for new projects, a bounded remote folder browser,
dynamic repository filtering and real explicit repository creation by name and
visibility. Migration 0006 preserves existing projects and adds source snapshots
and operation results. [ADR 006](decisions/006-project-sources.md) records the scope.
Existing Apps need the narrow Repository creation permission only for creation;
selection and existing publishing remain available. No clone or live execution is
implied. Personal account authorization and real repository creation are not inferred
from synthetic checks; the issue records actual verification and rollout limits.
