"""Short, serialized live-cycle transactions; provider I/O belongs to consumers."""

from contextlib import contextmanager
from datetime import timedelta
from pathlib import PurePosixPath

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from devloop.agents.development import (
    MAX_PARALLEL_DEVELOPERS,
    Development,
    parallel_developer_limit,
)
from devloop.storage.changelog import project_changelog
from devloop.storage.connections_models import Connection
from devloop.storage.decisions import decision_context
from devloop.storage.development_models import DevelopmentCycle as Cycle
from devloop.storage.development_models import DevelopmentJob as Job
from devloop.storage.development_models import DevelopmentLoop as Loop
from devloop.storage.development_models import development_occupied
from devloop.storage.models import LoopSettings, Project
from devloop.storage.runs import OCCUPIED, db_time, lock_capacity
from devloop.storage.runs_models import Attempt, Capacity, Run
from devloop.storage.workspace import (
    WorkspaceError,
    WorkspaceRepository,
    check_version,
    record,
    require,
)
from devloop.workflow.development import (
    CODEX_RETRY_DELAYS,
    CONSUMERS,
    MODEL_STEPS,
    advance,
    digest,
    sha,
)
from devloop.workflow.development_contracts import MAX_MODEL_TOKENS

LEASE_SECONDS = 30
LEGACY_INTERRUPTION_REASON = (
    "Execution stopped or access changed. Reconcile the saved stage before continuing."
)


def token_budget_reason(cycle, job=None):
    if cycle.tokens >= cycle.config["max_tokens"]:
        return (
            f"The cycle token budget is exhausted ({cycle.tokens:,} / "
            f"{cycle.config['max_tokens']:,} reported tokens)."
        )
    if job and job.token_limit and job.tokens > job.token_limit:
        return (
            f"This model call exceeded its token allocation ({job.tokens:,} / "
            f"{job.token_limit:,} reported tokens). The cycle still has budget remaining."
        )
    return None


def progress_error(session, cycle, job, loop, clock):
    if cycle.state != "running":
        return "A peer stage stopped; reconcile after all tasks finish."
    if loop.state not in ("running", "paused"):
        return "The workflow stopped; this stage can no longer continue."
    if cycle.deadline <= clock:
        return "The cycle runtime budget was exhausted."
    if not connections_match(session, cycle.config, cycle.project_id):
        return "A provider connection or project target changed; verify execution settings."
    if direction_changed(session, cycle):
        return "Superseded by a newer operator decision."
    # Reaching the exact allocation is allowed for the current result. New claims
    # require remaining budget; retrospective usage above the cap cannot advance.
    if cycle.tokens > cycle.config["max_tokens"] or (
        job.token_limit and job.tokens > job.token_limit
    ):
        return token_budget_reason(cycle, job)
    return None


def reconcile_error(session, loop, cycle, clock):
    if not loop or loop.state != "attention" or not cycle or cycle.state != "attention":
        return "Only an interrupted cycle can be reconciled."
    if not connections_match(session, loop.config, loop.project_id):
        return "Connections changed. Stop, verify and save deployment settings again."
    if direction_changed(session, cycle):
        return "Operator decisions changed. Stop and start a fresh cycle."
    jobs = list(session.scalars(select(Job).where(Job.cycle_id == cycle.id)))
    if any(job.state in ("running", "reaping") for job in jobs):
        return "Wait for execution cleanup before reconciling."
    if cycle.deadline <= clock:
        return "The cycle runtime budget was exhausted. Stop and start a fresh cycle."
    if reason := token_budget_reason(cycle):
        return reason + " Stop and start a fresh cycle."
    if cycle.model_calls >= cycle.config["max_model_calls"]:
        return "The cycle model-call budget is exhausted. Stop and start a fresh cycle."
    if not any(job.state == "attention" for job in jobs):
        return "No interrupted stage can be reconciled. Stop and start a fresh cycle."
    return None


def connections_match(session, config, project_id):
    project = session.get(Project, project_id)
    if (
        not project
        or project.repository != config["repository"]
        or project.source.get("repository_id", config["repository_id"]) != config["repository_id"]
    ):
        return False
    for kind, version in config["connections"].items():
        connection = session.get(Connection, kind)
        if not connection or connection.status != "connected" or connection.version != version:
            return False
    return True


def direction_changed(session, cycle):
    pinned = cycle.context.get("operator_decisions", {}).get("version", 0)
    if decision_context(session, cycle.project_id)["version"] == pinned:
        return False
    # The persisted merge authorization is the irreversible cut-over. Complete
    # that release/reconciliation before applying a newer direction next cycle.
    if cycle.context.get("merge"):
        return False
    merging = session.scalars(select(Job).where(Job.cycle_id == cycle.id, Job.stage == "merge"))
    return not any(job.checkpoint.get("merge_attempted") for job in merging)


def candidate_retry_error(session, loop, cycle, clock):
    """One eligibility rule for controls, the operator action and worker revalidation."""
    if not cycle or cycle.state != "attention" or cycle.stage not in MODEL_STEPS | {"verify"}:
        return "Only an unpublished development candidate can continue in a new cycle."
    jobs = list(session.scalars(select(Job).where(Job.cycle_id == cycle.id)))
    if any(job.state in ("running", "reaping") for job in jobs):
        return "Wait for execution cleanup before continuing the candidate."
    if any(job.stage in ("publish", "merge", "deploy") for job in jobs):
        return "Publication outcomes require reconciliation, not a new candidate cycle."
    last = max(jobs, key=lambda job: job.sequence, default=None)
    exhausted = (
        cycle.deadline <= clock
        or cycle.tokens >= cycle.config["max_tokens"]
        or cycle.model_calls >= cycle.config["max_model_calls"]
        or (
            cycle.iteration >= cycle.config["max_iterations"]
            and cycle.stage in ("verify", "review")
            and last
            and last.state == "succeeded"
        )
    )
    if not exhausted:
        return "Reconcile the interrupted stage within its remaining cycle budget."
    candidate = cycle.context.get("candidate")
    if not candidate or digest(candidate) != cycle.context.get("candidate_digest"):
        return "No intact saved candidate is available."
    try:
        sha(cycle.context.get("base_sha"))
    except ValueError:
        return "The saved candidate's repository base is unavailable."
    if cycle.context.get("repository_id") != cycle.config["repository_id"]:
        return "The saved candidate's repository identity changed."
    if (
        not connections_match(session, loop.config, loop.project_id)
        or parallel_developer_limit(cycle.config) != parallel_developer_limit(loop.config)
        or any(
            cycle.config.get(key) != value
            for key, value in loop.config.items()
            if key != "parallel_developers"
        )
        or direction_changed(session, cycle)
    ):
        return "The target, connections or operator decisions changed; start a fresh cycle."
    return None


class DevelopmentRepository:
    def __init__(self, engine):
        self.engine = engine
        self.workspace = WorkspaceRepository(engine)

    @contextmanager
    def transaction(self):
        with Session(self.engine) as session, session.begin():
            lock_capacity(session)
            yield session

    def snapshot(self, project_id):
        with self.transaction() as session:
            require(session, Project, project_id)
            loop = session.get(Loop, project_id)
            cycles = list(
                session.scalars(
                    select(Cycle)
                    .where(Cycle.project_id == project_id)
                    .order_by(Cycle.number.desc())
                    .limit(30)
                )
            )
            current = cycles[0] if cycles else None
            clock = db_time(session)
            retry_available = bool(
                loop
                and loop.state == "attention"
                and candidate_retry_error(session, loop, current, clock) is None
            )
            recovery_error = reconcile_error(session, loop, current, clock)
            return {
                "loop": record(loop) if loop else None,
                "cycles": [self.cycle_view(session, cycle) for cycle in cycles],
                "latest_release": next(
                    iter(project_changelog(session, project_id, limit=1)["entries"]), None
                ),
                "retry_candidate_available": retry_available,
                "reconcile_available": recovery_error is None,
                "recovery_reason": (
                    recovery_error or ""
                    if loop and loop.state == "attention" and not retry_available
                    else ""
                ),
            }

    def changelog(self, project_id, *, limit=20, before=None):
        with Session(self.engine) as session:
            require(session, Project, project_id)
            return project_changelog(session, project_id, limit=limit, before=before)

    @staticmethod
    def cycle_view(session, cycle):
        result = record(cycle)
        result["attempt_limit"] = cycle.config.get("max_iterations", 1)
        result["token_limit"] = cycle.config["max_tokens"]
        result["model_call_limit"] = cycle.config["max_model_calls"]
        result["model"] = cycle.config["model"]
        result["reasoning_effort"] = cycle.config.get("reasoning_effort")
        result["codex_timeout_minutes"] = cycle.config.get("codex_timeout_minutes")
        # Return bounded operator evidence, not repeated copies of full source artifacts.
        result["context"] = {
            key: value
            for key, value in result["context"].items()
            if key not in ("source", "candidate", "develop", "previous_cycles")
        }
        if "verify" in result["context"]:
            verification = dict(result["context"]["verify"])
            verification.pop("images", None)
            result["context"]["verify"] = verification
        result["jobs"] = [
            {
                key: value
                for key, value in record(job).items()
                if key not in ("output", "checkpoint")
            }
            for job in session.scalars(
                select(Job).where(Job.cycle_id == cycle.id).order_by(Job.sequence)
            )
        ]
        return result

    def save_config(self, project_id, data, key):
        def action(session):
            lock_capacity(session)
            project = require(session, Project, project_id, lock=True)
            loop = session.get(Loop, project_id)
            check_version(loop, data["version"])
            if loop and loop.state != "stopped":
                raise WorkspaceError(
                    "conflict", "Stop the loop before changing its deployment target."
                )
            if (
                not project.repository
                or project.repository.casefold() == "thibaultleveau/infinite_app_builder"
            ):
                raise WorkspaceError(
                    "invalid_target", "Select a separate repository for this project."
                )
            connections = {
                kind: require(session, Connection, kind) for kind in ("github", "codex", "ssh")
            }
            if any(c.status != "connected" for c in connections.values()):
                raise WorkspaceError(
                    "connection_required",
                    "Verify GitHub, Codex and SSH before configuring execution.",
                )
            if not connections["codex"].details.get("response_verified"):
                raise WorkspaceError(
                    "connection_required", "Verify a Codex response in Settings first."
                )
            repository_id = project.source.get("repository_id") or next(
                (
                    r["id"]
                    for r in connections["github"].details.get("repositories", [])
                    if r["name"].casefold() == project.repository.casefold()
                ),
                None,
            )
            if not repository_id:
                raise WorkspaceError(
                    "connection_required", "Refresh GitHub repository access first."
                )
            root = PurePosixPath(connections["ssh"].config["base_path"])
            directory = PurePosixPath(data["directory"])
            if directory == root or not directory.is_relative_to(root):
                raise WorkspaceError(
                    "invalid_target",
                    "Choose a separate target folder inside the verified SSH workspace.",
                )
            config = {
                **{k: v for k, v in data.items() if k != "version"},
                "repository": project.repository,
                "repository_id": repository_id,
                "connections": {kind: c.version for kind, c in connections.items()},
                "ssh": connections["ssh"].config,
                "model": connections["codex"].config["model"],
            }
            if loop is None:
                loop = Loop(project_id=project_id, repository_key=project.repository.casefold())
                session.add(loop)
            loop.config = config
            loop.repository_key = project.repository.casefold()
            loop.version = data["version"] + 1
            session.flush()
            return record(loop)

        return self.workspace.mutate(key, f"development-config:{project_id}", data, action)

    def action(self, project_id, data, key):
        def action(session):
            lock_capacity(session)
            loop = require(session, Loop, project_id)
            check_version(loop, data["version"])
            clock = db_time(session)
            cycles = list(
                session.scalars(
                    select(Cycle)
                    .where(
                        Cycle.project_id == project_id, Cycle.state.in_(("running", "attention"))
                    )
                    .order_by(Cycle.number.desc())
                )
            )
            current = cycles[0] if cycles else None
            requested = data["action"]
            if requested == "stop":
                loop.state, loop.reason = "stopped", "Stopped by the operator."
                for cycle in cycles:
                    cycle.context = {**cycle.context, "continuation_requested": False}
                    cycle.state, cycle.reason, cycle.finished_at = "cancelled", loop.reason, clock
                    for job in session.scalars(
                        select(Job).where(
                            Job.cycle_id == cycle.id, Job.state.in_(("queued", "running"))
                        )
                    ):
                        job.state = (
                            "reaping"
                            if job.consumer in ("runner", "codex") and job.state == "running"
                            else "cancelled"
                        )
            elif requested == "pause":
                if loop.state != "running":
                    raise WorkspaceError("conflict", "Only a running loop can be paused.")
                loop.state, loop.reason = (
                    "paused",
                    "Paused; any in-flight stage may finish, then scheduling waits.",
                )
            else:
                if not connections_match(session, loop.config, project_id):
                    raise WorkspaceError(
                        "connection_required",
                        "Connections changed. Stop, verify and save deployment settings again.",
                    )
                preferences = require(session, LoopSettings, project_id)
                if preferences.template_id == "custom" or not preferences.objective.strip():
                    raise WorkspaceError(
                        "invalid_input", "Save a workflow template and application objective first."
                    )
                if requested == "start":
                    if loop.state != "stopped":
                        raise WorkspaceError("conflict", "This loop has already started.")
                    if development_occupied(session, project_id):
                        raise WorkspaceError(
                            "conflict", "Wait for the previous task cleanup to finish."
                        )
                    loop.next_cycle_at = clock
                elif requested == "resume":
                    if loop.state != "paused":
                        raise WorkspaceError("conflict", "Only a paused loop can be resumed.")
                    if (
                        current
                        and current.deadline <= clock
                        and not current.context.get("continuation_requested")
                    ):
                        raise WorkspaceError(
                            "conflict", "The paused cycle expired. Stop it and start a fresh cycle."
                        )
                elif requested == "retry_candidate":
                    if loop.state != "attention":
                        raise WorkspaceError(
                            "conflict", "Only a stopped-for-attention cycle can continue."
                        )
                    error = candidate_retry_error(session, loop, current, clock)
                    if error:
                        raise WorkspaceError("conflict", error)
                    current.context = {**current.context, "continuation_requested": True}
                    loop.next_cycle_at = clock
                elif requested == "reconcile":
                    error = reconcile_error(session, loop, current, clock)
                    if error:
                        if candidate_retry_error(session, loop, current, clock) is None:
                            error = "The cycle budget is exhausted. Continue the saved candidate."
                        raise WorkspaceError("conflict", error)
                    jobs = list(session.scalars(select(Job).where(Job.cycle_id == current.id)))
                    interrupted = [job for job in jobs if job.state == "attention"]
                    for job in interrupted:
                        job.state, job.owner, job.ready_at = "queued", None, clock
                    current.state, current.reason, current.finished_at = "running", "", None
                loop.state, loop.reason = "running", "Execution requested."
            loop.version += 1
            session.flush()
            return record(loop)

        return self.workspace.mutate(key, f"development-action:{project_id}", data, action)

    @staticmethod
    def attention(session, cycle, reason):
        cycle.state, cycle.reason = "attention", reason
        loop = require(session, Loop, cycle.project_id)
        if loop.state != "stopped":
            loop.state, loop.reason = "attention", reason
            loop.version += 1

    @staticmethod
    def queue(session, cycle, stage, delay=0):
        sequence = (
            session.scalar(select(func.max(Job.sequence)).where(Job.cycle_id == cycle.id)) or 0
        ) + 1
        tasks = (
            cycle.context.get("partition", {}).get("tasks", [{}]) if stage == "develop" else [{}]
        )
        for offset, task in enumerate(tasks):
            session.add(
                Job(
                    cycle_id=cycle.id,
                    sequence=sequence + offset,
                    stage=stage,
                    consumer=CONSUMERS[stage],
                    batch=cycle.iteration,
                    task=task,
                    ready_at=db_time(session) + timedelta(seconds=delay),
                )
            )
        cycle.stage = stage

    def tick(self):
        with self.transaction() as session:
            clock = db_time(session)
            # Repair only a provable legacy misclassification on a stopped-for-
            # attention cycle. Keep usage, artifacts, terminal history and state.
            for cycle in session.scalars(
                select(Cycle).where(
                    Cycle.state == "attention", Cycle.reason == LEGACY_INTERRUPTION_REASON
                )
            ):
                loop = require(session, Loop, cycle.project_id)
                if loop.state != "attention" or loop.reason != LEGACY_INTERRUPTION_REASON:
                    continue
                for job in session.scalars(
                    select(Job).where(
                        Job.cycle_id == cycle.id, Job.reason == LEGACY_INTERRUPTION_REASON
                    )
                ):
                    if cycle.tokens <= cycle.config["max_tokens"] and (
                        not job.token_limit or job.tokens <= job.token_limit
                    ):
                        continue
                    if reason := token_budget_reason(cycle, job):
                        job.reason = reason
                        self.attention(session, cycle, reason)
                        break
            for job in session.scalars(
                select(Job).where(Job.state == "running", Job.lease_until <= clock)
            ):
                job.state = "reaping" if job.consumer in ("runner", "codex") else "attention"
                self.attention(
                    session,
                    require(session, Cycle, job.cycle_id),
                    job.reason or "The stage lease expired. Its outcome needs reconciliation.",
                )
            for cycle in session.scalars(
                select(Cycle).where(Cycle.state == "running", Cycle.deadline <= clock)
            ):
                self.attention(session, cycle, "The cycle runtime budget was exhausted.")
                for job in session.scalars(
                    select(Job).where(
                        Job.cycle_id == cycle.id, Job.state.in_(("queued", "running"))
                    )
                ):
                    job.state = (
                        "reaping"
                        if job.consumer in ("runner", "codex") and job.state == "running"
                        else "attention"
                    )
            for cycle in session.scalars(select(Cycle).where(Cycle.state == "running")):
                if not direction_changed(session, cycle):
                    continue
                jobs = list(session.scalars(select(Job).where(Job.cycle_id == cycle.id)))
                for job in jobs:
                    if job.state == "queued":
                        job.state, job.reason = (
                            "cancelled",
                            "Superseded by a newer operator decision.",
                        )
                if not any(job.state in ("running", "reaping") for job in jobs):
                    cycle.state, cycle.reason, cycle.finished_at = (
                        "cancelled",
                        "Superseded by a newer operator decision.",
                        clock,
                    )
                    require(session, Loop, cycle.project_id).next_cycle_at = clock
            session.flush()
            for loop in session.scalars(
                select(Loop).where(Loop.state == "running", Loop.next_cycle_at <= clock)
            ):
                if session.scalar(
                    select(Cycle.id)
                    .where(Cycle.project_id == loop.project_id, Cycle.state == "running")
                    .limit(1)
                ):
                    continue
                if not connections_match(session, loop.config, loop.project_id):
                    loop.state, loop.reason = (
                        "attention",
                        "A provider connection changed; verify and save execution settings again.",
                    )
                    loop.version += 1
                    continue
                preferences = require(session, LoopSettings, loop.project_id)
                if preferences.template_id == "custom" or not preferences.objective.strip():
                    loop.state, loop.reason = (
                        "attention",
                        "Save an objective and workflow template before continuing.",
                    )
                    loop.version += 1
                    continue
                previous = list(
                    session.scalars(
                        select(Cycle)
                        .where(Cycle.project_id == loop.project_id)
                        .order_by(Cycle.number.desc())
                        .limit(5)
                    )
                )
                continued = (
                    previous[0]
                    if previous and previous[0].context.get("continuation_requested")
                    else None
                )
                if continued:
                    error = candidate_retry_error(session, loop, continued, clock)
                    if error:
                        continued.context = {**continued.context, "continuation_requested": False}
                        loop.state, loop.reason = "attention", error
                        loop.version += 1
                        continue
                loop.cycle_count += 1
                carry = {}
                if continued:
                    verification = dict(continued.context.get("verify") or {})
                    verification.pop("images", None)
                    carry = {
                        "candidate": continued.context["candidate"],
                        "candidate_digest": continued.context["candidate_digest"],
                        "continuation": {
                            "cycle": continued.number,
                            "base_sha": continued.context["base_sha"],
                            "repository_id": continued.context["repository_id"],
                            "evidence": {
                                "reason": continued.reason,
                                "verify": verification,
                                "review": continued.context.get("review"),
                            },
                        },
                    }
                    continued.context = {
                        **continued.context,
                        "continuation_requested": False,
                        "continued_in_cycle": loop.cycle_count,
                    }
                    continued.state = "cancelled"
                    continued.finished_at = continued.finished_at or clock
                    for job in session.scalars(
                        select(Job).where(Job.cycle_id == continued.id, Job.state == "queued")
                    ):
                        job.state = "cancelled"
                releases = project_changelog(session, loop.project_id, limit=10)["entries"]
                follow_ups = (
                    session.scalar(
                        select(Cycle.context["review"]["follow_ups"]).where(
                            Cycle.id == releases[0]["cycle_id"]
                        )
                    )
                    if releases
                    else []
                )
                cycle = Cycle(
                    project_id=loop.project_id,
                    number=loop.cycle_count,
                    objective=preferences.objective,
                    instruction=preferences.instruction,
                    template_id=preferences.template_id,
                    template_version=preferences.template_version,
                    config={
                        **loop.config,
                        "parallel_developers": parallel_developer_limit(loop.config),
                        "max_iterations": preferences.max_iterations,
                        "stop_on_failure": preferences.stop_on_failure,
                    },
                    deadline=clock + timedelta(minutes=preferences.max_runtime_minutes),
                    context={
                        **carry,
                        "release_notes_version": 1,
                        "project_guidance_version": 1,
                        "recent_releases": releases,
                        "deferred_improvements": follow_ups or [],
                        "operator_decisions": decision_context(session, loop.project_id),
                        "parallel_developers": parallel_developer_limit(loop.config),
                        "previous_cycles": [
                            {
                                "number": p.number,
                                "state": p.state,
                                "analysis": p.context.get("analyse"),
                                "release": p.context.get("deploy"),
                            }
                            for p in previous
                        ],
                    },
                )
                session.add(cycle)
                session.flush()
                self.queue(session, cycle, "snapshot")

    def claim(self, consumer, owner):
        with self.transaction() as session:
            clock = db_time(session)
            candidates = session.execute(
                select(Job, Cycle, Loop)
                .join(Cycle, Job.cycle_id == Cycle.id)
                .join(Loop, Cycle.project_id == Loop.project_id)
                .where(
                    Job.consumer == consumer,
                    Job.state == "queued",
                    Job.ready_at <= clock,
                    Cycle.state == "running",
                    Cycle.deadline > clock,
                    Loop.state == "running",
                )
                .order_by(Job.ready_at, Job.created_at)
            ).all()
            if (
                consumer == "codex"
                and session.scalar(
                    select(func.count())
                    .select_from(Job)
                    .where(Job.consumer == "codex", Job.state.in_(("running", "reaping")))
                )
                >= MAX_PARALLEL_DEVELOPERS
            ):
                return None
            for job, cycle, _loop in candidates:
                if direction_changed(session, cycle):
                    continue
                if not connections_match(session, cycle.config, cycle.project_id):
                    job.state = "attention"
                    self.attention(
                        session, cycle, "A provider connection changed; execution was fenced."
                    )
                    continue
                if consumer in ("runner", "codex"):
                    occupied = session.scalar(
                        select(func.count()).select_from(Attempt).where(Attempt.state.in_(OCCUPIED))
                    ) + development_occupied(session)
                    if occupied >= session.get(Capacity, 1).maximum:
                        return None
                    local = session.scalar(
                        select(func.count())
                        .select_from(Attempt)
                        .join(Run, Attempt.run_id == Run.id)
                        .where(Attempt.state.in_(OCCUPIED), Run.project_id == cycle.project_id)
                    ) + development_occupied(session, cycle.project_id)
                    limits = require(session, LoopSettings, cycle.project_id)
                    if local >= limits.max_concurrency:
                        continue
                if job.stage in MODEL_STEPS:
                    if (
                        cycle.model_calls >= cycle.config["max_model_calls"]
                        or cycle.tokens >= cycle.config["max_tokens"]
                    ):
                        job.state = "attention"
                        job.reason = token_budget_reason(cycle) or (
                            "The cycle model-call budget is exhausted "
                            f"({cycle.model_calls} / {cycle.config['max_model_calls']} calls)."
                        )
                        self.attention(session, cycle, job.reason)
                        continue
                    running = list(
                        session.scalars(
                            select(Job).where(
                                Job.cycle_id == cycle.id,
                                Job.consumer == "codex",
                                Job.state == "running",
                            )
                        )
                    )
                    reserved = sum(max(0, j.token_limit - j.tokens) for j in running)
                    available = cycle.config["max_tokens"] - cycle.tokens - reserved
                    queued = session.scalar(
                        select(func.count())
                        .select_from(Job)
                        .where(
                            Job.cycle_id == cycle.id, Job.consumer == "codex", Job.state == "queued"
                        )
                    )
                    if available <= 0:
                        continue
                    job.token_limit = min(MAX_MODEL_TOKENS, max(1, available // max(1, queued)))
                    cycle.model_calls += 1
                    # Usage is cumulative per invocation. Earlier attempts remain charged
                    # to the cycle; a reconciled invocation starts its own counter at zero.
                    job.tokens = 0
                job.state, job.owner = "running", owner
                job.reason, job.finished_at = "", None
                job.generation += 1
                job.lease_until = clock + timedelta(seconds=LEASE_SECONDS)
                session.flush()
                return {"job": record(job), "cycle": record(cycle)}
            return None

    @staticmethod
    def owned(session, identity, owner, generation):
        job = require(session, Job, identity)
        if (
            job.state != "running"
            or job.owner != owner
            or job.generation != generation
            or job.lease_until <= db_time(session)
        ):
            return None
        return job

    def progress(self, identity, owner, generation, checkpoint=None, tokens=None):
        with self.transaction() as session:
            job = self.owned(session, identity, owner, generation)
            if job is None:
                return False
            cycle = require(session, Cycle, job.cycle_id)
            loop = require(session, Loop, cycle.project_id)
            if tokens is not None:
                if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens < job.tokens:
                    job.reason = "The model reported invalid token usage; this stage was stopped."
                    return False
                cycle.tokens += tokens - job.tokens
                job.tokens = tokens
            if reason := progress_error(session, cycle, job, loop, db_time(session)):
                job.reason = reason
                return False
            if checkpoint is not None:
                job.checkpoint = checkpoint
            job.lease_until = db_time(session) + timedelta(seconds=LEASE_SECONDS)
            return True

    def finish(
        self, identity, owner, generation, output=None, reason="", *, cleaned=False, retryable=False
    ):
        with self.transaction() as session:
            job = self.owned(session, identity, owner, generation)
            if job is None:
                return False
            if job.consumer == "runner" and not cleaned:
                raise ValueError("Confirm isolated job cleanup before releasing capacity")
            cycle = require(session, Cycle, job.cycle_id)
            loop = require(session, Loop, cycle.project_id)
            clock = db_time(session)
            if direction_changed(session, cycle):
                job.state, job.reason, job.finished_at = (
                    "cancelled",
                    "Superseded by a newer operator decision.",
                    clock,
                )
                return False
            if cycle.state != "running":
                job.state, job.reason = (
                    "attention",
                    "A peer stage stopped; reconcile after all tasks finish.",
                )
                return False
            fence = job.reason or progress_error(session, cycle, job, loop, clock)
            failure = fence or reason
            if failure and retryable and not fence and job.consumer == "codex":
                if not cleaned:
                    raise ValueError("Confirm Codex process cleanup before scheduling a retry")
                history = job.checkpoint.get("codex_retry_history", [])
                if cycle.tokens >= cycle.config["max_tokens"]:
                    failure = token_budget_reason(cycle)
                elif cycle.model_calls >= cycle.config["max_model_calls"]:
                    failure = (
                        "The cycle model-call budget is exhausted; no automatic retry remains."
                    )
                elif len(history) >= len(CODEX_RETRY_DELAYS):
                    failure += (
                        " Automatic retries exhausted (2/2). Reconcile the saved stage to retry."
                    )
                else:
                    ready_at = clock + timedelta(seconds=CODEX_RETRY_DELAYS[len(history)])
                    if ready_at >= cycle.deadline:
                        failure += " Not enough cycle time remains for an automatic retry."
                    else:
                        job.checkpoint = {
                            **job.checkpoint,
                            "codex_retry_history": [
                                *history,
                                {
                                    "generation": generation,
                                    "reason": reason,
                                    "tokens": job.tokens,
                                    "failed_at": clock.isoformat(),
                                    "retry_at": ready_at.isoformat(),
                                },
                            ],
                        }
                        job.state, job.owner, job.lease_until = "queued", None, None
                        job.ready_at, job.finished_at = ready_at, None
                        job.reason = (
                            f"Codex was interrupted. Automatic retry {len(history) + 1}/"
                            f"{len(CODEX_RETRY_DELAYS)} is scheduled; no action is needed."
                        )
                        return False
            if failure:
                job.state, job.reason = (
                    "attention",
                    failure,
                )
                job.finished_at = clock
                self.attention(session, cycle, job.reason)
                return False
            context = dict(cycle.context)
            try:
                result = output["result"] if job.stage in MODEL_STEPS else output
                if job.stage == "develop":
                    change = Development.model_validate(result)
                    if job.task and any(f.path not in job.task["paths"] for f in change.files):
                        raise ValueError("Developer wrote outside its assignment")
                    peers = list(
                        session.scalars(
                            select(Job)
                            .where(
                                Job.cycle_id == cycle.id,
                                Job.stage == "develop",
                                Job.batch == job.batch,
                                Job.id != job.id,
                            )
                            .order_by(Job.sequence)
                        )
                    )
                    job.output, job.state, job.finished_at = output, "succeeded", clock
                    if any(peer.state != "succeeded" for peer in peers):
                        return True
                    changes = [
                        Development.model_validate(peer.output["result"])
                        for peer in sorted([*peers, job], key=lambda peer: peer.sequence)
                    ]
                    result = {
                        "summary": "\n".join(c.summary for c in changes)[:2000],
                        "files": [f.model_dump() for c in changes for f in c.files],
                    }
                transition = advance(
                    job.stage,
                    result,
                    context,
                    iteration=cycle.iteration,
                    max_iterations=cycle.config["max_iterations"],
                    stop_on_failure=cycle.config["stop_on_failure"],
                )
            except (KeyError, TypeError, ValueError):
                job.state, job.reason = (
                    "attention",
                    "Stage evidence is invalid; the cycle cannot advance.",
                )
                self.attention(session, cycle, job.reason)
                return False
            job.output, job.state, job.finished_at = output, "succeeded", clock
            cycle.context = context
            if transition.next_step:
                if transition.next_step in ("develop", "partition") and job.stage in (
                    "verify",
                    "review",
                ):
                    cycle.iteration += 1
                self.queue(session, cycle, transition.next_step, transition.delay_seconds)
            else:
                cycle.state, cycle.reason, cycle.finished_at = (
                    transition.outcome,
                    transition.reason,
                    clock,
                )
                if transition.outcome == "attention":
                    self.attention(session, cycle, transition.reason)
                elif cycle.template_id != "continuous_improvement":
                    loop.state, loop.reason = "stopped", transition.reason
                    loop.version += 1
                else:
                    seconds = (
                        loop.config["idle_minutes"] * 60
                        if transition.outcome == "idle"
                        else loop.config["cycle_delay_seconds"]
                    )
                    loop.next_cycle_at = clock + timedelta(seconds=seconds)
            return True

    def runner_ids(self, reaping=False):
        with self.transaction() as session:
            return set(
                session.scalars(
                    select(Job.id).where(
                        Job.consumer == "runner",
                        Job.state.in_(("reaping",) if reaping else ("running", "reaping")),
                    )
                )
            )

    def cleaned(self, identity):
        with self.transaction() as session:
            job = require(session, Job, identity)
            if job.consumer == "runner" and job.state == "reaping":
                cycle = require(session, Cycle, job.cycle_id)
                job.state = "cancelled" if cycle.state == "cancelled" else "attention"
                job.reason = job.reason or "Isolated job removed; execution capacity released."

    def codex_cleaned(self, identity, owner, generation):
        """Called only after the connector has terminated the complete subprocess group."""
        with self.transaction() as session:
            job = require(session, Job, identity)
            if (
                job.consumer == "codex"
                and job.state == "reaping"
                and job.owner == owner
                and job.generation == generation
            ):
                cycle = require(session, Cycle, job.cycle_id)
                job.state = "cancelled" if cycle.state == "cancelled" else "attention"
                job.reason = job.reason or "Codex process cleanup confirmed; capacity released."

    def recover_codex(self, owner):
        """New connector owns the volume lock inherited by all prior Codex children."""
        with self.transaction() as session:
            for job in session.scalars(
                select(Job).where(
                    Job.consumer == "codex",
                    Job.state.in_(("running", "reaping")),
                    Job.owner != owner,
                )
            ):
                cycle = require(session, Cycle, job.cycle_id)
                job.state = "cancelled" if cycle.state == "cancelled" else "attention"
                if cycle.state != "cancelled":
                    self.attention(
                        session, cycle, "The connector restarted; reconcile interrupted tasks."
                    )
