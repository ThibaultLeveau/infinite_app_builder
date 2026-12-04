"""Operator decision history and independently leased developer assignments."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009_parallel_decisions"
down_revision = "0008_development_cycles"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "project_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("document", sa.Text(), nullable=False),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id"), unique=True),
        sa.UniqueConstraint("project_id", "version"),
        sa.CheckConstraint("version >= 1"),
        sa.CheckConstraint("octet_length(document) <= 60000"),
    )
    op.create_index("ix_project_decisions_project_id", "project_decisions", ["project_id"])
    op.add_column(
        "development_jobs", sa.Column("batch", sa.Integer(), nullable=False, server_default="1")
    )
    op.add_column(
        "development_jobs", sa.Column("task", JSONB(), nullable=False, server_default="{}")
    )
    op.add_column(
        "development_jobs",
        sa.Column("token_limit", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_check_constraint(
        "development_job_parallel_bounds",
        "development_jobs",
        "batch >= 1 AND token_limit BETWEEN 0 AND 1000000",
    )


def downgrade():
    op.drop_constraint("development_job_parallel_bounds", "development_jobs", type_="check")
    op.drop_column("development_jobs", "token_limit")
    op.drop_column("development_jobs", "task")
    op.drop_column("development_jobs", "batch")
    op.drop_table("project_decisions")
