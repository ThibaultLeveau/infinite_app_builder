"""Deterministic live-cycle policy. Models cannot skip checks or authorize releases."""

import hashlib
import json
import re
from dataclasses import dataclass

from devloop.agents import template_prompts
from devloop.agents.development import (
    DECISIONS_PATH,
    Analysis,
    Development,
    Partition,
    Plan,
    Review,
    apply_changes,
    parallel_developer_limit,
)
from devloop.execution.evidence import image_metadata
from devloop.workflow.project_guidance import project_guidance

CODEX_RETRY_DELAYS = (30, 120)

CONSUMERS = {
    "snapshot": "github",
    "plan": "codex",
    "analyse": "codex",
    "issue": "github",
    "branch": "github",
    "partition": "codex",
    "develop": "codex",
    "verify": "runner",
    "review": "codex",
    "publish": "github",
    "merge": "github",
    "deploy": "ssh",
}
EXTERNAL_WRITES = {"issue", "branch", "publish", "merge", "deploy"}
MODEL_STEPS = {"plan", "analyse", "partition", "develop", "review"}


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("A full Git revision is required")
    return value


@dataclass(frozen=True)
class Transition:
    next_step: str | None
    outcome: str = "running"
    reason: str = ""
    delay_seconds: int = 0


def role_instruction(stage, template_id):
    return template_prompts.PROJECT_GUIDANCE + stage_instruction(stage, template_id)


def stage_instruction(stage, template_id):
    if stage == "plan":
        return template_prompts.ORCHESTRATOR
    if stage == "analyse":
        return template_prompts.ANALYSIS[template_id]
    if stage == "review":
        return template_prompts.REVIEW
    if stage == "partition":
        return (
            "Assign this complete outcome to the fewest useful developers, at most "
            "parallel_developers (never more than three). One broad autonomous task is the "
            "default when implementation, UI and tests are coupled. Never fill slots for "
            "their own sake, split by layer, or create separate cosmetic/test-only tasks. "
            "Split only independent substantial outcomes with explicit integration contracts. "
            "Give each task the user benefit, before/after acceptance journey and room to "
            "choose implementation details within the architecture. Include missing guidance "
            "in the owning task. Each task owns an "
            "explicit exclusive list of file paths; no overlapping ownership. Define exact "
            "shared module interfaces, exports, DOM IDs and data shapes in interfaces so all "
            "developers can implement concurrently against the same source. Include real "
            "behavioral tests and visual verification. A task may only edit its owned files. "
            "Never assign DECISIONS.md, which is generated from operator decisions. On a "
            "correction, partition only the saved correction blockers and actual "
            "verification/review findings. Keep the accepted release scope fixed; optional "
            "follow_ups belong to later cycles."
        )
    if stage == "develop":
        return (
            template_prompts.DEVELOPMENT + " Build a static HTML/CSS/JavaScript application "
            "with index.html at its root, relative local assets and no remote dependencies. "
            "Use accessible keyboard and touch controls. Include substantive Node built-in "
            "tests named *.test.mjs for the application behavior, importing its real code. "
            "Use .mjs for importable modules. No package installation, backend, secrets, "
            "hidden files, service workers or deployment scripts. Return complete contents "
            "of new or extensively rewritten regular text files. For localized changes, prefer "
            "content=null and edits=[{before,after}]: exact nonempty before-text must occur once "
            "in the current file, with edits applied in order. Include enough context to be "
            "unique; no fuzzy matching or line numbers. Null content with no edits deletes a "
            "file. Use edits=[] for full contents or deletion. Do not mix content and edits. "
            "Preserve unrelated work. "
            "At least one visible main region and keyboard-focusable control are required. "
            "When developer_task is present, edit ONLY its assigned paths, follow the shared "
            "interfaces exactly and do not duplicate another task's work. Your partial result "
            "will be combined with all peers before tests run. Never edit DECISIONS.md. "
            "For a decisions-only update, return an empty files list; the host adds the document."
        )
    raise ValueError("Unknown model stage")


def model_context(cycle, task=None):
    context = cycle["context"]
    base = context.get("source", {})
    source = context.get("candidate", base)
    verification = dict(context.get("verify") or {})
    images = verification.pop("images", [])
    if images:
        verification["screenshots"] = image_metadata(images)
    # Only relevant non-secret work context reaches a model, never connection config.
    return {
        "operator_decisions": context.get("operator_decisions", {}),
        "priority": (
            "Operator decisions override objective, analysis and agent suggestions; "
            "latest operator request wins. Follow project architecture and applicable AGENTS.md "
            "before agent suggestions. Release and security policy still apply."
        ),
        "parallel_developers": parallel_developer_limit(context),
        "project_guidance": {
            **project_guidance(base, source),
            "initialization_required": context.get("project_guidance_version") == 1,
        },
        "guidance_findings": context.get("guidance_findings", []),
        "developer_task": task or None,
        "interfaces": context.get("partition", {}).get("interfaces") if task else None,
        "peer_tasks": context.get("partition", {}).get("tasks", []) if task else [],
        "objective": cycle["objective"],
        "instruction": cycle["instruction"],
        "stage": cycle["stage"],
        "template_id": cycle["template_id"],
        "source": source,
        "base_revision": context.get("base_sha"),
        # Together with source, this is a lossless change set against the original
        # pinned base, including additions/deletions and earlier revision attempts.
        "base_contents_of_changed_files": {
            path: base.get(path)
            for path in sorted(base.keys() | source.keys())
            if base.get(path) != source.get(path)
        },
        "verification_capabilities": {
            "policy": (
                "These are the current infrastructure limits. They supersede older runner "
                "watchdogs quoted in analysis, prior findings or source documentation. "
                "Keep actual product performance requirements and behavioral assertions."
            ),
            "node": "node --test --test-reporter=tap *.test.mjs in /work; 180-second watchdog",
            "browser": (
                "Fixed generic browser checks cover loading, local resources, main region, "
                "keyboard/touch activation, errors and overflow at 320/768/1440px. "
                "Review receives the actual generic captures as image inputs. Feature-specific "
                "browser assertions can run in *.test.mjs using createRequire from node:module "
                "to load "
                "/opt/browser/node_modules/playwright-core, executablePath /usr/bin/chromium, "
                "args --no-sandbox --disable-dev-shm-usage --disable-gpu "
                "--use-angle=swiftshader --enable-unsafe-swiftshader for software WebGL. "
                "Serve only /work "
                "on 127.0.0.1 or fulfill requests from its files; no external network. Close "
                "browsers/servers, leave source files unchanged, and keep evidence in TAP. "
                'For visual proof use t.diagnostic(JSON.stringify({capture:"label", '
                'image:"data:image/jpeg;base64,..."})). Use real Playwright screenshots. '
                "At most 8 feature captures, 128 KiB each, 350 KiB combined, 2048px per edge. "
                "Captures are extracted separately from the 6000-character text log. "
                "Prefer focused readable clips; never fabricate images or inspection results."
            ),
            "execution": (
                "Only the isolated runner executes tests. Model roles have no tools. "
                "Use observable, testable acceptance criteria. Never claim an unexecuted "
                "test or human visual inspection; missing proof remains a review finding."
            ),
        },
        "plan": context.get("plan"),
        "analysis": context.get("analyse"),
        "selection_feedback": context.get("selection_feedback"),
        "issue": context.get("issue"),
        "verification": verification or None,
        "review_images": images if cycle["stage"] == "review" else [],
        "review": context.get("review"),
        "correction": context.get("correction"),
        "correction_history": context.get("correction_history", []),
        "repair_ownership": (
            "Own the complete candidate: repair all current blockers together across application, "
            "tests and documentation, adding files when needed. Previous partitions "
            "are historical, not current file restrictions. DECISIONS.md and execution/release "
            "policy stay protected."
            if context.get("correction") and not task
            else None
        ),
        "deferred_improvements": context.get("deferred_improvements", []),
        "previous_cycles": context.get("previous_cycles", []),
        "recent_releases": context.get("recent_releases", []),
        "cycle_budget": {
            "tokens_used": cycle.get("tokens", 0),
            "max_model_calls": None
            if cycle.get("config", {}).get("unlimited")
            else cycle.get("config", {}).get("max_model_calls"),
            "model_calls_used": cycle.get("model_calls", 0),
            "deadline": None if cycle.get("config", {}).get("unlimited") else cycle.get("deadline"),
            "attempt": cycle.get("iteration", 1),
            "max_attempts": None
            if cycle.get("config", {}).get("unlimited")
            else cycle.get("config", {}).get("max_iterations"),
        },
        "previous_candidate_evidence": context.get("continuation", {}).get("evidence"),
        "open_issues": context.get("open_issues", []),
    }


def verification_findings(result):
    """Use extracted failures, not just the beginning of a long successful TAP log."""
    findings = []
    remaining = 48000
    for check in result.get("checks", []):
        if check.get("exit_code") == 0:
            continue
        name = check.get("name", "Check")
        details = check.get("failures", [])
        # Keep timeout/evidence errors even if TAP also contains assertion failures.
        entries = [f"{name}: {check.get('output', '')}"[:6200]]
        entries.extend(f"{name}: {failure}"[:2600] for failure in details[:20])
        if check.get("failures_omitted"):
            entries.append(
                f"{name}: {check['failures_omitted']} additional failure blocks omitted."
            )
        for entry in entries:
            if len(entry) > remaining:
                findings.append(
                    "Further verification details omitted at the 48,000-character bound."
                )
                return findings
            findings.append(entry)
            remaining -= len(entry)
    return findings


def advance(stage, result, context, *, iteration, max_iterations, stop_on_failure=False):
    """Validate evidence and update a caller-owned context inside its transaction."""

    def revise(reason, findings):
        previous = context.get("correction", {})
        candidate_digest = context.get("candidate_digest")
        repeated = (
            previous.get("repeated_candidate_count", 0) + 1
            if candidate_digest and previous.get("candidate_digest") == candidate_digest
            else 0
        )
        if previous:
            # Compact historical evidence helps avoid undoing earlier repairs; only
            # the latest verification/review may authorize a release.
            context["correction_history"] = [
                *context.get("correction_history", []),
                {
                    "attempt": previous.get("attempt"),
                    "stage": previous.get("stage"),
                    "candidate_digest": previous.get("candidate_digest"),
                    "summary": previous.get("summary"),
                    "findings": [finding[:1000] for finding in previous.get("findings", [])[:20]],
                    "repair_summary": context.get("develop", {}).get("summary", "")[:2000],
                },
            ][-3:]
        context["correction"] = {
            "attempt": iteration,
            "stage": stage,
            "candidate_digest": candidate_digest,
            "summary": reason,
            "findings": findings,
            "repeated_candidate_count": repeated,
        }
        # A coupled repair has one owner with authority over the full candidate.
        # Remove stale partition restrictions before queueing its single job.
        context.pop("partition", None)
        if stop_on_failure:
            return Transition(None, "attention", "Stopped after a failed check: " + reason)
        if max_iterations is not None and iteration >= max_iterations:
            return Transition(
                None, "attention", "Correction limit reached; no release was deployed: " + reason
            )
        if repeated >= 2:
            return Transition(
                None,
                "attention",
                "Two corrections returned the same failing candidate; no progress was made. "
                + reason,
            )
        return Transition("develop", reason=reason)

    if stage == "snapshot":
        sha(result["base_sha"])
        if not result.get("repository_id") or not result.get("installation_id"):
            raise ValueError("The publisher must establish target identity")
        previous = context.get("continuation")
        if previous and any(
            result.get(key) != previous[key] for key in ("base_sha", "repository_id")
        ):
            return Transition(
                None,
                "attention",
                "The saved candidate's repository base changed; no continuation was authorized.",
            )
        context.update(result)
        return Transition("plan")
    if stage == "plan":
        context[stage] = Plan.model_validate(result).model_dump()
        return Transition("analyse")
    if stage == "analyse":
        analysis = Analysis.model_validate(result)
        if context.get("feature_focus_version") == 1 and analysis.needs_change:
            delivery = analysis.delivery
            error = ""
            if not delivery:
                error = "Describe the new user capability and where users discover it in delivery."
            elif delivery.kind == "maintenance":
                error = (
                    "Continuous improvement must deliver a complete feature. Optional polish, "
                    "refactors and test-only work belong inside that feature or later follow-ups."
                )
            elif (
                delivery.kind in ("operator_request", "critical_fix")
                and not delivery.priority_evidence.strip()
            ):
                error = (
                    "A non-feature priority requires concrete evidence of an explicit operator "
                    "request or a critical defect; otherwise select a feature."
                )
            if error:
                context["selection_feedback"] = {
                    "reason": error,
                    "rejected_title": analysis.title,
                    "rejected_delivery": delivery.model_dump() if delivery else None,
                }
                return Transition("analyse", reason=error)
            context.pop("selection_feedback", None)
        decisions = context.get("operator_decisions", {}).get("markdown")
        if (
            decisions
            and context.get("source", {}).get(DECISIONS_PATH) != decisions
            and not analysis.needs_change
        ):
            analysis.needs_change = True
            analysis.title = "Apply current operator decisions"
            analysis.acceptance_criteria = [
                "The release includes the current operator decisions and respects them."
            ]
        if (
            context.get("continuation")
            and context.get("candidate") != context.get("source")
            and not analysis.needs_change
        ):
            analysis.needs_change = True
            analysis.title = "Complete the saved candidate"
            analysis.acceptance_criteria = [
                "Resolve prior findings and verify the complete candidate before release."
            ]
        if context.get("project_guidance_version") == 1:
            missing = project_guidance(
                context.get("source", {}), context.get("candidate", context.get("source", {}))
            )["missing_paths"]
            if missing:
                requirement = (
                    "First establish and follow project guidance in "
                    + ", ".join(missing)
                    + ": architecture technologies, file structure and agent instructions."
                )
                if not analysis.needs_change:
                    analysis.title = "Establish project architecture and agent guidance"
                    analysis.acceptance_criteria = [requirement]
                else:
                    analysis.acceptance_criteria[0] = (
                        requirement + " " + analysis.acceptance_criteria[0]
                    )
                analysis.needs_change = True
        context[stage] = analysis.model_dump()
        return (
            Transition("issue")
            if analysis.needs_change
            else Transition(None, "idle", analysis.evidence)
        )
    if stage == "issue":
        if not isinstance(result.get("number"), int) or result["number"] <= 0:
            raise ValueError("A real issue number is required")
        context[stage] = result
        return Transition("branch")
    if stage == "branch":
        if result.get("base_sha") != context["base_sha"] or not result.get("branch", "").startswith(
            "devloop/"
        ):
            raise ValueError("Branch must reference the cycle's pinned base")
        context[stage] = result
        return Transition("partition" if parallel_developer_limit(context) > 1 else "develop")
    if stage == "partition":
        partition = Partition.model_validate(result)
        if len(partition.tasks) > parallel_developer_limit(context):
            raise ValueError("Partition exceeds the operator's developer limit")
        if context.get("correction"):
            # A pre-upgrade correction may already have queued partition work.
            # Drain that call, then give the repair one owner under current policy.
            context.pop("partition", None)
            if any(
                check.get("name") == "Node behavioral tests"
                and check.get("exit_code") != 0
                and "failures" not in check
                for check in context.get("verify", {}).get("checks", [])
            ):
                return Transition(
                    "verify", reason="Refresh legacy failure diagnostics before complete repair."
                )
        else:
            context[stage] = partition.model_dump()
        return Transition("develop")
    if stage == "develop":
        change = Development.model_validate(result)
        if any(f.path == DECISIONS_PATH for f in change.files):
            raise ValueError("Models cannot edit operator decisions")
        decisions = context.get("operator_decisions", {}).get("markdown")
        if decisions:
            # Trusted artifact joins the exact candidate before isolated verification.
            change = Development.model_validate(
                {
                    "summary": change.summary,
                    "files": [
                        *change.model_dump()["files"],
                        {"path": DECISIONS_PATH, "content": decisions},
                    ],
                }
            )
        context["candidate"] = apply_changes(context.get("candidate", context["source"]), change)
        context["candidate_digest"] = digest(context["candidate"])
        context[stage] = change.model_dump()
        context.pop("verify", None)
        context.pop("review", None)
        return Transition("verify")
    if stage == "verify":
        if result.get("source_digest") != context["candidate_digest"]:
            raise ValueError("Verification belongs to a different candidate")
        context[stage] = result
        if (
            result.get("passed") is not True
            or not result.get("checks")
            or any(c.get("exit_code") != 0 for c in result["checks"])
            or result.get("tests_passed", 0) < 1
            or result.get("browser_passed") is not True
        ):
            findings = verification_findings(result)
            return revise(
                "Candidate checks failed.", findings or ["Required verification is incomplete."]
            )
        if context.get("project_guidance_version") == 1:
            missing = project_guidance(context["source"], context["candidate"])["missing_paths"]
            context["guidance_findings"] = [
                "Create or restore nonempty project guidance: " + path for path in missing
            ]
            if missing:
                return revise(
                    "Required project architecture or AGENTS.md is missing.",
                    context["guidance_findings"],
                )
        return Transition("review")
    if stage == "review":
        review = Review.model_validate(result)
        if context.get("project_guidance_version") == 1:
            missing = project_guidance(context["source"], context["candidate"])["missing_paths"]
            if missing:
                context["guidance_findings"] = [
                    "Create or restore nonempty project guidance: " + path for path in missing
                ]
                return revise(
                    "Required project architecture or AGENTS.md is missing.",
                    context["guidance_findings"],
                )
        if review.passed and context.get("release_notes_version") == 1 and not review.release_note:
            raise ValueError("A passing review must describe the verified change for users")
        context[stage] = review.model_dump()
        if not review.passed:
            return revise("Review has unresolved blockers.", review.findings)
        if context.get("verify", {}).get("source_digest") != context["candidate_digest"]:
            raise ValueError("Review requires current candidate verification")
        context.pop("correction", None)
        return Transition("publish")
    if stage == "publish":
        sha(result["head_sha"])
        if result.get("source_digest") != context["candidate_digest"] or not result.get("number"):
            raise ValueError("Published PR does not match the verified candidate")
        context[stage] = result
        return Transition("merge")
    if stage == "merge":
        if result.get("head_sha") != context["publish"]["head_sha"]:
            raise ValueError("Release checks must match the published PR head")
        if result.get("pending") is True:
            return Transition(
                "merge", reason="Waiting for required checks or approvals.", delay_seconds=30
            )
        if result.get("merged") is not True or result.get("checks_passed") is not True:
            return Transition(None, "attention", "The required release gates did not pass.")
        sha(result["merge_sha"])
        context[stage] = result
        return Transition("deploy")
    if stage == "deploy":
        if (
            result.get("revision") != context["merge"]["merge_sha"]
            or result.get("source_digest") != context["candidate_digest"]
            or result.get("ready") is not True
        ):
            return Transition(
                None, "attention", "The deployed revision or readiness is unverified."
            )
        context[stage] = result
        return Transition(None, "succeeded", "Deployed revision and readiness verified.")
    raise ValueError("Unknown development stage")
