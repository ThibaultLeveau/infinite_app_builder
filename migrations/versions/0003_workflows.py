"""Concurrent workflows, fenced attempts, durable events and simulated publication."""

import sqlalchemy as sa
from alembic import op

revision = "0003_workflows"
down_revision = "0002_workspace"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "loop_settings",
        sa.Column("max_concurrency", sa.Integer(), nullable=False, server_default="2"),
    )
    op.create_check_constraint(
        "loop_concurrency_bounds", "loop_settings", "max_concurrency BETWEEN 1 AND 16"
    )
    op.execute(
        """
        CREATE TABLE workflow_capacity (
            id SERIAL NOT NULL,
            maximum INTEGER NOT NULL,
            version INTEGER NOT NULL,
            PRIMARY KEY (id),
            CHECK (id = 1),
            CHECK (maximum BETWEEN 1 AND 16)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE workflow_heartbeats (
            kind VARCHAR(20) NOT NULL,
            identity VARCHAR(100) NOT NULL,
            revision VARCHAR(64) NOT NULL,
            seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (kind, identity)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE workflow_runs (
            project_id UUID NOT NULL,
            objective VARCHAR(500) NOT NULL,
            scenario VARCHAR(20) NOT NULL,
            state VARCHAR(20) NOT NULL,
            final_state VARCHAR(20),
            reason TEXT NOT NULL,
            priority INTEGER NOT NULL,
            max_iterations INTEGER NOT NULL,
            max_attempts INTEGER NOT NULL,
            max_invocations INTEGER NOT NULL,
            stop_on_failure BOOLEAN NOT NULL,
            deadline TIMESTAMP WITH TIME ZONE NOT NULL,
            sequence INTEGER NOT NULL,
            version INTEGER NOT NULL,
            finished_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (id),
            CHECK (state IN ('queued','running','paused','stopping',
                            'succeeded','failed','cancelled','exhausted')),
            CHECK (max_iterations BETWEEN 1 AND 10),
            CHECK (max_attempts BETWEEN 1 AND 3),
            CHECK (max_invocations BETWEEN 1 AND 200),
            CHECK (priority BETWEEN 1 AND 4),
            FOREIGN KEY(project_id) REFERENCES projects (id)
        )
        """
    )
    op.execute("CREATE INDEX ix_workflow_runs_project_id ON workflow_runs (project_id)")
    op.execute(
        """
        CREATE TABLE workflow_events (
            run_id UUID NOT NULL,
            sequence INTEGER NOT NULL,
            kind VARCHAR(40) NOT NULL,
            node_key VARCHAR(100),
            message TEXT NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (run_id, sequence),
            FOREIGN KEY(run_id) REFERENCES workflow_runs (id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE workflow_nodes (
            run_id UUID NOT NULL,
            key VARCHAR(100) NOT NULL,
            role VARCHAR(20) NOT NULL,
            title VARCHAR(160) NOT NULL,
            task_key VARCHAR(48) NOT NULL,
            iteration INTEGER NOT NULL,
            lane INTEGER NOT NULL,
            state VARCHAR(20) NOT NULL,
            attempt_count INTEGER NOT NULL,
            output JSONB,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (run_id, key),
            CHECK (state IN ('pending','running','succeeded','failed','skipped','cancelled')),
            CHECK (iteration BETWEEN 1 AND 10),
            CHECK (attempt_count BETWEEN 0 AND 3),
            FOREIGN KEY(run_id) REFERENCES workflow_runs (id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE workflow_publications (
            run_id UUID NOT NULL,
            branch VARCHAR(100) NOT NULL,
            commit_sha VARCHAR(40) NOT NULL,
            artifact_digest VARCHAR(64) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (run_id),
            FOREIGN KEY(run_id) REFERENCES workflow_runs (id),
            UNIQUE (branch)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE workflow_attempts (
            run_id UUID NOT NULL,
            node_key VARCHAR(100) NOT NULL,
            owner VARCHAR(100) NOT NULL,
            state VARCHAR(20) NOT NULL,
            generation INTEGER NOT NULL,
            lease_until TIMESTAMP WITH TIME ZONE NOT NULL,
            finished_at TIMESTAMP WITH TIME ZONE,
            reason TEXT NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            PRIMARY KEY (id),
            FOREIGN KEY(run_id, node_key) REFERENCES workflow_nodes (run_id, key),
            CHECK (state IN ('active','reaping','succeeded','failed','cancelled','lost'))
        )
        """
    )
    op.execute("CREATE INDEX ix_workflow_attempts_state ON workflow_attempts (state)")
    op.execute("CREATE INDEX ix_workflow_attempts_run_id ON workflow_attempts (run_id)")
    op.execute(
        """
        CREATE TABLE workflow_edges (
            run_id UUID NOT NULL,
            source VARCHAR(100) NOT NULL,
            target VARCHAR(100) NOT NULL,
            kind VARCHAR(16) NOT NULL,
            PRIMARY KEY (run_id, source, target),
            FOREIGN KEY(run_id, source) REFERENCES workflow_nodes (run_id, key),
            FOREIGN KEY(run_id, target) REFERENCES workflow_nodes (run_id, key),
            CHECK (source <> target)
        )
        """
    )
    op.execute("INSERT INTO workflow_capacity (id, maximum, version) VALUES (1, 4, 1)")


def downgrade():
    op.drop_table("workflow_edges")
    op.drop_table("workflow_attempts")
    op.drop_table("workflow_publications")
    op.drop_table("workflow_nodes")
    op.drop_table("workflow_events")
    op.drop_table("workflow_runs")
    op.drop_table("workflow_heartbeats")
    op.drop_table("workflow_capacity")
    op.drop_constraint("loop_concurrency_bounds", "loop_settings", type_="check")
    op.drop_column("loop_settings", "max_concurrency")
