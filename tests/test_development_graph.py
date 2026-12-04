"""The visual projection must not confuse completed jobs with release progress."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from devloop.web.development_graph import STAGES, development_graph
from devloop.workflow.development_contracts import DevelopmentSnapshot


def snapshot(
    *, state="running", stage="develop", iteration=1, loop_state="running", jobs=(), context=None
):
    now = datetime.now(UTC)
    project, cycle = uuid4(), uuid4()
    return DevelopmentSnapshot.model_validate(
        {
            "loop": {
                "project_id": project,
                "repository_key": "synthetic/game",
                "state": loop_state,
                "config": {},
                "version": 1,
                "cycle_count": 1,
                "next_cycle_at": now,
                "reason": "",
            },
            "cycles": [
                {
                    "id": cycle,
                    "project_id": project,
                    "created_at": now,
                    "number": 1,
                    "state": state,
                    "stage": stage,
                    "objective": "Synthetic graph",
                    "instruction": "",
                    "template_id": "continuous_improvement",
                    "template_version": 1,
                    "context": context or {"parallel_developers": 5},
                    "iteration": iteration,
                    "tokens": 0,
                    "token_limit": 3000000,
                    "model_call_limit": 20,
                    "model": "synthetic",
                    "reasoning_effort": "high",
                    "model_calls": 0,
                    "deadline": now,
                    "finished_at": None,
                    "reason": "",
                    "jobs": [
                        {
                            "id": uuid4(),
                            "cycle_id": cycle,
                            "created_at": now,
                            "sequence": i,
                            "consumer": "codex",
                            "generation": 1,
                            "batch": 1,
                            "task": {},
                            "tokens": 0,
                            "token_limit": 1000,
                            "reason": "",
                            "ready_at": now,
                            "lease_until": None,
                            "finished_at": None,
                            **job,
                        }
                        for i, job in enumerate(jobs)
                    ],
                }
            ],
        }
    )


def node(graph, phase):
    return next(n for n in graph["nodes"] if n["phase"] == phase)


def test_five_parallel_developers_keep_individual_actual_states():
    saved = snapshot(
        jobs=[
            {"stage": "develop", "state": state, "task": {"title": f"Task {i}"}}
            for i, state in enumerate(["succeeded", "running", "queued", "running", "queued"])
        ]
    )
    graph = development_graph(saved)
    developers = [n for n in graph["nodes"] if n["phase"] == "develop"]
    assert len(developers) == 5
    assert [n["state"] for n in developers] == [
        "succeeded",
        "running",
        "queued",
        "running",
        "queued",
    ]
    assert graph["running"] == 2
    assert graph["animate"] is True
    assert graph["active"] == developers[1]["key"]
    assert node(graph, "verify")["state"] == "pending"


def test_new_revision_invalidates_previous_passes_but_retains_attempts():
    saved = snapshot(
        iteration=2,
        jobs=[
            *({"stage": stage, "state": "succeeded"} for stage in STAGES if stage != "deploy"),
            {"stage": "partition", "state": "succeeded", "batch": 2},
            {"stage": "develop", "state": "running", "batch": 2},
        ],
        context={"parallel_developers": 5, "verify": {"passed": True}, "review": {"passed": False}},
    )
    graph = development_graph(saved)
    assert node(graph, "plan")["state"] == "succeeded"
    assert node(graph, "prepare")["state"] == "succeeded"
    assert node(graph, "verify")["state"] == "pending"
    assert len(node(graph, "verify")["jobs"]) == 2
    assert node(graph, "release")["state"] == "pending"
    assert graph["completed"] == 6


def test_completed_verifier_job_with_failed_evidence_is_not_a_pass():
    saved = snapshot(
        state="attention",
        stage="verify",
        jobs=[
            {"stage": "verify", "state": "succeeded"},
        ],
        context={"verify": {"passed": False}},
    )
    graph = development_graph(saved)
    assert node(graph, "verify")["state"] == "failed"
    assert graph["active"] == "verify"
    assert graph["completed"] == 0
    assert node(graph, "release")["state"] == "unreached"
    assert not graph["animate"]


@pytest.mark.parametrize(
    "loop_state,state",
    [("paused", "running"), ("attention", "attention"), ("stopped", "cancelled")],
)
def test_inactive_loops_do_not_animate_in_flight_or_cleanup_jobs(loop_state, state):
    graph = development_graph(
        snapshot(
            loop_state=loop_state,
            state=state,
            jobs=[
                {"stage": "develop", "state": "running"},
                {"stage": "develop", "state": "reaping"},
                {"stage": "develop", "state": "queued"},
            ],
        )
    )
    assert not graph["animate"]
    if loop_state == "paused":
        assert graph["nodes"][4]["state"] == "paused"


def test_history_selection_and_idle_cycles_do_not_imply_a_release():
    saved = snapshot(
        state="idle",
        stage="analyse",
        jobs=[{"stage": stage, "state": "succeeded"} for stage in ("snapshot", "plan", "analyse")],
    )
    graph = development_graph(saved, 1)
    assert graph["latest"] is False
    assert not graph["animate"]
    assert graph["active"] == "plan"
    assert node(graph, "release")["state"] == "unreached"
    assert graph["completed"] == 3


def test_unconfigured_graph_has_no_invented_activity():
    graph = development_graph(DevelopmentSnapshot(loop=None, cycles=[]))
    assert graph["cycle"] is None
    assert not graph["animate"]
    assert graph["completed"] == 0
    assert all(n["state"] == "pending" for n in graph["nodes"])


def test_single_developer_release_completes_without_an_invented_partition():
    saved = snapshot(
        state="succeeded",
        stage="deploy",
        jobs=[{"stage": stage, "state": "succeeded"} for stage in STAGES if stage != "partition"],
        context={"parallel_developers": 1, "verify": {"passed": True}, "review": {"passed": True}},
    )
    before = saved.model_dump()
    graph = development_graph(saved)
    assert graph["completed"] == graph["total"] == 11
    assert all(n["state"] == "succeeded" for n in graph["nodes"])
    assert graph["active"] == "release"
    assert saved.model_dump() == before


def test_correction_remains_visible_after_candidate_checks_are_invalidated():
    correction = {"summary": "Candidate checks failed.", "findings": ["Node: timeout"]}
    graph = development_graph(snapshot(iteration=2, context={"correction": correction}))
    assert graph["delivery"] == "Correcting this release"
    assert graph["correction"] == correction
    assert node(graph, "release")["state"] == "pending"
    legacy = development_graph(snapshot(context={"review": {"passed": False, "findings": ["Bug"]}}))
    assert legacy["correction"]["findings"] == ["Bug"]
