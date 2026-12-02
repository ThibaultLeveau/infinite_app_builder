# Milestone 1 reference brief

> **Reference only — not implemented.** Preserved from the user-supplied
> `FIRST_CODEX_PROMPT.md` on 2026-12-02. The current request is initialization only.
> Imperatives below describe the future milestone and do not override the active
> user request, `AGENTS.md`, or the delivered-state descriptions in these guides.

The original brief follows without content changes.

---

# Build the first working version of a continuous app development platform

You are implementing a single-operator web app. Use "DevLoop" as its working name. The operator points it at one target GitHub repository and can add prioritized product objectives at any time. The platform and the target application are separate repositories. Inspect the current workspace and its instructions first. Preserve existing work. Implement, run, and verify the first milestone in this session.

## Product direction

The eventual loop has three agent roles. A planner converts objectives into small GitHub issues with measurable acceptance criteria. Developers claim ready issues, work on isolated branches, build and test the change, and open PRs. User agents exercise named product journeys on preview deployments, collect evidence, and file distinct findings. A release workflow merges eligible PRs and deploys a verified revision according to project policy. When there is no eligible work, the system goes idle. New objectives, relevant repository events, or a scheduled QA pass can wake it.

## Build milestone 1: one objective to one tested draft PR

1. Provide a local dashboard for adding an objective with priority and a success criterion, pausing/resuming scheduling, and viewing objectives and a chronological run log. Show issue and PR links, test results, and errors. A second objective can arrive during an active run. Re-evaluate priorities before the next claim and let the active run finish.
2. The planner reads the target README, relevant file inventory, and existing open issues. Invoke Codex in read-only mode to select one independently deliverable task for the highest-priority eligible objective. Validate structured output containing title, scope, acceptance criteria, and verification plan. Persist it before publishing an issue. Link to a matching existing issue when appropriate. For this milestone schedule at most one task per objective. Leave objective completion as a separate decision.
3. One developer worker claims that task, creates a disposable checkout based on the recorded default-branch SHA, and invokes Codex to implement the issue. Run the operator-configured build and test commands inside the isolated workspace with timeouts. Record commands, exit codes, and useful output. A failed check blocks publication. If checks pass and there is a diff, the trusted publisher pushes an issue-specific branch and opens a draft PR linking the issue, acceptance criteria, and test evidence. On an empty diff, record the outcome for review.
4. Persist workflow state in PostgreSQL. Use transactional claims with an expiring lease and ownership check before side effects. Stable task identifiers must survive retries. Reconcile remote issues, branches, and PRs before repeating writes after a crash. Bound retries, run duration, and agent invocations per objective. Surface blocked or exhausted work in the dashboard.
5. Support two explicit modes. Demo mode runs without credentials, using a local fixture repository, real Git branches and subprocess tests, a deterministic agent adapter, and a simulated GitHub publisher. Label simulated results. Live mode uses the Codex CLI and a GitHub App installation restricted to the configured target repository. Configure demo mode by default. Keep GitHub write credentials with the trusted publisher. Target code and test processes must have isolated scratch space and no access to the publisher credentials, host home directory, or Docker socket.

## Technology and file layout

Use Python, FastAPI, Jinja2 and HTMX for the dashboard, PostgreSQL, SQLAlchemy and Alembic for storage, and pytest for tests. Use Docker Compose for the local services. Run the web server and worker as separate processes from the same Python package. Use the Codex CLI through a small Python subprocess adapter. Keep deterministic scheduling in ordinary Python. Choose compatible versions and commit the dependency lockfile.

```text
src/devloop/
  web/                 # FastAPI routes, templates, static assets
  workflow/            # scheduling, claims, state transitions, retries
  agents/              # planner and developer roles, prompts, output models
  integrations/        # Codex CLI and GitHub App adapters
  execution/           # disposable workspaces, build/test runner
  storage/             # database models and transactions
  worker.py            # worker entry point
  settings.py          # validated operator configuration
migrations/
docs/
  index.md             # Guide selection and link to roadmap
  usage.md             # Operator setup, walkthrough, and troubleshooting
  technical.md         # Implementation and maintenance reference
mkdocs.yml
tests/
  fixtures/            # tiny target application and deterministic changes
  integration/         # workflow, recovery, isolation, demo acceptance
compose.yaml
pyproject.toml
.env.example
README.md
```

Create files as needed for this slice. Document the future feature inventory, Playwright user journeys, preview deployments, parallel developer workers, and policy-controlled merge and release in a short roadmap. Those are subsequent milestones.

## Technical and usage documentation

Deliver both guides with milestone 1 as a browsable MkDocs site. Link directly to the Markdown guides from the root README so they are usable before installation. Add MkDocs to the project's locked development dependencies. Include the commands for serving the site locally and building it.

- **Usage guide** (`docs/usage.md`). Walk a first-time operator through a credential-free demo from a clean checkout. List prerequisites, startup command, dashboard URL, and the inputs for the sample objective. At each step describe what the operator should see, where to find the test output and diff, and how to identify a simulated PR. Show how to submit another objective mid-run, interpret priority, pause and resume scheduling, and stop and restart the services while retaining work. In a separate live-mode section, document Codex authentication, GitHub App installation and required repository permissions, target selection, build/test settings, and which actions write to GitHub. Include a troubleshooting table for a queued objective, failed check, exhausted run limit, and publisher authentication failure. For each, give an observable symptom, where to look, and the supported recovery action.
- **Technical guide** (`docs/technical.md`). Trace the sample objective from HTTP request to database transaction, worker claim, agent call, test execution, and draft PR. Name the actual modules and entry points. Document persisted entities and keys, run states and transitions, lease expiry, retry limits, and how publication recovers after a crash. Include a worked example of GitHub accepting a PR before the worker records success. Describe the demo and live adapter contracts, permissions and credential boundaries, configuration names and defaults, migration and test commands, and where a maintainer would add a new agent role. Keep planned features in the roadmap.
- Write the guides against the finished implementation. Use the actual UI labels, configuration keys, and commands. Use placeholders for credentials. When behavior or configuration changes, update the affected guide in the same change.

## Definition of done

- Document one local startup command and an exact walkthrough. The demo objective is "Let me complete a task and keep it completed after reload." The fixture starts without that behavior. Show the real failing regression check before the patch and the passing check afterward. The demo ends at a simulated draft PR with inspectable changes.
- Add integration coverage for an objective arriving during a run, a failing check that blocks the PR, and restart after issue or PR publication but before the local success record is saved. The restart must reuse the existing remote object. Exercise pause/resume and the configured run limits.
- Follow the usage guide's demo from a clean state and verify its observable outcomes. Run `mkdocs build --strict`, check README links to both guides, and report which documented steps were exercised, including any live-mode steps that require credentials unavailable in this environment.
- Run the checks available in this environment. Finish with startup instructions, the demo result, commands actually executed, and any unverified live integrations. Implement the live adapters even when credentials are absent. Keep external writes confined to an explicitly configured live target.
