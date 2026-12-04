"""Short source transactions share connection generations, leases and receipts."""

from datetime import timedelta
from pathlib import PurePosixPath
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from devloop.storage.connections_models import Connection, ConnectionJob, ConnectionService
from devloop.storage.database import db_time
from devloop.storage.workspace import WorkspaceError, record, require
from devloop.workflow.sources import SOURCE_ACTIONS


def require_connection(session, kind):
    row = session.get(Connection, kind, with_for_update=True)
    if row is None or row.status != "connected":
        raise WorkspaceError("connection_required", f"Connect {kind.upper()} in Settings first.")
    return row


def within_root(path, root):
    return PurePosixPath(path).is_relative_to(PurePosixPath(root)) and ".." not in path.split("/")


def project_source(session, data):
    # The same lock order is used by setup, discovery completion and project saves.
    from devloop.storage.connections import serialize

    serialize(session)
    timestamp = db_time(session)
    jobs = {}
    for kind in ("github", "ssh"):
        connection = require_connection(session, kind)
        job = require(session, ConnectionJob, data[f"{kind}_job_id"])
        if (
            job.kind != kind
            or job.action not in SOURCE_ACTIONS
            or job.status != "completed"
            or job.generation != connection.version
            or not job.finished_at
            or job.finished_at <= timestamp - timedelta(minutes=15)
        ):
            raise WorkspaceError("source_expired", "Refresh the project sources and select again.")
        jobs[kind] = job
    github = jobs["github"].result.get("details", {})
    repository = next(
        (r for r in github.get("repositories", []) if r["name"] == data["repository"]), None
    )
    ssh = jobs["ssh"].result.get("details", {})
    if not repository or data["directory"] not in ssh.get("selectable", []):
        raise WorkspaceError("invalid_source", "Choose a verified repository and remote folder.")
    return {
        "repository_id": repository["id"],
        "installation_id": github["installation_id"],
        "ssh": {**ssh["target"], "directory": data["directory"]},
    }


class SourceOperations:
    """Mixed into the connection repository so its consumers need no separate queue."""

    def source_job(self, identity):
        with Session(self.engine) as session:
            row = require(session, ConnectionJob, identity)
            if row.action not in SOURCE_ACTIONS:
                raise WorkspaceError("not_found", "Source request not found.")
            return record(row)

    def enqueue_source(self, data, key):
        from devloop.storage.connections import available, serialize, service_id

        def mutate(session):
            serialize(session)
            timestamp = db_time(session)
            # Both configurations are mandatory even when discovering only one side.
            connections = {k: require_connection(session, k) for k in ("github", "ssh")}
            kind = "ssh" if data["action"] == "directories" else "github"
            row = connections[kind]
            if not available(session.get(ConnectionService, service_id(kind)), timestamp):
                raise WorkspaceError("unavailable", "Connection service unavailable. Try shortly.")
            inputs = dict(data)
            if kind == "ssh":
                inputs["path"] = data["path"] or row.config["base_path"]
                # A configured root may be a symlink. A current, recent listing
                # establishes its physical root; the SSH probe rechecks it every time.
                previous = session.scalar(
                    select(ConnectionJob)
                    .where(
                        ConnectionJob.kind == "ssh",
                        ConnectionJob.action == "directories",
                        ConnectionJob.generation == row.version,
                        ConnectionJob.status == "completed",
                        ConnectionJob.finished_at > timestamp - timedelta(minutes=15),
                    )
                    .order_by(ConnectionJob.finished_at.desc())
                    .limit(1)
                )
                physical_root = previous.result.get("details", {}).get("root") if previous else None
                if not (
                    within_root(inputs["path"], row.config["base_path"])
                    or (physical_root and within_root(inputs["path"], physical_root))
                ):
                    raise WorkspaceError(
                        "invalid_path", "Choose a folder inside the SSH workspace."
                    )
            else:
                inputs["account"] = row.details.get("account", "")
                if not inputs["account"]:
                    raise WorkspaceError("connection_required", "Verify GitHub in Settings first.")
            if data["action"] == "create_repository":
                target = f"{inputs['account']}/{data['name']}".casefold()
                if target == "thibaultleveau/infinite_app_builder":
                    raise WorkspaceError("invalid_source", "Choose a separate target repository.")
                inputs["target"] = target
                previous = session.scalar(
                    select(ConnectionJob)
                    .where(
                        ConnectionJob.action == "create_repository",
                        ConnectionJob.inputs["target"].astext == target,
                    )
                    .order_by(ConnectionJob.created_at.desc())
                    .limit(1)
                )
                if previous and (
                    previous.result.get("attempted")
                    or previous.status in ("queued", "running", "completed")
                ):
                    raise WorkspaceError(
                        "creation_conflict",
                        "This repository has a previous creation request. Refresh repositories to "
                        "select it; check GitHub before choosing another name.",
                    )
            # One source operation per provider; rapid UI navigation cannot grow an unbounded queue.
            if session.scalar(
                select(ConnectionJob.id)
                .where(
                    ConnectionJob.kind == kind,
                    ConnectionJob.status.in_(["queued", "running"]),
                )
                .limit(1)
            ):
                raise WorkspaceError("conflict", "A source check is running. Wait and try again.")
            job = ConnectionJob(
                id=str(uuid4()),
                kind=kind,
                action=data["action"],
                generation=row.version,
                inputs=inputs,
                result={},
                expires_at=timestamp + timedelta(minutes=2),
            )
            session.add(job)
            session.flush()
            return record(job)

        return self.mutate(key, "project-source", data, mutate)

    def source_checkpoint(self, identity, owner):
        from devloop.storage.connections import serialize

        with Session(self.engine) as session, session.begin():
            serialize(session)
            job = require(session, ConnectionJob, identity, lock=True)
            connection = require(session, Connection, job.kind, lock=True)
            timestamp = db_time(session)
            if (
                job.action != "create_repository"
                or job.status != "running"
                or job.owner != owner
                or job.generation != connection.version
                or job.lease_until <= timestamp
                or job.expires_at <= timestamp
                or job.result.get("attempted")
            ):
                return False
            job.result = {"attempted": True}
            return True
