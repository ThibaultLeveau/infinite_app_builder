# ADR 006: explicit project source selection and repository creation

- Date: 2026-12-03
- Status: accepted scope requested by Thibault
- Tracking: [issue #14](https://github.com/ThibaultLeveau/infinite_app_builder/issues/14)

## Request and decision

Thibault explicitly requested easy remote SSH folder selection, dynamic GitHub
repository selection or creation using name and visibility, with mandatory GitHub
and SSH configuration. This extends the available operations in ADRs 004 and 005;
their historical scope remains unchanged. It introduces no new architectural,
authentication, storage-system, service, isolation or deployment boundary.

Reuse the existing PostgreSQL connection queue, generation fences, publisher,
connector, protected credential volumes, versioned APIs and operator/CSRF controls.
Persist per-job sanitized results and per-project verified target snapshots in an
additive migration. Fixed SSH probes browse within the configured root without
executing repository code. GitHub discovery uses read-only tokens. Explicit
creation uses the narrowly scoped `repository_creation: write` permission and
creates an empty repository under the connected account. Existing publishing
permissions and repository-scoped tokens remain unchanged.

Both connections must be verified before browsing/creation. A project save checks
recent completed source evidence against current connection generations and exact
selections in the same transaction as its retry receipt. Existing projects are
preserved. Their metadata does not become verified implicitly.

## Alternatives and consequences

Free-text paths/repositories alone cannot provide easy selection or verified
identity. HTTP provider calls would mix scheduling and credentials into the web
process. A separate service or personal token would add an unnecessary boundary.
The existing queue and two credential owners already support the needed work.

New App registration requests the minimal creation permission; existing Apps may
opt in through GitHub without losing selection/publishing access. An attempt
checkpoint precedes external creation, and duplicate account/name requests are
blocked after an attempt. If the result is uncertain, the operator refreshes
repository discovery and checks GitHub. No automatic external rollback occurs.

Repository creation is immediate when its button is pressed; cancelling a project
form does not delete it. No remote directory creation, clone, push, live target
execution, autonomous publication or deployment follows a project save. Listing
bounds, evidence expiry, backup/restore and API contracts are documented in the
affected guides. Actual checks and deployment evidence belong to issue #14.
