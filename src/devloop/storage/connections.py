"""Transactions, generations and leases for explicit connection operations."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from devloop.integrations.secrets import seal
from devloop.storage.connections_models import Connection, ConnectionJob, ConnectionService
from devloop.storage.database import db_time
from devloop.storage.sources import SourceOperations
from devloop.storage.workspace import (
    WorkspaceError,
    WorkspaceRepository,
    check_version,
    record,
    require,
)
from devloop.workflow.sources import SOURCE_ACTIONS

KINDS = ("github", "codex", "ssh")


def serialize(session):
    # Three provider profiles share a short transaction lock; no network I/O holds it.
    session.execute(text("SELECT pg_advisory_xact_lock(9040004)"))


def service_id(kind):
    return 2 if kind == "github" else 1


def available(service, timestamp):
    return bool(service and service.seen_at > timestamp - timedelta(seconds=20))


def view(row, kind, timestamp):
    if row is None:
        return {"kind": kind, "version": 0, "status": "disconnected"}
    result = record(row)
    result.pop("challenge")
    result.pop("challenge_expires_at")
    result["verification_current"] = bool(
        row.status == "connected"
        and row.verified_at
        and row.verified_at > timestamp - timedelta(minutes=15)
    )
    return result


class ConnectionRepository(SourceOperations, WorkspaceRepository):
    def snapshot(self):
        with Session(self.engine) as session:
            timestamp = db_time(session)
            return {
                "service_available": all(
                    available(session.get(ConnectionService, i), timestamp) for i in (1, 2)
                ),
                "connections": [
                    {
                        **view(session.get(Connection, k), k, timestamp),
                        "service_available": available(
                            session.get(ConnectionService, service_id(k)), timestamp
                        ),
                    }
                    for k in KINDS
                ],
            }

    def challenge(self, kind):
        with Session(self.engine) as session:
            row = session.get(Connection, kind)
            valid = row and row.challenge_expires_at and row.challenge_expires_at > db_time(session)
            return {
                "kind": kind,
                "data": row.challenge if valid else {},
                "expires_at": row.challenge_expires_at if valid else None,
            }

    def enqueue(self, kind, action, version, inputs, secret, key, fingerprint):
        def mutate(session):
            serialize(session)
            timestamp = db_time(session)
            service = session.get(ConnectionService, service_id(kind))
            if not available(service, timestamp):
                raise WorkspaceError(
                    "unavailable", "Connection service unavailable. Try again shortly."
                )
            session.execute(
                insert(Connection)
                .values(
                    kind=kind,
                    version=0,
                    status="disconnected",
                    config={},
                    details={},
                    challenge={},
                    message="",
                )
                .on_conflict_do_nothing()
            )
            row = require(session, Connection, kind, lock=True)
            check_version(row, version)
            if row.status == "pending" and action not in ("cancel", "disconnect"):
                raise WorkspaceError(
                    "conflict", "A connection check is already running. Wait or cancel it."
                )
            if action == "complete" and not (
                row.challenge.get("type") == "github_manifest"
                and row.challenge_expires_at
                and row.challenge_expires_at > timestamp
            ):
                raise WorkspaceError(
                    "expired", "This GitHub setup expired. Start connecting again."
                )
            row.version += 1
            if action in ("cancel", "disconnect"):
                for job in session.scalars(
                    select(ConnectionJob).where(
                        ConnectionJob.kind == kind, ConnectionJob.status.in_(["queued", "running"])
                    )
                ):
                    job.status, job.sealed_input, job.finished_at = "cancelled", None, timestamp
            row.status, row.message, row.challenge = "pending", "Working on your connection…", {}
            row.challenge_expires_at, row.verified_at = None, None
            if action in ("start", "verify") and kind == "ssh":
                row.config = inputs["ssh"]
            elif kind == "codex" and inputs.get("model"):
                row.config = {"model": inputs["model"]}
            elif kind == "github" and action == "start":
                row.config = {"owner": inputs.get("owner", "")}
            job = ConnectionJob(
                id=str(uuid4()),
                kind=kind,
                action=action,
                generation=row.version,
                inputs=inputs,
                sealed_input=seal(service.public_key, secret) if secret else None,
                expires_at=timestamp + timedelta(minutes=20),
            )
            session.add(job)
            session.flush()
            return {"job_id": job.id, "kind": kind, "generation": row.version}

        return self.mutate(key, f"connection:{kind}", fingerprint, mutate)

    def heartbeat(self, public_key, revision, kinds=KINDS):
        for identity in {service_id(k) for k in kinds}:
            self._heartbeat(
                public_key, revision, identity, tuple(k for k in kinds if service_id(k) == identity)
            )

    def _heartbeat(self, public_key, revision, identity, kinds):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            timestamp = db_time(session)
            previous = session.get(ConnectionService, identity)
            if previous and previous.public_key != public_key:
                if available(previous, timestamp):
                    raise RuntimeError("Another credential store owns the connection service")
                for connection in session.scalars(
                    select(Connection).where(Connection.kind.in_(kinds)).with_for_update()
                ):
                    connection.version += 1
                    connection.status = "error"
                    connection.message = "Credential storage changed. Reconnect to verify access."
                    connection.details, connection.challenge = {}, {}
                    connection.verified_at, connection.challenge_expires_at = None, None
                for pending in session.scalars(
                    select(ConnectionJob).where(
                        ConnectionJob.kind.in_(kinds),
                        ConnectionJob.status.in_(["queued", "running"]),
                    )
                ):
                    pending.status, pending.sealed_input = "cancelled", None
                    pending.finished_at = timestamp
            session.execute(
                insert(ConnectionService)
                .values(id=identity, public_key=public_key, revision=revision, seen_at=timestamp)
                .on_conflict_do_update(
                    index_elements=[ConnectionService.id],
                    set_={
                        "public_key": public_key,
                        "revision": revision,
                        "seen_at": timestamp,
                    },
                )
            )
            for row in session.scalars(
                select(Connection)
                .where(Connection.kind.in_(kinds), Connection.challenge_expires_at < timestamp)
                .with_for_update()
            ):
                row.challenge, row.challenge_expires_at = {}, None
                if row.status == "needs_action":
                    row.status, row.message = "error", "Setup expired. Start connecting again."
                    row.version += 1
            for job in session.scalars(
                select(ConnectionJob)
                .where(
                    ConnectionJob.kind.in_(kinds), ConnectionJob.status.in_(["queued", "running"])
                )
                .with_for_update()
            ):
                if job.expires_at <= timestamp or (
                    job.status == "running" and job.lease_until <= timestamp
                ):
                    job.status, job.sealed_input, job.finished_at = "failed", None, timestamp
                    row = require(session, Connection, job.kind, lock=True)
                    if job.action in SOURCE_ACTIONS:
                        job.result = {
                            **job.result,
                            "message": (
                                "Source request interrupted. Refresh sources before trying again."
                            ),
                        }
                    elif row.version == job.generation:
                        row.status, row.message = (
                            "error",
                            "Connection interrupted. Retry to verify access.",
                        )
                        row.challenge, row.challenge_expires_at = {}, None
                        row.version += 1

    def claim(self, kind, owner):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            row = session.scalar(
                select(ConnectionJob)
                .where(ConnectionJob.kind == kind, ConnectionJob.status == "queued")
                .order_by(ConnectionJob.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row is None:
                return None
            connection = require(session, Connection, kind, lock=True)
            if connection.version != row.generation or row.expires_at <= db_time(session):
                row.status, row.sealed_input = "cancelled", None
                return None
            row.status, row.owner = "running", owner
            row.lease_until = db_time(session) + timedelta(seconds=30)
            session.flush()
            data = record(row)
            data["config"] = connection.config
            return data

    def renew(self, identity, owner):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            job = require(session, ConnectionJob, identity, lock=True)
            connection = require(session, Connection, job.kind, lock=True)
            timestamp = db_time(session)
            if (
                job.status != "running"
                or job.owner != owner
                or job.generation != connection.version
                or job.lease_until <= timestamp
                or job.expires_at <= timestamp
            ):
                return False
            job.lease_until = timestamp + timedelta(seconds=30)
            return True

    def publish_challenge(self, identity, owner, challenge, seconds):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            job = require(session, ConnectionJob, identity, lock=True)
            row = require(session, Connection, job.kind, lock=True)
            if (
                job.status != "running"
                or job.owner != owner
                or row.version != job.generation
                or job.lease_until <= db_time(session)
                or job.expires_at <= db_time(session)
            ):
                return False
            row.challenge = challenge
            row.challenge_expires_at = db_time(session) + timedelta(seconds=seconds)
            return True

    def finish(self, identity, owner, result):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            job = require(session, ConnectionJob, identity, lock=True)
            row = require(session, Connection, job.kind, lock=True)
            timestamp = db_time(session)
            if (
                job.status != "running"
                or job.owner != owner
                or row.version != job.generation
                or job.lease_until <= timestamp
                or job.expires_at <= timestamp
            ):
                return False
            job.status = "failed" if result["status"] == "error" else "completed"
            job.sealed_input, job.finished_at = None, timestamp
            if job.action in SOURCE_ACTIONS:
                job.result = {**job.result, **result}
                return True
            row.version += 1
            row.status, row.message = result["status"], result.get("message", "")
            if result["status"] != "error":
                row.details = result.get("details", {})
            row.challenge = result.get("challenge", {})
            row.challenge_expires_at = timestamp + timedelta(minutes=15) if row.challenge else None
            row.verified_at = timestamp if row.status == "connected" else None
            if "config" in result:
                row.config = result["config"]
            return True
