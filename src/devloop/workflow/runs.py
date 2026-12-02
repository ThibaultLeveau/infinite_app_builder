"""Deterministic workflow policy; the database repository owns atomic persistence."""

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field, field_validator

from devloop.agents.contracts import OUTPUT_MODELS, Plan, validate_output
from devloop.storage.runs import RunRepository
from devloop.workflow import runs_contracts as c


def step(key, role, title, *, task_key="", iteration=1, lane=0, depends_on=()):
    return dict(
        key=key,
        role=role,
        title=title,
        task_key=task_key,
        iteration=iteration,
        lane=lane,
        depends_on=list(depends_on),
    )


def branch(task_key, title, iteration, lane, dependencies):
    prefix = f"{task_key}:{iteration}"
    return [
        step(
            prefix + ":developer",
            "developer",
            title,
            task_key=task_key,
            iteration=iteration,
            lane=lane,
            depends_on=dependencies,
        ),
        step(
            prefix + ":verify",
            "verify",
            "Verify change",
            task_key=task_key,
            iteration=iteration,
            lane=lane,
            depends_on=[prefix + ":developer"],
        ),
        step(
            prefix + ":reviewer",
            "reviewer",
            "Review change",
            task_key=task_key,
            iteration=iteration,
            lane=lane,
            depends_on=[prefix + ":verify"],
        ),
    ]


def expand(plan):
    nodes = []
    for lane, task in enumerate(plan.tasks):
        nodes.extend(
            branch(
                task.key,
                task.title,
                1,
                lane,
                [f"{key}:1:reviewer" for key in task.depends_on] or ["plan"],
            )
        )
    nodes.extend(
        [
            step(
                "integrate",
                "integrate",
                "Integrate & test",
                depends_on=[f"{t.key}:1:reviewer" for t in plan.tasks],
            ),
            step("journeys", "user", "Exercise user journeys", depends_on=["integrate"]),
            step("publish", "publish", "Simulated draft PR", depends_on=["journeys"]),
        ]
    )
    return nodes


class Check(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    exit_code: int
    output: str = Field(max_length=10000)


class JobResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol: int = Field(default=1, ge=1, le=1)
    ok: bool
    summary: str = Field(min_length=1, max_length=1000)
    files: dict[str, str] = Field(default_factory=dict, max_length=2)
    checks: list[Check] = Field(default_factory=list, max_length=8)
    baseline_checks: list[Check] = Field(default_factory=list, max_length=4)
    agent: dict | None = None
    diff: str = Field(default="", max_length=32000)
    commit_sha: str = Field(default="", pattern=r"^$|^[0-9a-f]{40}$")

    @field_validator("files")
    @classmethod
    def fixture_files(cls, files):
        if not set(files) <= {"store.py", "summary.py"} or any(
            len(v.encode()) > 16000 for v in files.values()
        ):
            raise ValueError("Only bounded fixture source files are accepted")
        return files


def validated_result(role, payload):
    if len(payload.encode()) > 128 * 1024:
        raise ValueError("Runner output exceeds its protocol limit")
    result = JobResult.model_validate_json(payload)
    if role in OUTPUT_MODELS:
        output = validate_output(role, json.dumps(result.agent))
        if role == "planner":
            # The fixture has exactly these two independent changes, not arbitrary tasks.
            if {t.key for t in output.tasks} != {"completion", "summary"} or any(
                t.depends_on for t in output.tasks
            ):
                raise ValueError("Plan does not match the explicitly selected fixture")
        if role == "reviewer" and result.ok != (output.outcome == "approved"):
            raise ValueError("Review verdict conflicts with job outcome")
        if role == "user" and result.ok != all(j.outcome == "passed" for j in output.journeys):
            raise ValueError("Journey verdict conflicts with job outcome")
    if role in ("verify", "reviewer", "integrate", "user"):
        if not result.checks or result.ok != all(check.exit_code == 0 for check in result.checks):
            raise ValueError("Check evidence conflicts with job outcome")
    return result.model_dump()


def decision(claim, result):
    node, run = claim["node"], claim["run"]
    if result["ok"]:
        if node["role"] == "planner":
            return {"action": "expand", "nodes": expand(Plan.model_validate(result["agent"]))}
        return {"action": "complete" if node["role"] == "publish" else "continue"}
    if node["role"] in ("verify", "reviewer") and not run["stop_on_failure"]:
        if node["iteration"] < run["max_iterations"]:
            return {
                "action": "revise",
                "nodes": branch(
                    node["task_key"],
                    "Revise " + node["task_key"],
                    node["iteration"] + 1,
                    node["lane"],
                    ["plan"],
                ),
            }
        return {"action": "stop", "state": "exhausted"}
    return {"action": "stop", "state": "failed"}


def job_input(claim):
    files, baseline_checks = {}, []
    for parent in claim["parents"]:
        output = parent["output"] or {}
        for path, content in output.get("files", {}).items():
            if path in files and files[path] != content:
                raise ValueError("Conflicting predecessor artifacts")
            files[path] = content
        baseline_checks.extend(output.get("baseline_checks", []))
    return {
        "run_id": claim["run"]["id"],
        "role": claim["node"]["role"],
        "task_key": claim["node"]["task_key"],
        "iteration": claim["node"]["iteration"],
        "scenario": claim["run"]["scenario"],
        "files": files,
        "baseline_checks": baseline_checks[:4],
    }


class Workflows:
    def __init__(self, repository: RunRepository):
        self.repository = repository

    def create(self, project_id, data, key):
        return c.RunView(
            **self.repository.create(
                str(project_id),
                data.model_dump(mode="json"),
                str(key),
                [step("plan", "planner", "Plan the objective")],
            )
        )

    def runs(self, project_id):
        return [c.RunView(**r) for r in self.repository.runs(str(project_id))]

    def snapshot(self, run_id, after=0):
        return c.Snapshot(**self.repository.snapshot(str(run_id), after))

    def capacity(self):
        return c.CapacityView(**self.repository.capacity())

    def save_capacity(self, data, key):
        return c.CapacityView(**self.repository.save_capacity(data.model_dump(), str(key)))

    def control(self, run_id, data, key):
        return c.RunView(**self.repository.control(str(run_id), data.model_dump(), str(key)))

    def finish(self, claim, result):
        return self.repository.finish(
            claim["attempt"]["id"], claim["attempt"]["owner"], result, decision(claim, result)
        )

    def publish(self, claim):
        parent = claim["parents"][0]["output"]
        if (
            not parent
            or not parent["ok"]
            or not parent["checks"]
            or any(c["exit_code"] != 0 for c in parent["checks"])
            or not parent["diff"]
            or not parent["commit_sha"]
        ):
            raise ValueError("Publication requires a real diff and passing check evidence")
        digest = hashlib.sha256(json.dumps(parent["files"], sort_keys=True).encode()).hexdigest()
        self.repository.publish(claim, digest, parent["commit_sha"])
        result = JobResult(
            ok=True,
            summary="Simulated draft PR recorded. No GitHub object was created.",
            files=parent["files"],
            checks=parent["checks"],
            baseline_checks=parent["baseline_checks"],
            diff=parent["diff"],
            commit_sha=parent["commit_sha"],
        ).model_dump()
        return self.finish(claim, result)
