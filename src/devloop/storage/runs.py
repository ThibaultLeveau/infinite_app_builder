"""Short, serialized claim transactions; external execution never holds a DB lock."""

from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from devloop.storage.development_models import development_occupied
from devloop.storage.models import LoopSettings, Project
from devloop.storage.runs_models import (
    Attempt,
    Capacity,
    Edge,
    Event,
    Heartbeat,
    Node,
    Publication,
    Run,
)
from devloop.storage.workspace import (
    WorkspaceError,
    WorkspaceRepository,
    check_version,
    record,
    require,
)

TERMINAL = {"succeeded", "failed", "cancelled", "exhausted"}
OCCUPIED = {"active", "reaping"}
LEASE_SECONDS = 20


def db_time(session):
    return session.scalar(select(func.clock_timestamp()))


def lock_capacity(session):
    return session.get(Capacity, 1, with_for_update=True)


def event(session, run, kind, message, node_key=None):
    run.sequence += 1
    run.version += 1
    session.add(
        Event(run_id=run.id, sequence=run.sequence, kind=kind, message=message, node_key=node_key)
    )


def append_graph(session, run, specs):
    for spec in specs:
        session.add(Node(run_id=run.id, **{k: v for k, v in spec.items() if k != "depends_on"}))
    session.flush()
    for spec in specs:
        for source in spec.get("depends_on", []):
            session.add(Edge(run_id=run.id, source=source, target=spec["key"]))
    session.flush()


def stop_run(session, run, final_state, reason):
    if run.state in TERMINAL or run.state == "stopping":
        return
    run.state, run.final_state, run.reason = "stopping", final_state, reason
    for node in session.scalars(select(Node).where(Node.run_id == run.id, Node.state == "pending")):
        node.state = "cancelled"
    event(session, run, "stopping", reason)


def settle(session, run):
    session.flush()
    occupied = session.scalar(
        select(func.count())
        .select_from(Attempt)
        .where(Attempt.run_id == run.id, Attempt.state.in_(OCCUPIED))
    )
    if run.state == "stopping" and not occupied:
        run.state, run.finished_at = run.final_state, db_time(session)
        event(session, run, run.state, run.reason)


class RunRepository:
    def __init__(self, engine):
        self.engine = engine
        self.workspace = WorkspaceRepository(engine)

    @contextmanager
    def transaction(self):
        with Session(self.engine) as session, session.begin():
            lock_capacity(session)
            yield session

    def create(self, project_id, data, key, initial_graph):
        def action(session):
            lock_capacity(session)
            require(session, Project, project_id)
            clock = db_time(session)
            run = Run(
                project_id=project_id,
                deadline=clock + timedelta(minutes=data["max_runtime_minutes"]),
                **{k: v for k, v in data.items() if k != "max_runtime_minutes"},
            )
            session.add(run)
            session.flush()
            append_graph(session, run, initial_graph)
            event(
                session,
                run,
                "queued",
                "Fixture queued. Deterministic agents; real Git changes and checks.",
            )
            session.flush()
            return record(run)

        return self.workspace.mutate(key, f"run:{project_id}", data, action)

    def runs(self, project_id):
        with Session(self.engine) as session:
            require(session, Project, project_id)
            return [
                record(r)
                for r in session.scalars(
                    select(Run)
                    .where(Run.project_id == project_id)
                    .order_by(Run.created_at.desc(), Run.id)
                    .limit(100)
                )
            ]

    def capacity(self):
        with self.transaction() as session:
            return self._capacity(session)

    @staticmethod
    def _capacity(session):
        row = session.get(Capacity, 1)
        clock = db_time(session)
        alive = set(
            session.scalars(
                select(Heartbeat.kind).where(Heartbeat.seen_at > clock - timedelta(seconds=15))
            )
        )
        return {
            "maximum": row.maximum,
            "version": row.version,
            "occupied": session.scalar(
                select(func.count()).select_from(Attempt).where(Attempt.state.in_(OCCUPIED))
            )
            + development_occupied(session),
            **{f"{kind}_online": kind in alive for kind in ("worker", "runner", "publisher")},
        }

    def save_capacity(self, data, key):
        def action(session):
            row = lock_capacity(session)
            check_version(row, data["version"])
            row.maximum = data["maximum"]
            row.version += 1
            session.flush()
            return self._capacity(session)

        return self.workspace.mutate(key, "workflow-capacity", data, action)

    def snapshot(self, run_id, after=0):
        with self.transaction() as session:
            run = require(session, Run, run_id)
            events = list(
                session.scalars(
                    select(Event)
                    .where(Event.run_id == run_id, Event.sequence > after)
                    .order_by(Event.sequence)
                    .limit(200)
                )
            )
            publication = session.get(Publication, run_id)
            return {
                "run": record(run),
                "nodes": [
                    record(n)
                    for n in session.scalars(
                        select(Node)
                        .where(Node.run_id == run_id)
                        .order_by(Node.created_at, Node.key)
                    )
                ],
                "edges": [
                    record(e)
                    for e in session.scalars(
                        select(Edge).where(Edge.run_id == run_id).order_by(Edge.source, Edge.target)
                    )
                ],
                "attempts": [
                    record(a)
                    for a in session.scalars(
                        select(Attempt).where(Attempt.run_id == run_id).order_by(Attempt.created_at)
                    )
                ],
                "events": [record(e) for e in events],
                "capacity": self._capacity(session),
                "publication": {**record(publication), "simulated": True} if publication else None,
                "cursor": events[-1].sequence if events else min(after, run.sequence),
                "server_time": db_time(session),
            }

    def control(self, run_id, data, key):
        def action(session):
            lock_capacity(session)
            run = require(session, Run, run_id)
            check_version(run, data["version"])
            action = data["action"]
            if action == "pause" and run.state in ("queued", "running"):
                run.state = "paused"
                event(session, run, "paused", "Scheduling paused. Active jobs may finish.")
            elif action == "resume" and run.state == "paused":
                run.state = "running"
                event(
                    session,
                    run,
                    "resumed",
                    "Scheduling resumed; the original deadline still applies.",
                )
            elif action == "cancel" and run.state not in TERMINAL and run.state != "stopping":
                stop_run(
                    session,
                    run,
                    "cancelled",
                    "Cancellation requested; waiting for active job cleanup.",
                )
                settle(session, run)
            else:
                raise WorkspaceError(
                    "conflict", "That action is unavailable in this run's current state."
                )
            session.flush()
            return record(run)

        return self.workspace.mutate(key, f"run-control:{run_id}", data, action)

    def heartbeat(self, kind, identity, revision):
        with Session(self.engine) as session, session.begin():
            session.execute(
                insert(Heartbeat)
                .values(kind=kind, identity=identity, revision=revision, seen_at=db_time(session))
                .on_conflict_do_update(
                    index_elements=[Heartbeat.kind, Heartbeat.identity],
                    set_={"seen_at": db_time(session), "revision": revision},
                )
            )

    def occupied_ids(self):
        with Session(self.engine) as session:
            return set(session.scalars(select(Attempt.id).where(Attempt.state.in_(OCCUPIED))))

    def tick(self):
        with self.transaction() as session:
            clock = db_time(session)
            for run in session.scalars(select(Run).where(Run.state.not_in(TERMINAL))):
                if run.deadline <= clock:
                    stop_run(session, run, "exhausted", "The workflow time budget was exhausted.")
                settle(session, run)
            # Publisher work is transactional and has no target subprocess to terminate.
            for attempt in session.scalars(
                select(Attempt)
                .join(Node, (Node.run_id == Attempt.run_id) & (Node.key == Attempt.node_key))
                .where(
                    Attempt.state.in_(OCCUPIED),
                    Node.role == "publish",
                    Attempt.lease_until <= clock,
                )
            ):
                self._cleanup(
                    session, attempt, "Publisher lease expired; publication will be reconciled."
                )

    def claim(self, owner, *, publisher=False):
        with self.transaction() as session:
            clock = db_time(session)
            capacity = session.get(Capacity, 1)
            active = list(session.scalars(select(Attempt).where(Attempt.state.in_(OCCUPIED))))
            if len(active) + development_occupied(session) >= capacity.maximum:
                return None
            active_runs = {a.run_id for a in active}
            run_projects = (
                {
                    r.id: r.project_id
                    for r in session.scalars(select(Run).where(Run.id.in_(active_runs)))
                }
                if active_runs
                else {}
            )
            candidates = session.execute(
                select(Node, Run)
                .join(Run)
                .where(
                    Node.state == "pending",
                    Run.state.in_(("queued", "running")),
                    Run.deadline > clock,
                    (Node.role == "publish") if publisher else (Node.role != "publish"),
                )
                .order_by(Run.priority, Run.created_at, Node.created_at, Node.key)
            ).all()
            for node, run in candidates:
                limits = session.get(LoopSettings, run.project_id)
                maximum = limits.max_concurrency if limits else 2
                if (
                    sum(run_projects.get(a.run_id) == run.project_id for a in active)
                    + development_occupied(session, run.project_id)
                ) >= maximum:
                    continue
                prerequisites = list(
                    session.scalars(
                        select(Edge.source).where(
                            Edge.run_id == run.id,
                            Edge.target == node.key,
                            Edge.kind == "dependency",
                        )
                    )
                )
                parents = (
                    list(
                        session.scalars(
                            select(Node).where(Node.run_id == run.id, Node.key.in_(prerequisites))
                        )
                    )
                    if prerequisites
                    else []
                )
                if any(parent.state != "succeeded" for parent in parents):
                    continue
                calls = session.scalar(
                    select(func.count()).select_from(Attempt).where(Attempt.run_id == run.id)
                )
                if calls >= run.max_invocations:
                    stop_run(
                        session, run, "exhausted", "The workflow invocation budget was exhausted."
                    )
                    settle(session, run)
                    continue
                node.attempt_count += 1
                node.state = "running"
                attempt = Attempt(
                    run_id=run.id,
                    node_key=node.key,
                    owner=owner,
                    generation=node.attempt_count,
                    lease_until=clock + timedelta(seconds=LEASE_SECONDS),
                )
                session.add(attempt)
                if run.state == "queued":
                    run.state = "running"
                event(
                    session,
                    run,
                    "claimed",
                    f"{node.title} · attempt {node.attempt_count}",
                    node.key,
                )
                session.flush()
                return {
                    "attempt": record(attempt),
                    "node": record(node),
                    "run": record(run),
                    "parents": [record(p) for p in parents],
                }
            return None

    def renew(self, attempt_id, owner):
        with self.transaction() as session:
            attempt = require(session, Attempt, attempt_id)
            run = require(session, Run, attempt.run_id)
            clock = db_time(session)
            if (
                attempt.owner != owner
                or attempt.state != "active"
                or attempt.lease_until <= clock
                or run.state == "stopping"
                or run.state in TERMINAL
                or run.deadline <= clock
            ):
                return False
            attempt.lease_until = clock + timedelta(seconds=LEASE_SECONDS)
            return True

    def finish(self, attempt_id, owner, result, decision):
        """The caller must confirm container removal BEFORE this releases capacity."""
        with self.transaction() as session:
            attempt = require(session, Attempt, attempt_id)
            run = require(session, Run, attempt.run_id)
            node = require(session, Node, (run.id, attempt.node_key))
            if (
                attempt.owner != owner
                or attempt.state != "active"
                or attempt.lease_until <= db_time(session)
                or run.state == "stopping"
                or run.state in TERMINAL
                or run.deadline <= db_time(session)
                or node.attempt_count != attempt.generation
            ):
                return False
            attempt.state = "succeeded" if result["ok"] else "failed"
            attempt.finished_at = db_time(session)
            node.state, node.output = attempt.state, result
            event(session, run, node.state, result["summary"], node.key)
            if decision["action"] == "expand":
                append_graph(session, run, decision["nodes"])
            elif decision["action"] == "revise":
                # The review for the failed check is superseded; preserve it in history.
                review_key = f"{node.task_key}:{node.iteration}:reviewer"
                review = session.get(Node, (run.id, review_key))
                if review and review.state == "pending":
                    review.state = "skipped"
                session.execute(
                    delete(Edge).where(
                        Edge.run_id == run.id, Edge.source == review_key, Edge.target == "integrate"
                    )
                )
                append_graph(session, run, decision["nodes"])
                session.add(
                    Edge(
                        run_id=run.id,
                        source=node.key,
                        target=decision["nodes"][0]["key"],
                        kind="revision",
                    )
                )
                session.add(
                    Edge(run_id=run.id, source=decision["nodes"][-1]["key"], target="integrate")
                )
                event(
                    session,
                    run,
                    "iteration",
                    f"Revision {node.iteration + 1} queued for {node.task_key}.",
                    node.key,
                )
            elif decision["action"] == "stop":
                stop_run(session, run, decision["state"], result["summary"])
            elif decision["action"] == "complete":
                run.state, run.finished_at = "succeeded", db_time(session)
                event(
                    session,
                    run,
                    "completed",
                    "Fixture workflow complete. Draft publication is simulated.",
                )
            settle(session, run)
            return True

    def reap_candidates(self):
        with self.transaction() as session:
            rows = session.execute(
                select(Attempt, Node, Run)
                .join(Node, (Node.run_id == Attempt.run_id) & (Node.key == Attempt.node_key))
                .join(Run, Run.id == Attempt.run_id)
                .where(Attempt.state.in_(OCCUPIED), Node.role != "publish")
            ).all()
            result = []
            clock = db_time(session)
            for attempt, node, run in rows:
                if (
                    attempt.lease_until <= clock
                    or attempt.state == "reaping"
                    or run.state == "stopping"
                    or run.deadline <= clock
                ):
                    if attempt.state != "reaping":
                        attempt.state = "reaping"
                        event(
                            session,
                            run,
                            "reconciling",
                            "Waiting for the previous container to stop before releasing capacity.",
                            node.key,
                        )
                    result.append(record(attempt))
            return result

    def cleanup(self, attempt_id, reason):
        """Trusted broker acknowledgement that this attempt has no running container."""
        with self.transaction() as session:
            self._cleanup(session, require(session, Attempt, attempt_id), reason)

    @staticmethod
    def _cleanup(session, attempt, reason):
        if attempt.state not in OCCUPIED:
            return
        run = require(session, Run, attempt.run_id)
        node = require(session, Node, (run.id, attempt.node_key))
        attempt.state, attempt.finished_at, attempt.reason = "lost", db_time(session), reason
        event(session, run, "attempt_lost", reason, node.key)
        if run.state == "stopping" or run.state in TERMINAL:
            node.state = "cancelled"
            attempt.state = "cancelled"
        elif node.attempt_count >= run.max_attempts:
            node.state = "failed"
            stop_run(
                session,
                run,
                "exhausted",
                "Infrastructure retry limit reached. Check the runner before starting a new run.",
            )
        else:
            node.state = "pending"
            event(session, run, "retry", "Container stopped. A bounded retry is queued.", node.key)
        settle(session, run)

    def publish(self, claim, digest, commit_sha):
        """Simulated external commit, separate from finish to exercise crash reconciliation."""
        with self.transaction() as session:
            attempt = require(session, Attempt, claim["attempt"]["id"])
            run = require(session, Run, attempt.run_id)
            if (
                attempt.owner != claim["attempt"]["owner"]
                or attempt.state != "active"
                or attempt.lease_until <= db_time(session)
                or run.state == "stopping"
                or run.state in TERMINAL
                or run.deadline <= db_time(session)
            ):
                raise WorkspaceError("conflict", "Publication lease is no longer owned.")
            existing = session.get(Publication, run.id)
            if existing:
                if existing.artifact_digest != digest or existing.commit_sha != commit_sha:
                    raise WorkspaceError(
                        "conflict", "The existing publication has different artifacts."
                    )
                return record(existing)
            row = Publication(
                run_id=run.id,
                branch=f"devloop/{run.id}/fixture",
                artifact_digest=digest,
                commit_sha=commit_sha,
            )
            session.add(row)
            session.flush()
            return record(row)
