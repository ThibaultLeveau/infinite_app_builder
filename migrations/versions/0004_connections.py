"""Real connection setup, bounded jobs and credential-mailbox public key."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_connections"
down_revision = "0003_workflows"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "connections",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("config", JSONB(), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
        sa.Column("challenge", JSONB(), nullable=False),
        sa.Column("challenge_expires_at", sa.DateTime(timezone=True)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("message", sa.String(500), nullable=False),
        sa.CheckConstraint("kind IN ('github', 'codex', 'ssh')"),
        sa.CheckConstraint("version >= 0"),
        sa.CheckConstraint(
            "status IN ('disconnected','pending','needs_action','connected','error')"
        ),
    )
    op.create_table(
        "connection_jobs",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(16), sa.ForeignKey("connections.kind"), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("inputs", JSONB(), nullable=False),
        sa.Column("sealed_input", sa.Text()),
        sa.Column("owner", sa.Uuid(as_uuid=False)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('queued','running','completed','failed','cancelled')"),
        sa.CheckConstraint("generation >= 1"),
    )
    op.create_index("ix_connection_jobs_kind", "connection_jobs", ["kind"])
    op.create_table(
        "connection_service",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("revision", sa.String(100), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1"),
    )

    op.execute("""
        INSERT INTO connections (kind, version, status, config, details, challenge, message)
        SELECT kind, 0, 'disconnected', config - 'credential_ref', '{}', '{}', ''
        FROM integrations
    """)


def downgrade():
    op.drop_table("connection_service")
    op.drop_table("connection_jobs")
    op.drop_table("connections")
