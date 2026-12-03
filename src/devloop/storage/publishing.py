"""Durable intent, explicit confirmation and fenced GitHub publication progress."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from devloop.storage.connections import available, serialize
from devloop.storage.connections_models import Connection, ConnectionService
from devloop.storage.publishing_models import GitHubPublication
from devloop.storage.runs import db_time
from devloop.storage.workspace import (
    WorkspaceError,
    WorkspaceRepository,
    check_version,
    record,
    require,
)


def current_connection(session, repository, version=None):
    row = require(session, Connection, "github")
    if version is not None:
        check_version(row, version)
    if (
        row.status != "connected"
        or row.details.get("repository") != repository
        or not row.details.get("write_access")
        or not row.verified_at
        or row.verified_at < db_time(session) - timedelta(minutes=15)
    ):
        raise WorkspaceError(
            "conflict", "Verify this repository in GitHub setup before publishing."
        )
    if not available(session.get(ConnectionService, 2), db_time(session)):
        raise WorkspaceError("unavailable", "GitHub publisher unavailable. Try again shortly.")
    return row


def same_target(connection, row):
    if (
        connection.details.get("repository_id") != row.repository_id
        or connection.details.get("installation_id") != row.installation_id
    ):
        raise WorkspaceError("conflict", "GitHub access changed. Prepare a new request for review.")


class PublicationRepository(WorkspaceRepository):
    def listing(self):
        with Session(self.engine) as session:
            return [
                record(r)
                for r in session.scalars(
                    select(GitHubPublication)
                    .order_by(GitHubPublication.created_at.desc())
                    .limit(100)
                )
            ]

    def get(self, identity):
        with Session(self.engine) as session:
            return record(require(session, GitHubPublication, identity))

    def prepare(self, data, key):
        def action(session):
            serialize(session)
            connection = current_connection(session, data["repository"], data["connection_version"])
            if data["kind"] == "pull_request" and not connection.details.get("base_sha"):
                raise WorkspaceError(
                    "invalid_input", "Verify an initialized repository with a default branch first."
                )
            row = GitHubPublication(
                **data,
                repository_id=connection.details["repository_id"],
                installation_id=connection.details["installation_id"],
                checkpoint={
                    "base_sha": connection.details.get("base_sha"),
                    "base_branch": connection.details.get("default_branch"),
                },
            )
            session.add(row)
            session.flush()
            return record(row)

        return self.mutate(str(key), "github-publication:prepare", data, action)

    def enqueue(self, identity, data, key):
        def action(session):
            serialize(session)
            row = require(session, GitHubPublication, identity, lock=True)
            check_version(row, data["version"])
            expected = "draft" if data["action"] == "publish" else "attention"
            if row.status != expected:
                raise WorkspaceError(
                    "conflict", "This request is not ready for that action. Reload its status."
                )
            connection = current_connection(session, row.repository)
            same_target(connection, row)
            if expected == "draft":
                check_version(connection, row.connection_version)
            row.connection_version = connection.version
            row.version += 1
            row.status, row.message = "queued", "Waiting for the GitHub publisher."
            session.flush()
            return record(row)

        return self.mutate(str(key), f"github-publication:{identity}", data, action)

    def claim(self, owner):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            timestamp = db_time(session)
            for stale in session.scalars(
                select(GitHubPublication)
                .where(
                    GitHubPublication.status == "running",
                    GitHubPublication.lease_until <= timestamp,
                )
                .with_for_update()
            ):
                stale.status = "attention"
                stale.message = (
                    "Publishing was interrupted. Check GitHub and reconcile this request."
                )
                stale.version += 1
            row = session.scalar(
                select(GitHubPublication)
                .where(GitHubPublication.status == "queued")
                .order_by(GitHubPublication.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row is None:
                return None
            try:
                same_target(
                    current_connection(session, row.repository, row.connection_version), row
                )
            except WorkspaceError as error:
                row.status, row.message = "attention", error.message
                row.version += 1
                return None
            row.owner, row.lease_until = owner, timestamp + timedelta(seconds=30)
            row.status, row.message = "running", "Publishing your reviewed request to GitHub."
            row.version += 1
            session.flush()
            return record(row)

    def progress(self, identity, owner, checkpoint=None):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            row = require(session, GitHubPublication, identity, lock=True)
            if row.status != "running" or row.owner != owner or row.lease_until <= db_time(session):
                return False
            try:
                same_target(
                    current_connection(session, row.repository, row.connection_version), row
                )
            except WorkspaceError:
                return False
            row.lease_until = db_time(session) + timedelta(seconds=30)
            if checkpoint is not None:
                row.checkpoint = checkpoint
            return True

    def finish(self, identity, owner, *, result=None, message=None):
        with Session(self.engine) as session, session.begin():
            serialize(session)
            row = require(session, GitHubPublication, identity, lock=True)
            if row.status != "running" or row.owner != owner or row.lease_until <= db_time(session):
                return False
            row.status = "completed" if result else "attention"
            row.message = "Published on GitHub." if result else message
            row.result = result or row.result
            row.version += 1
            return True
