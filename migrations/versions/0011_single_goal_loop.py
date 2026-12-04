"Explicit project reset; preserve connections and their separate credential stores."

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011_single_goal_loop"
down_revision = "0010_optional_cycle_limits"
branch_labels = None
depends_on = None


def upgrade():
    # This irreversible reset is explicitly requested in issue #56. Deployment
    # takes a matched database/credential backup before reaching this migration.
    for table in (
        "development_jobs",
        "development_cycles",
        "development_loops",
        "project_decisions",
        "workflow_edges",
        "workflow_attempts",
        "workflow_events",
        "workflow_publications",
        "workflow_nodes",
        "workflow_runs",
        "workflow_capacity",
        "workflow_heartbeats",
        "github_publications",
        "messages",
        "chats",
        "folders",
        "loop_settings",
    ):
        op.drop_table(table)
    op.execute("DELETE FROM projects")
    op.execute(
        "DELETE FROM mutations WHERE result->>'kind' IS NULL OR "
        "result->>'kind' NOT IN ('github','codex','ssh')"
    )
    op.drop_column("projects", "description")
    op.add_column("projects", sa.Column("objective", sa.Text(), nullable=False))
    op.add_column("projects", sa.Column("target", postgresql.JSONB(), nullable=False))
    op.add_column("projects", sa.Column("enabled", sa.Boolean(), nullable=False))
    op.add_column("projects", sa.Column("reason", sa.Text(), nullable=False))
    op.create_unique_constraint("projects_repository_key", "projects", ["repository"])
    # Frozen DDL: later ORM changes must never alter this reset migration.
    op.execute(
        """
        CREATE TABLE cycles (
            project_id UUID NOT NULL,
            number INTEGER NOT NULL,
            state VARCHAR(16) NOT NULL,
            phase VARCHAR(24) NOT NULL,
            objective TEXT NOT NULL,
            feature TEXT NOT NULL,
            config JSONB NOT NULL,
            context JSONB NOT NULL,
            thread_id VARCHAR(100),
            goal_status VARCHAR(24) NOT NULL,
            tokens BIGINT NOT NULL,
            released_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (id),
            UNIQUE (project_id, number),
            CHECK (state IN ('active','released','cancelled')),
            CHECK (tokens >= 0),
            FOREIGN KEY(project_id) REFERENCES projects (id)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_cycles_project_id ON cycles (project_id)
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX one_active_cycle ON cycles (project_id) WHERE state = 'active'
        """
    )
    op.execute(
        """
        CREATE TABLE loop_jobs (
            cycle_id UUID NOT NULL,
            stage VARCHAR(24) NOT NULL,
            consumer VARCHAR(16) NOT NULL,
            state VARCHAR(16) NOT NULL,
            owner VARCHAR(100),
            generation INTEGER NOT NULL,
            lease_until TIMESTAMP WITH TIME ZONE,
            checkpoint JSONB NOT NULL,
            output JSONB NOT NULL,
            reason TEXT NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (id),
            CHECK (consumer IN ('github','codex','runner','ssh')),
            CHECK (state IN ('queued','running','reaping','completed','error')),
            FOREIGN KEY(cycle_id) REFERENCES cycles (id)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_loop_jobs_cycle_id ON loop_jobs (cycle_id)
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX one_open_cycle_job ON loop_jobs (cycle_id) WHERE state <> 'completed'
        """
    )
    op.execute(
        """
        CREATE TABLE loop_tool_calls (
            job_id UUID NOT NULL,
            call_key VARCHAR(240) NOT NULL,
            generation INTEGER NOT NULL,
            tool VARCHAR(24) NOT NULL,
            arguments JSONB NOT NULL,
            state VARCHAR(16) NOT NULL,
            owner VARCHAR(100),
            lease_until TIMESTAMP WITH TIME ZONE,
            result JSONB NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (id),
            UNIQUE (job_id, call_key),
            CHECK (state IN ('queued','running','completed','cancelled')),
            FOREIGN KEY(job_id) REFERENCES loop_jobs (id)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_loop_tool_calls_job_id ON loop_tool_calls (job_id)
        """
    )
    op.execute(
        """
        CREATE TABLE service_heartbeats (
            kind VARCHAR(20) NOT NULL,
            identity VARCHAR(100) NOT NULL,
            revision VARCHAR(100) NOT NULL,
            seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (kind)
        )
        """
    )


def downgrade():
    raise RuntimeError(
        "The requested reset is irreversible. Restore the matching protected pre-reset backup."
    )
