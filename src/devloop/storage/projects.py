"""Short, fenced PostgreSQL transactions for the single continuous workflow."""

from datetime import timedelta

from sqlalchemy import cast, func, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Session, aliased

from devloop.storage.connections_models import Connection, ConnectionJob
from devloop.storage.database import db_time
from devloop.storage.models import Cycle, Heartbeat, Job, Project, ToolCall
from devloop.storage.sources import project_source
from devloop.storage.workspace import (
    WorkspaceError,
    WorkspaceRepository,
    check_version,
    record,
    require,
)
from devloop.workflow.loop import STAGES, advance, phase, source_files


def lock(session):
    # Same lock as provider setup, so connection changes fence execution atomically.
    session.execute(text("SELECT pg_advisory_xact_lock(9040004)"))


def current(session, project_id):
    return session.scalar(
        select(Cycle).where(Cycle.project_id == project_id, Cycle.state == "active")
    )


def connections(session, project):
    values = {}
    for kind in ("github", "codex", "ssh"):
        row = session.get(Connection, kind)
        if row is None or row.status != "connected":
            raise WorkspaceError(
                "connection_required", f"Connect {kind.upper()} in Settings first."
            )
        values[kind] = row
    saved = project.source["ssh"]
    if any(
        saved.get(k) != values["ssh"].config.get(k)
        for k in ("host", "port", "username", "base_path", "host_fingerprint")
    ):
        raise WorkspaceError(
            "connection_changed", "The selected SSH connection changed. Select the target again."
        )
    return {
        **project.target,
        "repository": project.repository,
        "repository_id": project.source["repository_id"],
        "installation_id": project.source["installation_id"],
        "directory": saved["directory"],
        "ssh": values["ssh"].config,
        "model": values["codex"].config.get("model"),
        "reasoning_effort": "xhigh",
        "connections": {k: v.version for k, v in values.items()},
    }


def authorized(session, project, cycle):
    return project.enabled and all(
        (row := session.get(Connection, kind)) is not None
        and row.status == "connected"
        and row.version == version
        for kind, version in cycle.config["connections"].items()
    )


def enqueue(session, cycle, stage):
    cycle.phase = stage
    session.add(Job(cycle_id=cycle.id, stage=stage, consumer=STAGES[stage]))


class ProjectRepository(WorkspaceRepository):
    def projects(self):
        with Session(self.engine) as session:
            return [record(p) for p in session.scalars(select(Project).order_by(Project.name_key))]

    def project(self, identity):
        with Session(self.engine) as session:
            return record(require(session, Project, identity))

    def save_project(self, data, key, identity=None):
        def action(session):
            lock(session)
            if identity:
                project = require(session, Project, identity, lock=True)
                check_version(project, data["version"])
                active = current(session, identity)
                if project.enabled or (
                    active
                    and (
                        session.scalar(
                            select(Job.id).where(
                                Job.cycle_id == active.id, Job.state.in_(("running", "reaping"))
                            )
                        )
                        or session.scalar(
                            select(ToolCall.id)
                            .join(Job)
                            .where(
                                Job.cycle_id == active.id,
                                ToolCall.state.in_(("queued", "running")),
                            )
                        )
                    )
                ):
                    raise WorkspaceError(
                        "conflict",
                        "Stop the project and wait for execution to finish before editing.",
                    )
                if active:
                    active.state = "cancelled"
                    for job in session.scalars(
                        select(Job).where(Job.cycle_id == active.id, Job.state != "completed")
                    ):
                        job.state = "completed"
                project.version += 1
            else:
                project = Project(
                    repository=data["repository"], source=project_source(session, data)
                )
                session.add(project)
            project.name, project.name_key = data["name"], data["name"].casefold()
            project.objective, project.target = data["objective"], data["target"]
            project.updated_at = db_time(session)
            session.flush()
            return record(project)

        return self.mutate(key, f"project:{identity or 'new'}", data, action)

    def switch(self, identity, data, key):
        def action(session):
            lock(session)
            project = require(session, Project, identity, lock=True)
            check_version(project, data["version"])
            active = current(session, identity)
            if data["enabled"]:
                config = connections(session, project)
                if active:
                    # Resume the same feature and goal with the same target identity.
                    if any(
                        active.config.get(k) != config.get(k)
                        for k in (
                            "repository_id",
                            "installation_id",
                            "directory",
                            "ssh",
                            "model",
                            "public_url",
                            "port",
                            "proxy_socket",
                        )
                    ):
                        raise WorkspaceError(
                            "connection_changed",
                            "The active cycle belongs to a different target or model. "
                            "Save the project while stopped to begin afresh.",
                        )
                    active.config = config
                    for job in session.scalars(
                        select(Job).where(Job.cycle_id == active.id, Job.state == "error")
                    ):
                        job.state, job.reason = "queued", ""
            project.enabled, project.reason = data["enabled"], ""
            project.version += 1
            project.updated_at = db_time(session)
            session.flush()
            return record(project)

        return self.mutate(key, f"switch:{identity}", data, action)

    def set_next_loop_priority(self, identity, data, key):
        def action(session):
            lock(session)
            project = require(session, Project, identity, lock=True)
            check_version(project, data["version"])
            project.next_loop_priority = data["priority"]
            project.version += 1
            project.updated_at = db_time(session)
            session.flush()
            return record(project)

        return self.mutate(key, f"next-loop-priority:{identity}", data, action)

    def heartbeat(self, kind, owner, revision):
        with Session(self.engine) as session, session.begin():
            session.execute(
                insert(Heartbeat)
                .values(kind=kind, identity=owner, revision=revision, seen_at=db_time(session))
                .on_conflict_do_update(
                    index_elements=[Heartbeat.kind],
                    set_={"identity": owner, "revision": revision, "seen_at": db_time(session)},
                )
            )

    def tick(self):
        with Session(self.engine) as session, session.begin():
            lock(session)
            timestamp = db_time(session)
            for job in session.scalars(
                select(Job).where(Job.state == "running", Job.lease_until < timestamp)
            ):
                job.state = "reaping"  # Only the owning service can confirm subprocess cleanup.
            for project in session.scalars(select(Project).where(Project.enabled.is_(True))):
                active = current(session, project.id)
                if active:
                    if not authorized(session, project, active):
                        project.enabled, project.reason = (
                            False,
                            "A connection changed. Verify it and start again.",
                        )
                        project.version += 1
                    continue
                number = (
                    session.scalar(
                        select(func.max(Cycle.number)).where(Cycle.project_id == project.id)
                    )
                    or 0
                ) + 1
                try:
                    config = connections(session, project)
                except WorkspaceError as error:
                    project.enabled, project.reason = False, error.message
                    project.version += 1
                    continue
                history = list(
                    session.scalars(
                        select(Cycle.feature)
                        .where(Cycle.project_id == project.id, Cycle.state == "released")
                        .order_by(Cycle.number.desc())
                        .limit(10)
                    )
                )
                cycle = Cycle(
                    project_id=project.id,
                    number=number,
                    objective=project.objective,
                    config=config,
                    context={
                        "recent_releases": history,
                        "priority": project.next_loop_priority,
                    },
                )
                session.add(cycle)
                # Creation, consumption and enqueue commit together under the same
                # lock as operator writes. Resuming an existing cycle never consumes it.
                if project.next_loop_priority:
                    project.next_loop_priority = ""
                    project.version += 1
                    project.updated_at = timestamp
                session.flush()
                enqueue(session, cycle, "snapshot")

    def claim(self, consumer, owner):
        with Session(self.engine) as session, session.begin():
            lock(session)
            # Provider setup and work are mutually exclusive; account state has one owner.
            if session.scalar(
                select(ConnectionJob.id)
                .where(
                    ConnectionJob.kind == consumer, ConnectionJob.status.in_(("queued", "running"))
                )
                .limit(1)
            ):
                return None
            for job in session.scalars(
                select(Job)
                .where(Job.consumer == consumer, Job.state == "queued")
                .order_by(Job.created_at)
            ):
                cycle = require(session, Cycle, job.cycle_id)
                project = require(session, Project, cycle.project_id)
                if cycle.state != "active" or not authorized(session, project, cycle):
                    continue
                if session.scalar(
                    select(ToolCall.id)
                    .where(ToolCall.job_id == job.id, ToolCall.state.in_(("queued", "running")))
                    .limit(1)
                ):
                    continue
                job.state, job.owner = "running", owner
                job.generation += 1
                job.lease_until = db_time(session) + timedelta(seconds=30)
                session.flush()
                return {"cycle": record(cycle), "job": record(job)}
        return None

    def progress(
        self,
        identity,
        owner,
        generation,
        *,
        checkpoint=None,
        thread=None,
        goal=None,
        tokens=None,
        usage_thread=None,
    ):
        with Session(self.engine) as session, session.begin():
            lock(session)
            job = require(session, Job, identity)
            cycle = require(session, Cycle, job.cycle_id)
            project = require(session, Project, cycle.project_id)
            timestamp = db_time(session)
            if (
                job.owner != owner
                or job.generation != generation
                or job.state != "running"
                or job.lease_until <= timestamp
            ):
                return False
            if tokens is not None:
                # Codex reports cumulative thread usage, including after a resume or
                # verification correction. Each distinct planning thread counts once too.
                usage = dict(
                    session.scalar(select(Cycle.context["usage"]).where(Cycle.id == cycle.id)) or {}
                )
                key = usage_thread or f"{job.id}:{generation}"
                prior = usage.get(key, 0)
                if tokens > prior:
                    cycle.tokens += tokens - prior
                    usage[key] = tokens
                    cycle.context = Cycle.context.op("||")(cast({"usage": usage}, JSONB))
            if not authorized(session, project, cycle):
                return False
            if checkpoint is not None:
                job.checkpoint = {**job.checkpoint, **checkpoint}
            if thread:
                cycle.thread_id = thread
            if goal:
                cycle.goal_status = goal
            job.lease_until = timestamp + timedelta(seconds=30)
            return True

    def finish(
        self, identity, owner, generation, *, output=None, error="", cancelled=False, retry=False
    ):
        with Session(self.engine) as session, session.begin():
            lock(session)
            job = require(session, Job, identity)
            if (
                job.owner != owner
                or job.generation != generation
                or job.state not in ("running", "reaping")
            ):
                return
            cycle = require(session, Cycle, job.cycle_id)
            project = require(session, Project, cycle.project_id)
            expired = job.state == "reaping" or job.lease_until <= db_time(session)
            job.owner, job.lease_until = None, None
            if expired or cancelled or retry or not authorized(session, project, cycle):
                job.state = "queued"
                return
            if error:
                job.state, job.reason = "error", error
                project.enabled, project.reason = False, error
                project.version += 1
                return
            try:
                next_stage = advance(cycle, job.stage, output)
            except (ValueError, KeyError, TypeError) as problem:
                job.state, job.reason = "error", f"Cannot accept {job.stage}: {str(problem)[:300]}"
                project.enabled, project.reason = False, job.reason
                project.version += 1
                return
            job.state, job.output = (
                "completed",
                {k: v for k, v in output.items() if k not in ("files", "source")},
            )
            session.flush()
            if next_stage:
                enqueue(session, cycle, next_stage)
            else:
                cycle.state, cycle.released_at = "released", db_time(session)
                project.reason = ""

    def recover(self, consumer, owner):
        """Call only after exclusive credential ownership / actual runner cleanup."""
        with Session(self.engine) as session, session.begin():
            lock(session)
            for job in session.scalars(
                select(Job).where(
                    Job.consumer == consumer,
                    Job.owner != owner,
                    Job.state.in_(("running", "reaping")),
                )
            ):
                job.state, job.owner, job.lease_until = "queued", None, None
            if consumer == "runner":
                for call in session.scalars(
                    select(ToolCall).where(ToolCall.state.in_(("queued", "running")))
                ):
                    call.state = "cancelled"
                    call.result = {
                        "success": False,
                        "text": "Execution interrupted; workspace restored from the last "
                        "completed command.",
                    }

    def tool_request(self, identity, owner, generation, key, tool, arguments):
        with Session(self.engine) as session, session.begin():
            lock(session)
            job = require(session, Job, identity)
            cycle = require(session, Cycle, job.cycle_id)
            project = require(session, Project, cycle.project_id)
            if (
                job.owner != owner
                or job.generation != generation
                or job.state != "running"
                or job.lease_until <= db_time(session)
                or not authorized(session, project, cycle)
            ):
                return None
            call = session.scalar(
                select(ToolCall).where(ToolCall.job_id == identity, ToolCall.call_key == key)
            )
            if call is None:
                call = ToolCall(
                    job_id=identity,
                    call_key=key,
                    generation=generation,
                    tool=tool,
                    arguments=arguments,
                )
                session.add(call)
                session.flush()
            return record(call)

    def tool_result(self, identity):
        with Session(self.engine) as session:
            return record(require(session, ToolCall, identity))

    def claim_tool(self, owner):
        with Session(self.engine) as session, session.begin():
            lock(session)
            for call in session.scalars(
                select(ToolCall).where(ToolCall.state == "queued").order_by(ToolCall.created_at)
            ):
                job = require(session, Job, call.job_id)
                cycle = require(session, Cycle, job.cycle_id)
                project = require(session, Project, cycle.project_id)
                if (
                    call.generation != job.generation
                    or job.state != "running"
                    or job.lease_until <= db_time(session)
                    or not authorized(session, project, cycle)
                ):
                    call.state, call.result = (
                        "cancelled",
                        {"success": False, "text": "Execution stopped."},
                    )
                    continue
                call.state, call.owner = "running", owner
                call.lease_until = db_time(session) + timedelta(seconds=30)
                session.flush()
                return {"call": record(call), "cycle": record(cycle)}
        return None

    def tool_progress(self, identity, owner):
        with Session(self.engine) as session, session.begin():
            lock(session)
            call = require(session, ToolCall, identity)
            job = require(session, Job, call.job_id)
            cycle = require(session, Cycle, job.cycle_id)
            project = require(session, Project, cycle.project_id)
            if (
                call.owner != owner
                or call.state != "running"
                or call.lease_until <= db_time(session)
                or call.generation != job.generation
                or job.state != "running"
                or job.lease_until <= db_time(session)
                or not authorized(session, project, cycle)
            ):
                return False
            call.lease_until = db_time(session) + timedelta(seconds=30)
            return True

    def finish_tool(self, identity, owner, result, files=None):
        with Session(self.engine) as session, session.begin():
            lock(session)
            call = require(session, ToolCall, identity)
            if call.owner != owner or call.state != "running":
                return
            job = require(session, Job, call.job_id)
            cycle = require(session, Cycle, job.cycle_id)
            if (
                call.generation != job.generation
                or job.state != "running"
                or job.lease_until <= db_time(session)
                or call.lease_until <= db_time(session)
            ):
                call.state = "cancelled"
                call.result = {"success": False, "text": "Execution ownership expired."}
                return
            if files is not None:
                cycle.context = Cycle.context.op("||")(
                    cast({"candidate": source_files(files)}, JSONB)
                )
            call.state, call.result = "completed", result
            call.owner, call.lease_until = None, None

    def snapshot(self, identity):
        with Session(self.engine) as session:
            # A scheduler commit between reads must not show the same priority
            # both pending on the project and already consumed by a new cycle.
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            project = require(session, Project, identity)
            active = current(session, identity)
            published, deployed = aliased(Job), aliased(Job)
            rows = list(
                session.execute(
                    select(
                        Cycle.number,
                        Cycle.feature,
                        Cycle.released_at,
                        deployed.output["revision"].astext.label("revision"),
                        deployed.output["url"].astext.label("url"),
                        published.output["url"].astext.label("pull_request"),
                    )
                    # Completed jobs already retain the accepted release receipts.
                    # Even projecting a JSON key from historical contexts forces
                    # PostgreSQL to decompress their source/candidate artifacts.
                    .join(
                        published,
                        (published.cycle_id == Cycle.id)
                        & (published.stage == "publish")
                        & (published.state == "completed"),
                    )
                    .join(
                        deployed,
                        (deployed.cycle_id == Cycle.id)
                        & (deployed.stage == "deploy")
                        & (deployed.state == "completed"),
                    )
                    .where(Cycle.project_id == identity, Cycle.state == "released")
                    .order_by(Cycle.number.desc())
                    .limit(30)
                )
            )
            jobs = (
                list(session.scalars(select(Job.state).where(Job.cycle_id == active.id)))
                if active
                else []
            )
            timestamp = db_time(session)
            services = {
                h.kind: h.seen_at > timestamp - timedelta(seconds=20)
                for h in session.scalars(select(Heartbeat))
            }
            return {
                "project_id": project.id,
                "project_version": project.version,
                "enabled": project.enabled,
                "phase": phase(active.phase) if active else "stopped",
                "stage": active.phase if active else "",
                "feature": active.feature if active else "",
                "cycle_priority": (
                    session.scalar(
                        select(Cycle.context["priority"].astext).where(Cycle.id == active.id)
                    )
                    or ""
                )
                if active
                else "",
                "next_loop_priority": project.next_loop_priority,
                "cycle": active.number if active else None,
                "reason": project.reason,
                "goal_status": active.goal_status if active else "",
                "thread_id": active.thread_id if active else None,
                "tokens": session.scalar(
                    select(func.coalesce(func.sum(Cycle.tokens), 0)).where(
                        Cycle.project_id == identity
                    )
                ),
                "services": services,
                "working": any(state in ("running", "reaping") for state in jobs)
                or bool(
                    active
                    and session.scalar(
                        select(ToolCall.id)
                        .join(Job)
                        .where(
                            Job.cycle_id == active.id,
                            ToolCall.state.in_(("queued", "running")),
                        )
                        .limit(1)
                    )
                ),
                "releases": [
                    {
                        "number": c.number,
                        "feature": c.feature,
                        "released_at": c.released_at.isoformat(),
                        "revision": c.revision,
                        "url": c.url,
                        "pull_request": c.pull_request,
                    }
                    for c in rows
                ],
            }
