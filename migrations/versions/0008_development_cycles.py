"""Continuous-development configuration, cycle evidence and leased service jobs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_development_cycles"
down_revision = "0007_workflow_templates"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "development_loops",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("repository_key", sa.String(200), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("config", JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("cycle_count", sa.Integer(), nullable=False),
        sa.Column("next_cycle_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.CheckConstraint("state IN ('stopped','running','paused','attention')"),
        sa.CheckConstraint("version >= 1"),
    )
    op.create_index(
        "one_active_loop_per_repository",
        "development_loops",
        ["repository_key"],
        unique=True,
        postgresql_where=sa.text("state <> 'stopped'"),
    )
    op.create_table(
        "development_cycles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("development_loops.project_id"), nullable=False
        ),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("template_id", sa.String(32), nullable=False),
        sa.Column("template_version", sa.Integer(), nullable=False),
        sa.Column("config", JSONB(), nullable=False),
        sa.Column("context", JSONB(), nullable=False),
        sa.Column("iteration", sa.Integer(), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column("model_calls", sa.Integer(), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.UniqueConstraint("project_id", "number"),
        sa.CheckConstraint("state IN ('running','succeeded','idle','attention','cancelled')"),
        sa.CheckConstraint("iteration BETWEEN 1 AND 100"),
        sa.CheckConstraint("tokens >= 0 AND model_calls >= 0"),
    )
    op.create_index("ix_development_cycles_project_id", "development_cycles", ["project_id"])
    op.create_index(
        "one_running_cycle",
        "development_cycles",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("state = 'running'"),
    )
    op.create_table(
        "development_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cycle_id", sa.Uuid(), sa.ForeignKey("development_cycles.id"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("consumer", sa.String(16), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("owner", sa.String(100)),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column("checkpoint", JSONB(), nullable=False),
        sa.Column("output", JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("cycle_id", "sequence"),
        sa.CheckConstraint("consumer IN ('github','codex','runner','ssh')"),
        sa.CheckConstraint(
            "state IN ('queued','running','reaping','succeeded','attention','cancelled')"
        ),
        sa.CheckConstraint("generation >= 0 AND tokens >= 0"),
    )
    op.create_index("ix_development_jobs_cycle_id", "development_jobs", ["cycle_id"])
    op.create_index("ix_development_jobs_consumer", "development_jobs", ["consumer"])


def downgrade():
    op.drop_table("development_jobs")
    op.drop_table("development_cycles")
    op.drop_table("development_loops")
