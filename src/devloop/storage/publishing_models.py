"""Operator publication intents and recovery checkpoints, never credentials."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from devloop.storage.database import Base
from devloop.storage.models import Identity


class GitHubPublication(Identity, Base):
    __tablename__ = "github_publications"
    __table_args__ = (
        CheckConstraint("kind IN ('issue','pull_request')"),
        CheckConstraint("status IN ('draft','queued','running','completed','attention')"),
        CheckConstraint("version >= 1"),
        CheckConstraint("repository_id > 0 AND installation_id > 0"),
    )
    version: Mapped[int] = mapped_column(default=1)
    kind: Mapped[str] = mapped_column(String(24))
    repository: Mapped[str] = mapped_column(String(160))
    repository_id: Mapped[int] = mapped_column(BigInteger)
    installation_id: Mapped[int] = mapped_column(BigInteger)
    connection_version: Mapped[int] = mapped_column()
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(4000))
    files: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    message: Mapped[str] = mapped_column(String(500), default="Review before publishing to GitHub.")
    checkpoint: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    owner: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
