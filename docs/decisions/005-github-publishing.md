# ADR 005: operator-reviewed GitHub publishing

- Date: 2026-12-03
- Status: accepted by Thibault: **“Approve real publishing”**
- Tracking: [issue #9](https://github.com/ThibaultLeveau/infinite_app_builder/issues/9)

## Decision and approval

Thibault clarified that his app must create real issues, commits and PRs, and
approved the proposed trusted publisher with a separate GitHub credential store.
This extends ADR 004 without rewriting its connection-only decision.

The existing publisher now owns GitHub App onboarding and all GitHub credentials.
Its private volume is separate from the Codex/SSH connector volume and is never
mounted into web, worker, runner or target jobs. Each service has its own encrypted
callback mailbox and heartbeat. GitHub App permissions are contents, issues and
pull requests write, plus metadata read. Discovery uses a read-only token; each
publication token is limited to one explicitly selected repository and the
permissions needed for the action. No personal credentials are imported.

Operators prepare an issue or a bounded set of text-file changes, review the
persisted request, then explicitly publish. HTML and versioned API use the same
application service, access/CSRF checks, optimistic versions and atomic receipts.
The publisher performs provider calls outside transactions. PostgreSQL owns
intent, ownership, leases, checkpoints and sanitized results. A unique branch and
operation marker support recovery. An ambiguous issue/PR creation is reconciled
by reading GitHub; if its outcome cannot be established, it remains visible for
operator attention and is never blindly repeated. Reconciliation may complete
remaining steps only when the stored checkpoints establish safe progress.

Commits go to a fresh `devloop/<operation UUID>` branch, based on the verified
base commit. PRs are drafts. No default-branch update, force push, merge, repository
creation, workflow-file write or target deployment is implemented. GitHub Actions
configured in the selected repository may run on its normal push/PR events.
No code executes in the publisher. AI code generation and autonomous live runs
remain separate; the submitted text is what gets published.

## Alternatives and consequences

Granting write permissions without working actions would not meet the request.
Sharing the connector's credentials would expose publication access to Codex
processes. A separate new service or external vault is unnecessary because the
trusted publisher already exists. The chosen design adds one protected volume,
a small durable publication entity and explicit recovery/backup procedures.

Existing read-only GitHub setup is invalidated and must be reconnected through
the new publisher. Credentials are not silently copied between trust domains.
The connector deletes its obsolete GitHub auth files on startup; protected
pre-deployment backups retain the prior state. Codex/SSH sign-ins are preserved.
