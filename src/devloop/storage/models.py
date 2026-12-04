"""Workspace records. Migrations, never application startup, own the schema."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from devloop.storage.database import Base


def now() -> datetime:
    return datetime.now(UTC)


class Identity:
    id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4())
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Identity, Base):
    __tablename__ = "projects"
    __table_args__ = (CheckConstraint("version >= 1"),)
    name: Mapped[str] = mapped_column(String(100))
    name_key: Mapped[str] = mapped_column(String(300), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    repository: Mapped[str] = mapped_column(String(200), default="")
    source: Mapped[dict] = mapped_column(JSONB, default=dict)
    version: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Folder(Identity, Base):
    __tablename__ = "folders"
    __table_args__ = (
        UniqueConstraint("project_id", "name_key"),
        UniqueConstraint("id", "project_id"),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    name_key: Mapped[str] = mapped_column(String(300))


class Chat(Identity, Base):
    __tablename__ = "chats"
    __table_args__ = (
        ForeignKeyConstraint(["folder_id", "project_id"], ["folders.id", "folders.project_id"]),
        CheckConstraint("version >= 1"),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    folder_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), nullable=True)
    title: Mapped[str] = mapped_column(String(160))
    version: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Message(Identity, Base):
    __tablename__ = "messages"
    __table_args__ = (CheckConstraint("length(body) BETWEEN 1 AND 12000"),)
    chat_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("chats.id", ondelete="CASCADE"), index=True
    )
    body: Mapped[str] = mapped_column(Text)


class LoopSettings(Base):
    __tablename__ = "loop_settings"
    __table_args__ = (
        CheckConstraint(
            "template_id IN ('custom', 'continuous_improvement', 'feature_delivery', "
            "'bug_repair', 'quality_tests', 'performance')",
            name="loop_template_id",
        ),
        CheckConstraint("template_version = 1", name="loop_template_version"),
        CheckConstraint(
            "length(objective) <= 4000 AND (template_id = 'custom' OR length(trim(objective)) > 0)",
            name="loop_template_objective",
        ),
        CheckConstraint("cadence IN ('manual', 'interval')"),
        CheckConstraint("interval_minutes BETWEEN 5 AND 10080"),
        CheckConstraint("max_iterations BETWEEN 1 AND 100"),
        CheckConstraint("max_runtime_minutes BETWEEN 1 AND 480"),
        CheckConstraint("max_concurrency BETWEEN 1 AND 16", name="loop_concurrency_bounds"),
        CheckConstraint("version >= 1"),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    instruction: Mapped[str] = mapped_column(Text, default="")
    template_id: Mapped[str] = mapped_column(String(32), default="custom", server_default="custom")
    template_version: Mapped[int] = mapped_column(default=1, server_default="1")
    objective: Mapped[str] = mapped_column(Text, default="", server_default="")
    cadence: Mapped[str] = mapped_column(String(16), default="manual")
    interval_minutes: Mapped[int] = mapped_column(default=60)
    max_iterations: Mapped[int] = mapped_column(default=5)
    max_runtime_minutes: Mapped[int] = mapped_column(default=30)
    max_concurrency: Mapped[int] = mapped_column(default=2)
    stop_on_failure: Mapped[bool] = mapped_column(default=True)
    version: Mapped[int] = mapped_column(default=1)


class Integration(Base):
    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint("kind IN ('github', 'codex', 'ssh')"),
        CheckConstraint("version >= 1"),
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    config: Mapped[dict] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(default=1)


class Mutation(Base):
    __tablename__ = "mutations"
    key: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProjectDecision(Identity, Base):
    __tablename__ = "project_decisions"
    __table_args__ = (
        UniqueConstraint("project_id", "version"),
        CheckConstraint("version >= 1"),
        CheckConstraint("octet_length(document) <= 60000"),
    )
    project_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("projects.id"), index=True
    )
    version: Mapped[int] = mapped_column()
    document: Mapped[str] = mapped_column(Text)
    message_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("messages.id"), unique=True
    )
