"""Durable continuous-development cycles and fenced work owned by existing services."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from devloop.storage.database import Base
from devloop.storage.models import Identity, now


def development_occupied(session, project_id=None):
    query = (
        select(func.count())
        .select_from(DevelopmentJob)
        .where(
            DevelopmentJob.consumer.in_(("runner", "codex")),
            DevelopmentJob.state.in_(("running", "reaping")),
        )
    )
    if project_id:
        query = query.join(DevelopmentCycle).where(DevelopmentCycle.project_id == project_id)
    return session.scalar(query)


class DevelopmentLoop(Base):
    __tablename__ = "development_loops"
    __table_args__ = (
        CheckConstraint("state IN ('stopped','running','paused','attention')"),
        CheckConstraint("version >= 1"),
        Index(
            "one_active_loop_per_repository",
            "repository_key",
            unique=True,
            postgresql_where=text("state <> 'stopped'"),
        ),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("projects.id"), primary_key=True
    )
    repository_key: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(16), default="stopped")
    config: Mapped[dict] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(default=1)
    cycle_count: Mapped[int] = mapped_column(default=0)
    next_cycle_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    reason: Mapped[str] = mapped_column(Text, default="")


class DevelopmentCycle(Identity, Base):
    __tablename__ = "development_cycles"
    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        CheckConstraint("state IN ('running','succeeded','idle','attention','cancelled')"),
        CheckConstraint("iteration >= 1", name="development_cycle_iteration_positive"),
        CheckConstraint("tokens >= 0 AND model_calls >= 0"),
        Index(
            "one_running_cycle",
            "project_id",
            unique=True,
            postgresql_where=text("state = 'running'"),
        ),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("development_loops.project_id"), index=True
    )
    number: Mapped[int] = mapped_column()
    state: Mapped[str] = mapped_column(String(16), default="running")
    stage: Mapped[str] = mapped_column(String(24), default="snapshot")
    objective: Mapped[str] = mapped_column(Text)
    instruction: Mapped[str] = mapped_column(Text)
    template_id: Mapped[str] = mapped_column(String(32))
    template_version: Mapped[int] = mapped_column(default=1)
    config: Mapped[dict] = mapped_column(JSONB)
    context: Mapped[dict] = mapped_column(JSONB, default=dict)
    iteration: Mapped[int] = mapped_column(default=1)
    tokens: Mapped[int] = mapped_column(default=0)
    model_calls: Mapped[int] = mapped_column(default=0)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text, default="")


class DevelopmentJob(Identity, Base):
    __tablename__ = "development_jobs"
    __table_args__ = (
        UniqueConstraint("cycle_id", "sequence"),
        CheckConstraint("consumer IN ('github','codex','runner','ssh')"),
        CheckConstraint(
            "state IN ('queued','running','reaping','succeeded','attention','cancelled')"
        ),
        CheckConstraint("generation >= 0 AND tokens >= 0"),
        CheckConstraint(
            "batch >= 1 AND token_limit BETWEEN 0 AND 1000000",
            name="development_job_parallel_bounds",
        ),
    )
    cycle_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("development_cycles.id"), index=True
    )
    sequence: Mapped[int] = mapped_column()
    stage: Mapped[str] = mapped_column(String(24))
    consumer: Mapped[str] = mapped_column(String(16), index=True)
    state: Mapped[str] = mapped_column(String(16), default="queued")
    owner: Mapped[str | None] = mapped_column(String(100))
    generation: Mapped[int] = mapped_column(default=0)
    batch: Mapped[int] = mapped_column(default=1, server_default="1")
    task: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    token_limit: Mapped[int] = mapped_column(default=0, server_default="0")
    tokens: Mapped[int] = mapped_column(default=0)
    checkpoint: Mapped[dict] = mapped_column(JSONB, default=dict)
    output: Mapped[dict] = mapped_column(JSONB, default=dict)
    reason: Mapped[str] = mapped_column(Text, default="")
    ready_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
