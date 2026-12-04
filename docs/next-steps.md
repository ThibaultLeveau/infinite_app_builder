# Next steps

## Complete repairs instead of repeated partial corrections

[Issue #54](https://github.com/ThibaultLeveau/infinite_app_builder/issues/54)
addresses Beauf Land cycle 15: attempts 4 and 5 reported 61 passing tests and two
failures whose middle-of-log details were discarded; correction assignments also
restricted edits to tests/docs and repeated an obsolete 30-second watchdog.

Failed checks now go straight to one owner of the whole candidate. Codex receives
bounded failure blocks and recent repair history, can repair related production,
tests and docs together, and uses the current verifier limits. Initial parallel
work remains bounded and disjoint. An unchanged candidate is rejected with a
concrete Attention reason and remains available for explicit reconciliation. Verification and release
gates remain mandatory; this is not a guarantee of success in one model call.
No migration or architecture boundary changes. The issue records actual tests,
self-review, deployment and the separately verified Beauf recovery.

## Feature delivery without project budget interruptions

[Issue #52](https://github.com/ThibaultLeveau/infinite_app_builder/issues/52)
addresses repeated runtime exhaustion and unshipped outcomes. Projects can explicitly
remove cycle time, model-call and correction limits without discarding candidates,
usage or history; other projects remain bounded. Pause, Stop, isolation, provider
constraints and release checks remain in force. Static verification allows longer
feature journeys with a 180-second Node watchdog and 300-second container watchdog.

New continuous cycles classify the intended capability and discovery path. Optional
maintenance proposals return to analysis before issue creation; explicit decisions
and evidenced critical defects take priority. Existing in-flight scopes stay valid.
Migration `0010_optional_cycle_limits` preserves historical records. The request is
a DevLoop engine correction, not a manually implemented target feature. See the
issue for actual checks, self-review and deployment evidence.

## Development token limits removed

[Issue #48](https://github.com/ThibaultLeveau/infinite_app_builder/issues/48) removes
cycle and individual-call token caps, including legacy saved limits. Usage remains
visible and cumulative; parallel calls no longer reserve tokens. Automatic retries
and explicit reconciliation ignore token consumption while retaining deadlines,
model-call/revision limits, cleanup, concurrency and release gates. Settings omit
the token control; the API keeps deprecated compatibility fields. No migration,
service or credential-boundary change. Historical stops remain preserved, and
paused/stopped/Attention loops are never restarted by rollout. Earlier milestone
budget descriptions below record the policy at that time, superseded by this change.

## Broad outcomes and project architecture

[Issue #46](https://github.com/ThibaultLeveau/infinite_app_builder/issues/46)
reduces development to at most three concurrent Codex turns. Assignments prefer
one complete autonomous outcome, including integration and meaningful tests;
independent outcomes may use up to three developers. The ceiling applies to legacy
saved limits and queued batches without deleting work or rewriting history.

Each new cycle prioritizes missing project architecture and root `AGENTS.md`.
The plan documents actual technologies, rationale, file structure, module ownership,
interfaces and verification. Existing architecture Markdown and scoped `AGENTS.md`
files guide every role; a missing guide cannot be skipped by an idle analysis or
a passing model verdict. Foundation work accompanies the selected visible outcome
when feasible. Existing in-flight releases retain their original guidance contract;
the next cycle adopts the requirement. Paused/stopped projects stay inactive.
No service, migration, trust boundary or target stack changes. See the issue for
actual checks, self-review and rollout evidence.

## One visible release per development cycle

[Issue #47](https://github.com/ThibaultLeveau/infinite_app_builder/issues/47)
keeps each accepted change focused on one verified release. Internal build/correction
attempts belong to the same cycle; no new improvement starts before deployment
succeeds. Development shows the last verified release independently of the latest
30 attempts, the current delivery state, the build-attempt limit and the last
concrete blockers. Idle/cancelled/blocked cycles do not count as releases.

Review separates blocking findings from bounded optional `follow_ups`. Only the
latter may be deferred, and the next cycle receives suggestions from the most recent
verified delivery. Required acceptance, security, accessibility, actual regressions,
tests and release gates still block. Planning must use evidence the verifier can
collect; correction roles retain the accepted scope and saved blockers even after
old verification is invalidated. Node timeouts now retain bounded partial diagnostics
and candidate-mutation failures name the affected files. No timeout or partial image
can count as passing evidence. Existing budgets and explicit recovery remain intact.

This uses existing cycle JSONB, projections and services; no migration or boundary
change. Issue #47 records verification and rollout; this guide is not a live target
release log.

## Robust Codex turn completion

[Issue #44](https://github.com/ThibaultLeveau/infinite_app_builder/issues/44)
replaces the assumption that one final notification equals one answer. DevLoop
waits for successful completion of the requested thread and turn, resolves repeated
items and equivalent answers, and accepts split JSON only when the complete role
contract validates. Conflicting proposals never advance a stage. Missing or invalid
completed answers use the existing two automatic retries (30 seconds, then two
minutes), with all reported usage charged and the original cycle limits intact.
Tool attempts, account problems, protocol violations and size limits still stop.

This hardens the existing goal-driven workflow and tools-disabled role calls; it
does not introduce a separate native Codex goal scheduler or persistent chat runtime.
The connection test verifies its exact requested response. No migration, new service,
credential or execution boundary is added. Existing interrupted cycles retain their
candidate, successful peer outputs and history; reconciliation uses the existing
explicit action and eligibility checks. See the issue for actual rollout/recovery
results and the technical guide for the full completion contract.

## Animated application development graph

[Issue #41](https://github.com/ThibaultLeveau/infinite_app_builder/issues/41)
turns Development into a live graphical path through planning, preparation,
parallel development, verification/review and release. Moving signals represent
actual running jobs; pause, disconnection and reduced motion stop animation.
Inspectors retain stage evidence, assigned files, job history and release links;
cycle history and collapsed usage/objective sections keep the main view focused.
Polling preserves selection, open disclosures and keyboard focus. New revisions
invalidate prior downstream passes while preserving historical jobs. The view
uses existing snapshots, Jinja and local CSS/JavaScript/SVG with no migration,
framework, service or execution-policy change. See the issue for checks,
self-review and deployment evidence.

## Automatic recovery from temporary Codex failures

[Issue #38](https://github.com/ThibaultLeveau/infinite_app_builder/issues/38) keeps
an active development cycle running when a Codex response times out, its stream
closes unexpectedly, or a failed turn reports a recognized temporary HTTP error.
Codex response timeouts are disabled by default, including for existing project
configurations. An optional per-project duration (1–1,440 minutes) is available
in Development and the versioned API, pinned with each cycle. Long reasoning
turns remain subject to the original cycle deadline, model-call limits and cancellation.
The interrupted job retries after 30 seconds, then 2 minutes, without asking the
operator to intervene. Successful peer jobs and the saved candidate remain intact.
Retries stop after two attempts or earlier when the original cycle limits or
execution fences prevent continuation. Account-access, quota, invalid output and
tool-policy errors still require attention; a timeout alone is not an access error.

Retry history and due times use existing PostgreSQL job fields; no migration or
architectural boundary changes. Paused/stopped workflows remain paused/stopped.
Existing Attention states require the existing explicit reconciliation operation;
this release does not silently restart historical or exhausted work.

## Clear workspace and project navigation

[Issue #37](https://github.com/ThibaultLeveau/infinite_app_builder/issues/37)
separates the sidebar's project list, recent conversations and global tools.
Every project page shares six labeled destinations with a current-section state.
Conversations and their folder filters have a dedicated page; the overview puts
recent conversations before deliveries. Settings groups General, Loop settings
and explicitly labeled Fixture runs, separating the bundled demo from real
application Development. Mobile navigation has a labeled Menu button and visible
project links; documentation shares the selected treatment and sidebar width.
Existing URLs and legacy folder links remain usable. This is a presentation change
within Jinja/CSS and existing read APIs, with no migration or execution-policy change.

## Project changelogs and proactive development

[Issue #35](https://github.com/ThibaultLeveau/infinite_app_builder/issues/35) adds
three recent updates to every project overview and a paginated **Changelog** with
dates, user-facing benefits, how-to-try steps and application/PR links. Only
verified successful deployments appear. Earlier deliveries retain their scope
titles with explicit historical summaries; failed, idle, pending and fixture work
is excluded. The versioned read API shares the same projection.

Continuous-improvement prompts now seek substantive, discoverable capabilities,
compare alternatives, preserve the complete selected experience and require proof
of its user journey. The last ten verified releases reach every role separately
from recent attempts to avoid repeating shipped work. Operator decisions and
critical defects take priority. New passing reviews must provide bounded release
notes; old cycles remain compatible. Notes use existing PostgreSQL cycle JSONB,
with no migration or service/credential boundary change. Explicitly started
workflows keep their existing repetition, budgets and release gates; browsing
history never starts a stopped or paused project. See the issue for actual checks,
review and deployment evidence; this document is not a live execution log.

## Explicit reasoning and larger bounded cycles

[Issue #33](https://github.com/ThibaultLeveau/infinite_app_builder/issues/33)
raises the default cycle token budget to 3,000,000, configurable up to 10,000,000.
The 1,000,000-token per-call cap, cumulative charging and parallel reservations
remain enforced. Development settings now pin an explicit reasoning effort for
every role, defaulting to Extra high (`xhigh`) on new saves. The connected Codex
model is preserved; Beauf Land already selected `gpt-6-astra`. Unsupported model
or effort selections stop explicitly, without falling back. Saved and historical
cycle settings are visible in HTML/API. Existing cycles retain their original
limits, usage and model-default behavior. Stopping and saving prepares the next
cycle; it does not start target work. No schema migration or new boundary.

## Development interruption diagnostics

[Issue #31](https://github.com/ThibaultLeveau/infinite_app_builder/issues/31) fixes
the generic “Execution stopped or access changed” message emitted for token-budget
stops. The five observed occurrences were budget overruns, with verified provider
connections still intact. Cycle and individual-call reasons now identify their
reported consumption and limit; the page shows cycle usage against its limits.
Recovery controls share server eligibility with the API: an exhausted cycle uses
explicit saved-candidate continuation when eligible, otherwise stop/start, while
reconciliation requires remaining time/budget and completed cleanup. Existing
active budget stops are relabeled from their persisted evidence without restarting
work, discarding the candidate, changing limits or rewriting terminal history.

## Delivered: parallel development, operator decisions and 3D Beauf Land

[Issue #23](https://github.com/ThibaultLeveau/infinite_app_builder/issues/23) tracks
Thibault's request for immediate cycles, up to five concurrent developers, a polished
third-person 3D Beauf Land and priority decisions from project conversations.
PRs #24–#29 delivered and deployed the platform implementation, including
migration `0009_parallel_decisions`. See [ADR 008](decisions/008-parallel-decisions.md).

At that milestone a cycle could assign up to five disjoint file sets to concurrent
developers. Their
outputs are combined for one verification/review/release sequence. Successful
continuous-improvement cycles can restart with zero delay; an analysis finding
no useful change still uses the configured idle recheck. Global and project
capacity limits, token reservations and release gates remain enforced. Five real
Codex developer turns were observed concurrently and completed after validating
the connector's 512-task limit under live generation. Static WebGL checks use a
separate 256-task limit; the unchanged 3D candidate exceeded the former 128-task
cap. Development turns now have a twenty-minute bound (issue #38), and long verification reports
retain early failures and final totals. Cycle budgets and release gates still apply.
Localized developer repairs can use bounded exact text replacements; the trusted
workflow reconstructs and checks the complete candidate before verification.
After a bounded unpublished cycle is exhausted, **Continue saved candidate** can
request a fresh bounded cycle without discarding its code. The repository base,
operator decisions and target must still match; previous costs/findings remain
recorded and all release checks repeat. This requires an explicit operator action.

New conversations and messages can save operator decisions; their append-only
revisions are stored in PostgreSQL and rendered as `DECISIONS.md` in target
candidates. The latest operator direction takes precedence over analysis.
Decision changes fence unpublished obsolete work; a release whose merge has
already started completes reconciliation before the next direction is applied.
Notes can opt out of decisions, and saved chats do not invent assistant replies.

**The third-person 3D game is live at <https://beauf.thibault-leveau.com>.**
Cycle 10 completed the retained candidate through isolated checks, automated
review, [target PR #12](https://github.com/ThibaultLeveau/beauf_land/pull/12), merge
and verified SSH/HTTPS deployment of
`e35def3b2cd80a028b9eaffdbd051c608129ab9f`. The shaded WebGL garden has a following
rear three-quarter camera that keeps the gardener and mower recognizable,
visible cut grass, keyboard/touch controls, completion and replay.

All 50 behavioral tests and generic browser journeys at 320/768/1440 passed.
Six actual captures covered initial desktop/mobile views, forward mowing and
the generic widths; automated review and delivery self-review inspected them.
Review findings about mower visibility, blur-test coverage and documentation
were corrected before publication. No independent human review is claimed.
The 15 public files matched the tested candidate byte for byte, including
`DECISIONS.md` generated from PostgreSQL decision revision 2. Issue #23 retains
the exact digest, timings, publication gates and deployment evidence.

Five real developers completed concurrently during the initial 3D implementation;
four worked concurrently on the later framing correction. That delivery configured
Beauf Land with five developer slots and zero successful-cycle delay; issue #46 now
caps effective parallelism at three. Smaller repairs use fewer
jobs when their file ownership cannot usefully be split. Bounded failures and
idle rechecks still apply; the Development page is the source of live loop state.

## Delivered: five templates and continuous improvement

[Issue #16](https://github.com/ThibaultLeveau/infinite_app_builder/issues/16) tracks
Thibault's objective: five templates, including application objective →
orchestrator → analysis → GitHub issue → branch/development/tests/PR → merge →
server deployment → repeat until paused. Configuration alone is not completion.

The deployed platform implements [five template recipes](workflow-templates.md), their API
catalog, saved objectives and the approved static application workflow. Migration
0007 extends loop settings; 0008 adds development loops, cycles and leased jobs.
The existing worker schedules bounded cycles, the connector generates validated
Codex outputs, the runner executes isolated Node/browser checks, the publisher
checks the exact PR commit and merges, and the connector applies the fixed SSH
release recipe. Continuous improvement repeats; the other templates run one cycle.

Thibault explicitly approved this architecture. [ADR 007](decisions/007-continuous-development.md)
records the decision; do not ask for it again. The selected real target is the
separate repository `ThibaultLeveau/beauf_land` (empty when selected): a browser game where a man
mows his garden. The selected server directory is `/home/deploy/projects/beauf_land`
and its public origin is `https://beauf.thibault-leveau.com`.

The implementation was merged in PR #17; PR #18 accepts read or write grants
for check/status reads while keeping issued tokens restricted to read. PR #19
handles bounded Codex streams without retaining redundant fragments. GitHub
installation permissions, DNS and TLS have been verified.

**Beauf Land is playable at <https://beauf.thibault-leveau.com>.** The first real
cycle created target issue #1 and PR #2, merged revision
`9c8ba67a2bb39fecd8c67dcd2e0dab955dfea63f`, and verified its SSH deployment and
public HTTPS content. Eight behavioral tests and generic browser checks passed.
Additional isolated browser journeys on byte-matched public files verified
keyboard hold/release, the entire 192-square lawn, victory and replay at
320/768/1440px, plus touch hold/release at 320px.

The next cycle started automatically and selected four-direction gardener/mower
orientation. Its review exposed missing base context; model roles now receive
all original changed-file contents against the pinned base, including changes
from earlier attempts. They also receive the existing isolated test capabilities
and their limits. Actual generic and feature screenshots now reach review as
bounded image inputs; binary payloads are omitted from operator snapshots. The
second cycle's original attempts exhausted their budget while visual evidence
was unavailable; that history and its unmerged branch are preserved. Missing
evidence remains a review finding and cannot authorize release. Subsequent cycles
start from the last deployed source and retain their own fresh, explicit bounds. Consult [issue #16](https://github.com/ThibaultLeveau/infinite_app_builder/issues/16)
and the project's Development page for subsequent cycle, release and maintenance
state; this guide is not a live execution log.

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

Chats save user messages; new operator decisions guide development without
inventing AI replies. The fixture run name labels fixed scope, not an
arbitrary natural-language task. Model review is an automated review and must not
be described as independent human review. CI and GitHub protection remain enforced.

All records and evidence are retained indefinitely. Deletion/archive, nested
folders, multiple SSH hosts, fixture run-list pagination beyond the latest 100,
event retention policies and automated off-host backups remain future work.
Database backups include the development tables; credential archives and target
release folders require their own protected backups. See [deployment](deployment.md).

## Further work

Use actual Beauf Land cycles and operator feedback to choose the next focused
slice. Do not infer authorization for the entire [milestone brief](reference/milestone-1-brief.md)
or silently adopt another existing application. Follow the normal issue, branch,
checks, review, CI, merge and deployment workflow for every platform change.
