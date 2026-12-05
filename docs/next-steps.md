# Next steps

The current implementation is the approved single workflow from issue #56 and
ADR 009: a project objective, Marche/Arrêt, next-feature planning, native Codex Goal
at extra-high reasoning, isolated verification, trusted GitHub merge, fixed SSH
static deployment, then immediate repetition. There is no local time, token, call,
correction or successful-cycle delay budget.

Issue #62 adds one operator priority for the next new cycle. Save, replace or
clear it from the project page or `/api/v1/projects/{id}/next-loop-priority`,
including while running. The scheduler consumes it atomically at cycle creation;
planning and the native Goal retain the original topic through recovery. Existing
cycles continue unchanged. Migration 0012 is additive and preserves active work.
The operator will test live prioritization; do not start a target or populate a
real project's priority merely to demonstrate this feature.

Issue #64 removes full source/candidate transfers from progress displays,
scheduler checks and lease renewal. Usage and command snapshots update only their
own context field in PostgreSQL. Release history uses completed job receipts so
the database does not decompress old source snapshots for status. Existing Goals,
files, release receipts and pending priorities are preserved. This addresses
database work that caused intermittent workspace failures as release history
grew; host CPU contention can still slow isolated browser tests and must be
diagnosed separately.

The same investigation found repeated RSA mailbox validation consuming CPU even
with projects stopped. Credential owners now reuse the validated key while still
checking file permissions and key replacement on every read. Hostinger CPU-credit
limits can persist after this load is removed; a successful application deploy
does not establish that the provider has restored CPU capacity.

Connections and their dedicated credential volumes survive the reset. Migration
0011 deliberately removes old project/workflow data; the old target's active code
was archived then removed. Recovery backups are protected under `.deployment` and
must not be committed or deleted. Earlier migrations and ADRs remain historical.

Start the next request by reading the current README, architecture, technical,
design, deployment and ADR 009 guides. Do not restore the retired workflow catalog,
chats, fixture graph or multi-role schemas. Follow the issue/branch/checks/review/
CI/merge/deployment process in AGENTS.md. Keep follow-ups to #56 in that issue until
its acceptance evidence and delivery are complete.

Actual checks, real provider runs, release links and deployment revisions belong
in the delivery issue. Synthetic protocol tests do not establish that a real
model has completed a feature. Report any pending verification honestly.
