# ADR 008: parallel developers and operator project decisions

- Date: 2026-12-04
- Status: requested scope, within the existing approved boundaries
- Tracking: [issue #23](https://github.com/ThibaultLeveau/infinite_app_builder/issues/23)

Thibault requested immediate continuous development, four or five simultaneous
developments, a polished third-person 3D direction for Beauf Land, and project
conversations that maintain decisions with higher priority than analysis agents.

Reuse the services, PostgreSQL, static recipe, credential owners and isolation of
ADRs 003–007. One pinned cycle per project and serialized publication/release stay
in place. A structured partition assigns disjoint files and explicit shared
interfaces to up to five separately leased developer jobs. All results combine
before isolated verification, model review and existing GitHub release gates.
No developer receives publisher credentials or can authorize a release. This adds
no framework, storage system, service, authentication or deployment boundary.

Operator decisions are immutable PostgreSQL document revisions, optionally linked
to the originating chat message. New conversation messages are decisions by
default; the operator can save a note instead. Existing messages are not migrated
into decisions. The current document may be consolidated explicitly, retaining
all revisions. The trusted workflow writes its exact Markdown to `DECISIONS.md`
before checks; models cannot edit that file. All roles receive the pinned operator
document, ahead of the objective, analysis and repository suggestions. Newer
operator requests resolve conflicts with earlier requests; no request changes
server authorization or execution policy.

A decision change fences old claims and running model/check work; cleanup retains
occupied slots. A running loop starts fresh when obsolete work has settled.
Once merge authorization is durably checkpointed, finish or reconcile that release
before using new decisions in the next cycle. An already sent remote operation
cannot be recalled. Paused/stopped loops remain paused/stopped.

The connector runs up to five Codex turns and one SSH operation. Provider setup
stays exclusive with turns for that provider. Codex and isolated checks share
fixture global/project capacity. Each model claim reserves part of the remaining
cycle token budget; reported usage is charged even when it exceeds its allocation.
The whole process group is terminated before releasing a cancelled slot. Codex
children inherit the connector's credential-volume lock, preventing a replacement
connector from releasing old slots while those children survive.

Success delay may be zero: the existing worker schedules immediately on its next
poll, without an artificial cooldown. Real generation, verification, release gates,
capacity waits, idle backoff and failed/ambiguous stages remain bounded and visible.
Software WebGL in the existing isolated browser supports 3D verification without
host GPU access, a new engine dependency or a target backend.

Independent concurrent cycles would require integrating stale repository bases and
conflicting releases. Partitioning within one cycle provides real parallel
implementation with one tested candidate. Storing decisions only in Git or a
browser would race workflow claims and lose the transactional operator priority.

Issue #23 records actual checks, review, deployment and real target evidence. This
decision is not itself proof that a release or five concurrent calls have occurred.
