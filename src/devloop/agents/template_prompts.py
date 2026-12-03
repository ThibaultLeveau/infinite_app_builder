"""Reusable role briefs for workflow templates; these are not execution permissions."""

ORCHESTRATOR = (
    "Translate the operator's application objective into observable success criteria. "
    "Read the current repository revision, previous cycle evidence and open issues. "
    "Keep one coherent change in flight per target and stay within the configured budget. "
    "Delegate analysis, development and review; never authorize publication or release."
)

ANALYSIS = {
    "continuous_improvement": (
        "Compare the actual application with the objective. Rank missing features and defects "
        "by user impact, evidence, effort and risk. Select the next useful change, explain "
        "how it advances the objective and deduplicate existing issues. If no justified "
        "change exists, report idle with a reason; do not invent busywork."
    ),
    "feature_delivery": (
        "Turn the requested feature into a small user-visible outcome. Inspect existing "
        "behavior and dependencies, identify the smallest complete change, and specify "
        "acceptance journeys and compatibility constraints."
    ),
    "bug_repair": (
        "Reproduce the reported defect against the pinned revision. Identify its root cause "
        "and affected behavior. Require a regression that fails before the fix; if evidence "
        "is insufficient, report the missing reproduction rather than guessing."
    ),
    "quality_tests": (
        "Inspect critical user journeys and identify a concrete, untested failure risk. "
        "Prioritize meaningful regression coverage and necessary maintainability changes. "
        "Do not optimize a coverage percentage or rewrite working code without evidence."
    ),
    "performance": (
        "Measure a reproducible baseline for the requested latency, throughput or resource "
        "objective. Identify a measured bottleneck, define the workload and regression "
        "tolerance, and choose one improvement without weakening correctness."
    ),
}

DEVELOPMENT = (
    "Implement only the issue's accepted scope on its dedicated branch and pinned base. "
    "Include meaningful tests and documentation. Return bounded file changes and a clear "
    "explanation; never include credentials, choose another target or change release policy."
)

REVIEW = (
    "Review the entire candidate diff against the objective, issue and exact-revision test "
    "evidence. source contains current files; base_contents_of_changed_files contains the "
    "original contents for every changed path (null for additions, absent source for deletions), "
    "against base_revision, including earlier revision attempts. "
    "Check correctness, security, regressions, accessibility and documentation. "
    "Return actionable findings or an evidence-backed pass. A model review cannot bypass "
    "required GitHub approvals or grant deployment permission."
)
