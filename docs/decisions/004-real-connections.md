# ADR 004: guided real provider connections

- Date: 2026-12-03
- Status: accepted by Thibault in the request conversation
- Tracking: [issue #9](https://github.com/ThibaultLeveau/infinite_app_builder/issues/9)

## Approval and scope

Thibault requested easy, professional onboarding for real GitHub, Codex and
Remote SSH integrations. He explicitly answered **“Approve the proposed
architecture”** to the dedicated connection service and protected credential
storage proposal, and selected **“Real connections and verification”** rather
than expanding this delivery to coding runs and draft PRs.

This extends ADRs 002 and 003; their historical decisions remain unchanged.

## Decision

Keep the current web framework, PostgreSQL, operator gateway, CSRF, isolated
fixture runner and separate publisher. A new unprivileged connection service
executes bounded provider operations from a durable PostgreSQL queue. HTTP
handlers only validate, queue and render. The service has provider network access
and a dedicated credential volume, with no host home or Docker socket. Neither
the web, fixture jobs nor publisher receives this volume.

Use a private, read-only GitHub App registered through a prefilled manifest.
Verify installations through GitHub's authenticated API; callback installation
identifiers are never trusted. Discover accessible repositories and explicitly
select one. This App has no publication permissions.

Use a pinned Codex app-server with its own credential home and supported ChatGPT
device login. Verify the account, list models, and offer an explicit bounded
response check with a fixed prompt and tools disabled. The check consumes account
usage and never operates on a target checkout. Personal developer credentials
are never imported. No arbitrary chat execution is added.

Generate a dedicated SSH key and provide a copyable authorization command. Pin
the host key against a fingerprint obtained through a trusted channel before
authentication. Disable forwarding and personal SSH configuration. Run only a
fixed, bounded workspace probe. An SSH connection does not authorize or isolate
target execution. The operator must explicitly select every host and path.

Provider credentials stay in mode-600 files under a mode-700 service volume.
PostgreSQL stores profiles, operation receipts, leases and sanitized evidence.
Short-lived device login challenges are available only through authenticated
setup views and expire; they are excluded from ordinary status responses and
idempotency receipts. GitHub callback codes cross the queue in an encrypted
mailbox addressed to the connection service. The web has only its public key.
Consumed/expired challenges and encrypted inputs are cleared. Logs never include
provider output, callback query strings, tokens or private keys.

Configuration and verification have separate states. A successful account check
does not imply model access, repository selection, or live execution. Verification
expires and can be repeated. Cancellation/disconnection fence older operations;
restarts never invent successful results or silently restart sign-in.

## Alternatives and consequences

Credential references retain the current manual provisioning burden. Token/API
key forms move permission handling to the operator. A hosted secret vault or a
new frontend framework adds unnecessary infrastructure. The accepted dedicated
service keeps provider calls and credentials away from HTTP and target execution,
but requires protected credential backups, rotation and recovery procedures.

The operator must personally authorize GitHub and ChatGPT and install the SSH
public key on a selected server. No existing account, repository or server is
implicitly adopted. Setup has real external effects only at those explicit steps.
Fixture workflows remain available and clearly labeled; autonomous live coding,
publication, merge and target deployment remain outside this decision.
