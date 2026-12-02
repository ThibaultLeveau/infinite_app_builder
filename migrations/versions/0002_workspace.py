"""Persist projects, folders, saved chats, profiles, loop settings and retry receipts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_workspace"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def identity():
    return [
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade():
    op.create_table(
        "projects",
        *identity(),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_key", sa.String(300), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("repository", sa.String(200), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1"),
    )
    op.create_table(
        "folders",
        *identity(),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_key", sa.String(300), nullable=False),
        sa.UniqueConstraint("project_id", "name_key"),
        sa.UniqueConstraint("id", "project_id"),
    )
    op.create_index("ix_folders_project_id", "folders", ["project_id"])
    op.create_table(
        "chats",
        *identity(),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("folder_id", sa.Uuid(as_uuid=False), nullable=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["folder_id", "project_id"], ["folders.id", "folders.project_id"]),
        sa.CheckConstraint("version >= 1"),
    )
    op.create_index("ix_chats_project_id", "chats", ["project_id"])
    op.create_table(
        "messages",
        *identity(),
        sa.Column(
            "chat_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("chats.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.CheckConstraint("length(body) BETWEEN 1 AND 12000"),
    )
    op.create_index("ix_messages_chat_id", "messages", ["chat_id"])
    op.create_table(
        "loop_settings",
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("cadence", sa.String(16), nullable=False),
        sa.Column("interval_minutes", sa.Integer(), nullable=False),
        sa.Column("max_iterations", sa.Integer(), nullable=False),
        sa.Column("max_runtime_minutes", sa.Integer(), nullable=False),
        sa.Column("stop_on_failure", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("cadence IN ('manual', 'interval')"),
        sa.CheckConstraint("interval_minutes BETWEEN 5 AND 10080"),
        sa.CheckConstraint("max_iterations BETWEEN 1 AND 100"),
        sa.CheckConstraint("max_runtime_minutes BETWEEN 1 AND 480"),
        sa.CheckConstraint("version >= 1"),
    )
    op.create_table(
        "integrations",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("kind IN ('github', 'codex', 'ssh')"),
        sa.CheckConstraint("version >= 1"),
    )
    op.create_table(
        "mutations",
        sa.Column("key", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    # Destructive operator action: restore/back up before downgrading product data.
    for name in (
        "mutations",
        "integrations",
        "loop_settings",
        "messages",
        "chats",
        "folders",
        "projects",
    ):
        op.drop_table(name)
