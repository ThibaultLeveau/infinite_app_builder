# Workflow templates

Five templates turn a saved application objective into a bounded development cycle.
Open **Workflow templates**, choose a project and inspect the instructions before
saving. **Development** configures the target and explicitly starts execution.

| Template | Intended result | Repetition policy |
| --- | --- | --- |
| Continuous improvement | A substantial, discoverable feature that advances the objective, or a justified priority fix | Reanalyse after each verified deployment, until paused |
| Feature delivery | One complete user-facing feature | Stop after verified delivery |
| Bug repair | A defect fixed with a regression test | Stop after verified repair |
| Quality and tests | A meaningful reliability or maintainability improvement | Stop after verified delivery |
| Performance improvement | A measured improvement against a reproducible baseline | Stop after verified delivery |

## Configure and start

1. Verify GitHub, Codex (including its response test) and SSH in **Settings**.
   The GitHub App needs contents/issues/pull requests write, metadata read, and
   **Checks** and **Commit statuses** read-only. Existing installations must approve
   those additional read permissions. Repository creation is needed only to create
   a repository, not to develop in an existing one.
2. Select a separate target repository. DevLoop itself is never an application target.
3. Choose a template in **Settings → Loop settings**, enter the **Application objective** and
   optional instructions, then save. Previewing another template preserves these
   fields. Template versions are pinned; version 1 is currently supported.
4. Set maximum revisions and minutes per cycle. Uncheck **Stop on a failed check**
   to allow verification/review findings to return to development within that limit.
5. In **Development**, save the application folder, unused loopback port and public
   HTTPS origin. The folder must be a separate child of the verified SSH workspace.
   Provision DNS/proxy routing and a lingering systemd user manager first; see
   [deployment](deployment.md#static-application-release-recipe).
6. Set one to three simultaneous developers, model-call limits, the delay
   between completed cycles (zero for immediate repetition), and idle backoff.
   Saving these settings starts no work. **Start workflow** explicitly permits
   real issues, commits, PRs, protected merges and deployment to this target.

The first recipe supports bounded static HTML/CSS/JavaScript applications, including
browser games. It does not install target dependencies or execute target code on
the SSH server. Maximum source size is 150 regular UTF-8 files / 1 MB, with 64 KiB
per file. Hidden files, executable modes, submodules, symlinks, workflow/deployment
scripts and reserved `_devloop` paths are rejected. An empty repository receives
one fixed README initial commit so subsequent changes can use branches and PRs.

## How a cycle works

```text
Operator decisions + saved objective and limits + pinned repository revision
  → Codex orchestrator plans the cycle
  → Codex analysis selects a justified feature/fix
  → trusted publisher creates a real issue and branch
  → partition into disjoint file assignments when parallel developers are enabled
  → one to three Codex developers return validated text changes
  → combine changes and generate the authoritative DECISIONS.md
  → isolated JavaScript tests and browser checks
  → Codex review of source, verification evidence and user-facing release notes
  → publisher creates a PR from the verified candidate
  → exact-head GitHub checks, reviews and branch protection
  → protected merge → fixed SSH release
  → revision, source digest, local readiness and public HTTPS checks
  → project changelog → next bounded cycle, or completion for a single-delivery template
```

Codex uses the connected model through the existing connector. Development
settings select a reasoning effort for every role, defaulting to **Extra high**
(`xhigh`) on new saves. GPT-6 Astra supports this selection; other models must
advertise support in the connected catalog or the stage stops with an explanation.
The page shows the saved model/effort and each cycle's pinned values. Source is untrusted
prompt context; tools and target execution in the model process are disabled.
Only deterministic application logic decides whether a stage may advance. The
publisher's repository-scoped GitHub token never reaches Codex or target code.

For continuous improvement, analysis selects a substantial feature by user value,
novelty, feasibility and risk. It compares alternatives briefly when the choice is
uncertain and defines the complete journey: where
a returning user finds it, how they use it and what proves the outcome. It should
not default to cosmetic edits or refactoring when a valuable feature is feasible.
Explicit operator priorities and proven critical defects can take precedence.
The focused repair, quality and performance recipes retain their own purpose.

Every role receives the latest ten verified releases, separately from the last
five attempted cycles, plus current budget usage. Developers implement the
accepted experience and reviewers require feature-specific proof, including visual
evidence for visual claims. Passing reviews in new cycles must include bounded
plain-language notes: title, benefit, category and how to try the actual change,
in the application's language. Notes are published in the project's changelog
only after deployment succeeds. These prompts guide selection; they cannot
guarantee that every cycle succeeds or override operator decisions and release policy.

Tests run in a disposable, unprivileged container with no network, host mounts,
credentials or Docker socket. The fixed verifier runs JavaScript syntax checks,
Node's built-in `*.test.mjs` behavioral tests and Chromium journeys at 320, 768
and 1440 pixels. It checks loading, local resources, main content, keyboard/touch
controls, overflow and browser errors, and verifies that tests did not change the
candidate. Screenshot hashes and bounded command evidence are retained. The model
review is explicitly a model review; it is not an independent human approval.

GitHub checks and statuses must succeed on the published head. Requested changes,
pending checks and required approvals wait; failures stop the cycle. DevLoop never
bypasses repository protections or force-pushes. A changed base/head or a merged
tree different from the tested candidate blocks deployment. Repositories without
external CI still require the isolated checks and model review.

## Progress and recovery

The **Development** page presents durable stage state as an animated graph,
including each parallel developer. Select nodes for evidence and release links;
use Cycle history for prior cycles and Cycle details & usage for budgets. See
[the graph guide](usage.md#follow-application-development) for live updates,
keyboard navigation and motion controls. The authenticated API exposes the
same controls and latest 30 cycles; full candidate artifacts stay in PostgreSQL
and published Git history, not browser storage.

- **Pause** prevents new stages and cycles. An in-flight stage may finish; the
  existing deadline still applies. **Resume** continues an unexpired paused cycle.
- **Stop** cancels pending work. A running test retains its capacity slot until its
  container is confirmed removed. Already completed GitHub writes/deployments are
  not undone by stopping.
- **Reconcile interrupted stage** reuses its saved external checkpoints. An
  ambiguous issue/PR/merge is inspected, never blindly sent again.
- **Continue saved candidate** is available for eligible unpublished candidates
  after a cycle exhausts its revision, time or model budget, or two corrections
  return the identical failing candidate. It starts a new
  cycle with the current saved limits and retains the old costs/findings. The
  repository base, target and operator decisions must match; all release checks
  repeat. Pause defers a pending continuation and Stop cancels it. When reuse is
  unavailable, Stop then Start begins from the repository's current source.
- Verification/review failures can return to development within the saved revision
  limit. A release failure, invalid evidence, connection change or lost lease
  requires attention. Fix the cause before reconciling; configuration changes
  require stopping and saving the target again.
- No useful change produces idle/backoff. Continuous improvement repeats bounded
  cycles; it is not one unlimited model invocation. Other templates finish after
  one verified delivery (or an idle finding).

Development has no cycle or per-call token limit, including for previously saved
configurations. Reported tokens accumulate across all roles and retries, including
repeated context, and remain visible in cycle details. They are usage evidence,
not a monetary invoice or a model context-window setting. Provider account quotas
and model context windows still apply.

Model-call, runtime, revision and retry limits, cancellation, concurrency and
release gates remain enforced. Removing token limits never starts or reconciles a
stopped workflow. Historical token stops retain their reason and evidence; use
**Reconcile interrupted stage** when the remaining time/call and cleanup checks
permit it. Otherwise use the available saved-candidate recovery or stop/start.
The legacy cadence/interval preference is still planned; continuous repeat uses
the explicit development delays.

[ADR 007](decisions/007-continuous-development.md) records Thibault's approval.
[Issue #16](https://github.com/ThibaultLeveau/infinite_app_builder/issues/16) records
actual implementation, validation and live rollout evidence. The first selected
target is **Beauf Land**, a browser game about mowing a garden, at
`beauf.thibault-leveau.com`.

The [API guide](api.md#application-development) provides equivalent non-UI operations.


### Visual review evidence

The isolated verifier captures the page at 320/768/1440px and accepts bounded
PNG/JPEG diagnostics from feature tests. Review receives the actual images with
the pinned candidate and test results. A hash or a passing generic interaction
check alone does not establish feature-specific visual correctness. Missing or
invalid proof cannot skip review. The [technical guide](technical.md) documents
capture syntax, size limits and retention; API/UI snapshots retain metadata only.


### Codex completion and recovery

DevLoop starts a role turn and waits for Codex to finish it. A long reasoning
turn has no response timeout unless you configured one; cycle limits still apply.
Repeated final messages or an answer split across messages do not by themselves
stop the workflow. Only a complete, validated answer from the requested turn can
advance its stage. Temporary transport failures and unusable completed role answers
retry automatically twice, after 30 seconds and two minutes, preserving the saved
candidate and successful peers. All reported tokens and new calls count against
the original limits. Account, tool-policy and protocol-limit failures still need
attention. After exhausted retries, use the offered recovery action; the server
checks whether reconciliation or saved-candidate continuation remains possible.

## Complete outcomes and architecture

Use the simultaneous-developer setting as a ceiling (1–3), not a task quota.
Codex receives a broad goal with an observable before/after user journey and
autonomy to finish implementation, integration and meaningful verification within
the approved scope. Coupled work should stay with one developer; only substantial
independent outcomes are split. Progress means a verified change users can try.

For each new cycle, establishing a missing architecture plan and root `AGENTS.md`
is a first priority, alongside the selected app outcome when feasible. The plan
records technologies and rationale, the actual file tree, module responsibilities,
interfaces, tests and deployment constraints. Agent instructions point to the plan
and describe project conventions and verification. Existing architecture and
scoped agent instructions must be followed and kept accurate; review checks them.
Missing required guides block publication. This does not start inactive projects
or grant permission for new stacks, backends, tools or release-policy changes.


## A release is the outcome of a cycle

One cycle prepares one complete, scoped improvement and finishes its verified
release before continuous improvement selects another. A build attempt or correction
is internal work on that same release, not delivered progress. Development shows
**Release in preparation**, **Correcting this release**, or **Release in progress**,
with the latest verified delivery and a link to the changelog. Failed checks and
review blockers remain visible while repairs and new checks run.

The review returns concrete blocking findings separately from optional ideas for a
later release. Optional polish cannot expand the accepted scope repeatedly. Real
regressions, unmet acceptance, security and accessibility defects remain blocking;
there is no forced release after a fixed number of attempts. For bounded projects, attempt,
time and model-call limits still stop exhausted work for attention. Idle checks and
cancelled work produce no release. After a successful deployment, future planning
considers the saved optional ideas under the operator's priorities.


## Focus on features and finish the release

Continuous improvement must identify a complete user capability and where users
will discover it. Optional polish, refactoring or test-only proposals return to
analysis before creating an issue. Explicit operator decisions and evidenced
critical defects remain priorities. The selected feature includes its own tests,
documentation and corrections through verified deployment.

For a project that should keep working without budgets, select **No time or usage
limits for this project** in Development, or **Remove cycle limits** on an existing
workflow. There is then no cycle time, model-call, token or correction cap and no
Codex response timeout. Usage stays visible. Pause/Stop, real provider failures,
explicit stop-on-failure, isolated check watchdogs and release gates still apply.
Other projects retain their saved budgets. Removing limits preserves an interrupted
candidate; reconcile it explicitly once cleanup has finished.
