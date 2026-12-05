"""Project objectives and durable loop execution. Migrations own the schema."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from devloop.storage.database import Base


def now():
    return datetime.now(UTC)


class Identity:
    id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4())
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Identity, Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("version >= 1"),
        CheckConstraint("char_length(next_loop_priority) <= 4000", name="project_priority_length"),
    )
    name: Mapped[str] = mapped_column(String(100))
    name_key: Mapped[str] = mapped_column(String(300), unique=True)
    repository: Mapped[str] = mapped_column(String(200), unique=True)
    source: Mapped[dict] = mapped_column(JSONB, default=dict)
    objective: Mapped[str] = mapped_column(Text)
    next_loop_priority: Mapped[str] = mapped_column(Text, default="", server_default="")
    target: Mapped[dict] = mapped_column(JSONB, default=dict)
    enabled: Mapped[bool] = mapped_column(default=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Integration(Base):
    """Preserved legacy connection metadata; no separate product/settings flow."""

    __tablename__ = "integrations"
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    config: Mapped[dict] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(default=1)


class Mutation(Base):
    __tablename__ = "mutations"
    key: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Cycle(Identity, Base):
    __tablename__ = "cycles"
    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        CheckConstraint("state IN ('active','released','cancelled')"),
        CheckConstraint("tokens >= 0"),
        Index(
            "one_active_cycle", "project_id", unique=True, postgresql_where=text("state = 'active'")
        ),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("projects.id"), index=True
    )
    number: Mapped[int] = mapped_column()
    state: Mapped[str] = mapped_column(String(16), default="active")
    phase: Mapped[str] = mapped_column(String(24), default="snapshot")
    objective: Mapped[str] = mapped_column(Text)
    feature: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict] = mapped_column(JSONB)
    # Source/candidate artifacts can be large. Lease and scheduler reads need only
    # metadata; consumers load the context explicitly when claiming actual work.
    context: Mapped[dict] = mapped_column(JSONB, default=dict, deferred=True)
    thread_id: Mapped[str | None] = mapped_column(String(100))
    goal_status: Mapped[str] = mapped_column(String(24), default="")
    tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Job(Identity, Base):
    __tablename__ = "loop_jobs"
    __table_args__ = (
        CheckConstraint("consumer IN ('github','codex','runner','ssh')"),
        CheckConstraint("state IN ('queued','running','reaping','completed','error')"),
        Index(
            "one_open_cycle_job",
            "cycle_id",
            unique=True,
            postgresql_where=text("state <> 'completed'"),
        ),
    )
    cycle_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("cycles.id"), index=True)
    stage: Mapped[str] = mapped_column(String(24))
    consumer: Mapped[str] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(16), default="queued")
    owner: Mapped[str | None] = mapped_column(String(100))
    generation: Mapped[int] = mapped_column(default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checkpoint: Mapped[dict] = mapped_column(JSONB, default=dict)
    output: Mapped[dict] = mapped_column(JSONB, default=dict)
    reason: Mapped[str] = mapped_column(Text, default="")


class ToolCall(Identity, Base):
    __tablename__ = "loop_tool_calls"
    __table_args__ = (
        UniqueConstraint("job_id", "call_key"),
        CheckConstraint("state IN ('queued','running','completed','cancelled')"),
    )
    job_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("loop_jobs.id"), index=True)
    call_key: Mapped[str] = mapped_column(String(240))
    generation: Mapped[int] = mapped_column()
    tool: Mapped[str] = mapped_column(String(24))
    arguments: Mapped[dict] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(16), default="queued")
    owner: Mapped[str | None] = mapped_column(String(100))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict] = mapped_column(JSONB, default=dict)


class Heartbeat(Base):
    __tablename__ = "service_heartbeats"
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)
    identity: Mapped[str] = mapped_column(String(100))
    revision: Mapped[str] = mapped_column(String(100))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
