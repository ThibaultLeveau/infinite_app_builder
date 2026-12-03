"""Durable connection operations; provider credentials never live in these records."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from devloop.storage.database import Base
from devloop.storage.models import Identity, now


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (
        CheckConstraint("kind IN ('github', 'codex', 'ssh')"),
        CheckConstraint("version >= 0"),
        CheckConstraint("status IN ('disconnected','pending','needs_action','connected','error')"),
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    version: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(24), default="disconnected")
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    challenge: Mapped[dict] = mapped_column(JSONB, default=dict)
    challenge_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message: Mapped[str] = mapped_column(String(500), default="")


class ConnectionJob(Identity, Base):
    __tablename__ = "connection_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','completed','failed','cancelled')"),
        CheckConstraint("generation >= 1"),
    )
    kind: Mapped[str] = mapped_column(ForeignKey("connections.kind"), index=True)
    action: Mapped[str] = mapped_column(String(24))
    generation: Mapped[int] = mapped_column()
    status: Mapped[str] = mapped_column(String(16), default="queued")
    inputs: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    sealed_input: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConnectionService(Base):
    __tablename__ = "connection_service"
    __table_args__ = (CheckConstraint("id IN (1,2)"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    public_key: Mapped[str] = mapped_column(Text)
    revision: Mapped[str] = mapped_column(String(100))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
