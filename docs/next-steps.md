# Next steps

## Active request: five templates and continuous improvement

[Issue #16](https://github.com/ThibaultLeveau/infinite_app_builder/issues/16) tracks
Thibault's objective: five templates, including application objective →
orchestrator → analysis → GitHub issue → branch/development/tests/PR → merge →
server deployment → repeat until paused. Configuration alone is not completion.

The branch implements [five template recipes](workflow-templates.md), their API
catalog, saved objectives and the approved static application workflow. Migration
0007 extends loop settings; 0008 adds development loops, cycles and leased jobs.
The existing worker schedules bounded cycles, the connector generates validated
Codex outputs, the runner executes isolated Node/browser checks, the publisher
checks the exact PR commit and merges, and the connector applies the fixed SSH
release recipe. Continuous improvement repeats; the other templates run one cycle.

Thibault explicitly approved this architecture. [ADR 007](decisions/007-continuous-development.md)
records the decision; do not ask for it again. The selected real target is the
separate empty repository `ThibaultLeveau/beauf_land`: a browser game where a man
mows his garden. The selected server directory is `/home/deploy/projects/beauf_land`
and its public origin is `https://beauf.thibault-leveau.com`.

The initial implementation was merged in PR #17; PR #18 accepts read or write
grants for check/status reads while keeping issued tokens restricted to read.
Beauf Land's configuration, DNS/TLS and installed GitHub permissions are verified.
Its first real cycle initialized the empty repository, completed Codex planning
and analysis, and created issue #1 with a dedicated branch. Development then hit
the retained-event limit before completing. The streaming follow-up discards
redundant fragments and separates bounded protocol traffic from final output.
Reconcile that cycle after deployment, retaining its issue, branch and budgets.
The game has not yet been published or deployed; release and repeat-cycle
verification remain outstanding.
Consult issue #16 for current permissions, checks, review, PR/CI, deployment and
application-cycle evidence. Do not claim a running autonomous workflow until it
has executed and deployed the selected target.

## Existing delivery and operation

- Repository: <https://github.com/ThibaultLeveau/infinite_app_builder>
- Workspace: `/home/deploy/projects/dev.thibault-leveau.com`
- Site: <https://dev.thibault-leveau.com>
- Guides: <https://dev.thibault-leveau.com/documentation/>

Read `AGENTS.md`, README, architecture, technical guide and relevant ADRs before
changes. Issue/PR evidence is authoritative for verification and deployment.
`.deployment/current-revision`, image labels and the status API identify the
running release. Production never uses the editable working checkout.

The workspace retains projects, folders, saved chats, provider connections,
operator-reviewed GitHub publishing and the concurrent fixture workflows with
a live graph. Fixture agents remain deterministic and their draft publications
simulated. Real Git commits and subprocess checks are explicitly distinguished
from real external publication. Every business operation has a versioned API.

Provider onboarding uses the dedicated connector and publisher credential
volumes. GitHub credentials belong only to the publisher; Codex/SSH credentials
belong only to the connector. Project sources require verified GitHub/SSH
connections, with bounded read-only folder browsing and explicit empty repository
creation. ADRs 004–006 record these delivered boundaries. No developer's personal
credentials or unrelated target are adopted implicitly.

## Current limits

The first real recipe accepts regular bounded UTF-8 static web source, Node tests
and a fixed browser verification contract. It does not execute target install,
build or deployment scripts, support a backend/database, or accept arbitrary SSH
commands. Other stacks, public preview environments and additional trust/service
boundaries need a separate approved design. Global `mode=live` remains invalid;
explicit per-project Development controls activate only the approved recipe.

Saving loop preferences reports `execution_enabled=false` because saving does
not start a workflow. Project concurrency applies across fixture and static jobs.
Development captures cycle limits and failure policy at each cycle start;
connection/repository changes fence later effects. Ambiguous publication or
release outcomes stop for reconciliation instead of blindly repeating writes.
Pause stops new stages while an in-flight stage may finish; deadlines continue.

Chats save user messages only. The fixture run name labels fixed scope, not an
arbitrary natural-language task. Model review is an automated review and must not
be described as independent human review. CI and GitHub protection remain enforced.

All records and evidence are retained indefinitely. Deletion/archive, nested
folders, multiple SSH hosts, fixture run-list pagination beyond the latest 100,
event retention policies and automated off-host backups remain future work.
Database backups include the development tables; credential archives and target
release folders require their own protected backups. See [deployment](deployment.md).

## After the requested verification

Use actual Beauf Land cycles and operator feedback to choose the next focused
slice. Do not infer authorization for the entire [milestone brief](reference/milestone-1-brief.md)
or silently adopt another existing application. Follow the normal issue, branch,
checks, review, CI, merge and deployment workflow for every platform change.
