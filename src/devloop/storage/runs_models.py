"""Durable workflow graph, capacity and execution ownership."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from devloop.storage.database import Base
from devloop.storage.models import Identity, now


class Capacity(Base):
    __tablename__ = "workflow_capacity"
    __table_args__ = (CheckConstraint("id = 1"), CheckConstraint("maximum BETWEEN 1 AND 16"))
    id: Mapped[int] = mapped_column(primary_key=True)
    maximum: Mapped[int] = mapped_column(default=4)
    version: Mapped[int] = mapped_column(default=1)


class Run(Identity, Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        CheckConstraint(
            "state IN ('queued','running','paused','stopping',"
            "'succeeded','failed','cancelled','exhausted')"
        ),
        CheckConstraint("max_iterations BETWEEN 1 AND 10"),
        CheckConstraint("max_attempts BETWEEN 1 AND 3"),
        CheckConstraint("max_invocations BETWEEN 1 AND 200"),
        CheckConstraint("priority BETWEEN 1 AND 4"),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("projects.id"), index=True
    )
    objective: Mapped[str] = mapped_column(String(500))
    scenario: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20), default="queued")
    final_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[int] = mapped_column(default=2)
    max_iterations: Mapped[int] = mapped_column(default=3)
    max_attempts: Mapped[int] = mapped_column(default=2)
    max_invocations: Mapped[int] = mapped_column(default=50)
    stop_on_failure: Mapped[bool] = mapped_column(default=False)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sequence: Mapped[int] = mapped_column(default=0)
    version: Mapped[int] = mapped_column(default=1)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Node(Base):
    __tablename__ = "workflow_nodes"
    __table_args__ = (
        CheckConstraint(
            "state IN ('pending','running','succeeded','failed','skipped','cancelled')"
        ),
        CheckConstraint("iteration BETWEEN 1 AND 10"),
        CheckConstraint("attempt_count BETWEEN 0 AND 3"),
    )
    run_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("workflow_runs.id"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(160))
    task_key: Mapped[str] = mapped_column(String(48), default="")
    iteration: Mapped[int] = mapped_column(default=1)
    lane: Mapped[int] = mapped_column(default=0)
    state: Mapped[str] = mapped_column(String(20), default="pending")
    attempt_count: Mapped[int] = mapped_column(default=0)
    output: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Edge(Base):
    __tablename__ = "workflow_edges"
    __table_args__ = (
        ForeignKeyConstraint(["run_id", "source"], ["workflow_nodes.run_id", "workflow_nodes.key"]),
        ForeignKeyConstraint(["run_id", "target"], ["workflow_nodes.run_id", "workflow_nodes.key"]),
        CheckConstraint("source <> target"),
    )
    run_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    source: Mapped[str] = mapped_column(String(100), primary_key=True)
    target: Mapped[str] = mapped_column(String(100), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="dependency")


class Attempt(Identity, Base):
    __tablename__ = "workflow_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "node_key"], ["workflow_nodes.run_id", "workflow_nodes.key"]
        ),
        CheckConstraint("state IN ('active','reaping','succeeded','failed','cancelled','lost')"),
    )
    run_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    node_key: Mapped[str] = mapped_column(String(100))
    owner: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(20), default="active", index=True)
    generation: Mapped[int] = mapped_column()
    lease_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")


class Event(Base):
    __tablename__ = "workflow_events"
    run_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("workflow_runs.id"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    node_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Heartbeat(Base):
    __tablename__ = "workflow_heartbeats"
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)
    identity: Mapped[str] = mapped_column(String(100), primary_key=True)
    revision: Mapped[str] = mapped_column(String(64))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Publication(Base):
    __tablename__ = "workflow_publications"
    run_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("workflow_runs.id"), primary_key=True
    )
    branch: Mapped[str] = mapped_column(String(100), unique=True)
    commit_sha: Mapped[str] = mapped_column(String(40))
    artifact_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
