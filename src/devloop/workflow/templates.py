"""Versioned workflow recipes. Catalog access never queues execution."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from devloop.agents import template_prompts as prompts
from devloop.storage.workspace import WorkspaceError

TemplateId = Literal[
    "continuous_improvement", "feature_delivery", "bug_repair", "quality_tests", "performance"
]


class TemplateStage(BaseModel):
    model_config = ConfigDict(frozen=True)
    key: str
    title: str
    owner: str
    instruction: str
    evidence: tuple[str, ...]


class WorkflowTemplate(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: TemplateId
    version: Literal[1] = 1
    name: str
    summary: str
    objective_hint: str
    repeat_policy: Literal["until_paused", "single_delivery"]
    repeat_description: str
    stages: tuple[TemplateStage, ...]
    execution_available: Literal[True] = True


def stage(key, title, owner, instruction, *evidence):
    return TemplateStage(
        key=key, title=title, owner=owner, instruction=instruction, evidence=evidence
    )


def recipe(identity, name, summary, objective_hint, verification):
    continuous = identity == "continuous_improvement"
    repeat = (
        "After a verified deployment, compare the new application with the objective and "
        "begin the next bounded cycle. Continue until paused; idle with backoff when there "
        "is no useful change. Budget exhaustion, uncertain publication or a failed release "
        "requires attention before further work."
        if continuous
        else "Finish after one verified delivery. Revise within the cycle budget when checks "
        "or review fail; report unresolved blockers when that budget is exhausted."
    )
    return WorkflowTemplate(
        id=identity,
        name=name,
        summary=summary,
        objective_hint=objective_hint,
        repeat_policy="until_paused" if continuous else "single_delivery",
        repeat_description=repeat,
        stages=(
            stage(
                "objective",
                "Application objective",
                "You",
                "Describe the desired application, its users, constraints and measurable "
                "success criteria. Select the target project explicitly.",
                "Saved objective",
                "Explicit target identity",
            ),
            stage(
                "orchestrate",
                "Plan the cycle",
                "Orchestrator agent",
                prompts.ORCHESTRATOR,
                "Pinned base revision",
                "Cycle plan and budget",
            ),
            stage(
                "analyse",
                "Analyse the application",
                "Analysis agent",
                prompts.ANALYSIS[identity],
                "Observed behavior",
                "Ranked change and acceptance criteria",
            ),
            stage(
                "issue",
                "Create the GitHub issue",
                "Trusted publisher",
                "Publish the selected change with objective linkage, scope and acceptance "
                "criteria. Reconcile existing operation markers before retrying.",
                "Real issue URL and number",
            ),
            stage(
                "branch",
                "Create a dedicated branch",
                "Trusted publisher",
                "Create a fresh issue-linked branch from the verified base revision. "
                "Never force-push or modify the default branch here.",
                "Branch name and base SHA",
            ),
            stage(
                "develop",
                "Develop the change",
                "Development agent",
                prompts.DEVELOPMENT,
                "Candidate diff",
                "Updated tests and documentation",
            ),
            stage(
                "verify",
                "Run tests",
                "Isolated runner",
                verification + " Run only the "
                "configured checks in disposable isolated jobs, without provider credentials. "
                "Failures return to development within the cycle budget.",
                "Commands, exit codes and bounded output",
                "Candidate digest",
            ),
            stage(
                "review",
                "Review the candidate",
                "Review agent",
                prompts.REVIEW,
                "Full-diff review and resolved findings",
            ),
            stage(
                "pull_request",
                "Push and open the PR",
                "Trusted publisher",
                "Publish the verified changes on the dedicated branch and open an issue-linked "
                "PR. Record the exact head SHA and reconcile ambiguous external responses.",
                "Real commit SHA and PR URL",
            ),
            stage(
                "merge",
                "Validate and merge",
                "Release policy",
                "Require passing checks on the latest PR head, resolved review findings and "
                "required GitHub approvals. Respect branch protection. A changed head or base "
                "must be revalidated; never bypass a required check.",
                "Exact-head CI and approval evidence",
                "Merged revision",
            ),
            stage(
                "deploy",
                "Deploy to the server",
                "Trusted deployment adapter",
                "Deploy the validated revision using the operator-selected host, directory "
                "and fixed release recipe. Verify revision, readiness and acceptance journeys. "
                "Keep the previous release and stop for recovery if verification fails.",
                "Deployed revision and readiness",
                "Release and recovery evidence",
            ),
            stage(
                "repeat",
                "Reassess and repeat" if continuous else "Record the outcome",
                "Orchestrator agent",
                repeat,
                "Progress against the objective",
                "Next-cycle or terminal decision",
            ),
        ),
    )


TEMPLATES = (
    recipe(
        "continuous_improvement",
        "Continuous improvement",
        "Keep improving an application toward your objective, one verified delivery at a time.",
        "Who is this application for, what should it achieve, and how will progress be measured?",
        "Verify the selected feature or fix and rerun the application's regression journeys.",
    ),
    recipe(
        "feature_delivery",
        "Feature delivery",
        "Take one feature from acceptance criteria through tests, PR and deployment.",
        "Describe the feature, the user journey and what a complete delivery looks like.",
        "Exercise the new acceptance journeys and existing compatibility contracts.",
    ),
    recipe(
        "bug_repair",
        "Bug repair",
        "Reproduce a defect, fix its cause and verify the regression stays fixed.",
        "Describe the observed problem, reproduction steps and expected behavior.",
        "Prove the regression fails on the base and passes on the candidate, "
        "then run related tests.",
    ),
    recipe(
        "quality_tests",
        "Quality and tests",
        "Close a meaningful reliability gap with focused tests and maintainable changes.",
        "Which critical behavior or maintenance problem needs stronger evidence?",
        "Demonstrate the risk with a failing scenario or fault injection and verify the "
        "improvement without changing unrelated behavior.",
    ),
    recipe(
        "performance",
        "Performance improvement",
        "Measure a bottleneck, improve it and compare against a reproducible baseline.",
        "Define the workload, performance target and correctness constraints.",
        "Compare repeated baseline and candidate measurements under the same workload. "
        "Record variability, resource use and functional regression results.",
    ),
)


def get_template(identity: str) -> WorkflowTemplate:
    for template in TEMPLATES:
        if template.id == identity:
            return template
    raise WorkspaceError("not_found", "Workflow template not found.")
