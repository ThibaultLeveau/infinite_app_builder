import json

import pytest
from pydantic import ValidationError

from devloop.agents.contracts import Plan, Review, validate_output


def task(key, dependencies=()):
    return {
        "key": key,
        "title": "Persist completion",
        "scope": "Keep the completed state after reload.",
        "acceptance_criteria": ["Reload preserves completion."],
        "verification_plan": "Exercise the completion persistence regression.",
        "depends_on": dependencies,
    }


def test_plan_accepts_parallel_work_and_an_explicit_join():
    plan = Plan(
        summary="Implement and verify persistence.",
        tasks=[task("storage"), task("interface"), task("join", ["storage", "interface"])],
    )
    assert plan.tasks[2].depends_on == ("storage", "interface")


@pytest.mark.parametrize(
    "tasks",
    [
        [task("same"), task("same")],
        [task("self", ["self"])],
        [task("unknown", ["missing"])],
        [task("one", ["two"]), task("two", ["one"])],
        [task("one"), task("two", ["one", "one"])],
        [task(f"task-{number}") for number in range(9)],
    ],
)
def test_plan_rejects_unschedulable_or_unbounded_work(tasks):
    with pytest.raises(ValidationError):
        Plan(summary="Invalid work graph", tasks=tasks)


@pytest.mark.parametrize("extra", [{"publish": True}, {"commands": ["unsafe"]}, {"budget": 9999}])
def test_agent_cannot_smuggle_policy_or_execution_fields_into_output(extra):
    with pytest.raises(ValidationError):
        validate_output("planner", json.dumps({"summary": "Plan", "tasks": [task("one")], **extra}))


@pytest.mark.parametrize(
    "path", ["/etc/passwd", "../secret", "src/../../secret", ".git/config", "x\\y", "src/*", "x\0y"]
)
def test_developer_paths_cannot_escape_the_checkout_or_modify_git(path):
    with pytest.raises(ValidationError):
        validate_output(
            "developer",
            json.dumps({"summary": "Change", "changed_files": [path], "handoff": "Review it."}),
        )


def test_review_cannot_approve_with_a_blocking_finding():
    with pytest.raises(ValidationError, match="blocking"):
        Review(
            summary="Broken persistence",
            outcome="approved",
            findings=[
                {
                    "title": "Completion is lost",
                    "severity": "blocking",
                    "evidence": "Reload resets the saved value.",
                    "requested_change": "Persist the value before acknowledging the save.",
                }
            ],
        )


def test_malformed_and_oversized_output_is_rejected_before_use():
    with pytest.raises(ValidationError):
        validate_output("planner", "This is not structured output")
    with pytest.raises(ValueError, match="64 KiB"):
        validate_output("planner", " " * (65536 + 1))
