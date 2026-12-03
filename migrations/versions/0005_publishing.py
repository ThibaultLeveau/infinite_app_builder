"""Separate GitHub mailbox and durable operator publishing intents."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_publishing"
down_revision = "0004_connections"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("connection_service_id_check", "connection_service", type_="check")
    op.create_check_constraint("connection_service_id_check", "connection_service", "id IN (1,2)")
    # Old GitHub credentials belonged to the connector. Reconnect in the publisher;
    # do not silently migrate them or leave a stale challenge encrypted for that key.
    op.execute("""
        UPDATE connections SET version = version + 1, status = 'disconnected',
        details = '{}', challenge = '{}', challenge_expires_at = NULL, verified_at = NULL,
        message = 'Connect GitHub to authorize issues, commits and draft pull requests.'
        WHERE kind = 'github'
    """)
    op.execute("""
        UPDATE connection_jobs SET status = 'cancelled', sealed_input = NULL,
        finished_at = CURRENT_TIMESTAMP
        WHERE kind = 'github' AND status IN ('queued','running')
    """)
    op.create_table(
        "github_publications",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("repository", sa.String(160), nullable=False),
        sa.Column("repository_id", sa.BigInteger(), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=False),
        sa.Column("connection_version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.String(4000), nullable=False),
        sa.Column("files", JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("checkpoint", JSONB(), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column("owner", sa.Uuid(as_uuid=False)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.CheckConstraint("kind IN ('issue','pull_request')"),
        sa.CheckConstraint("status IN ('draft','queued','running','completed','attention')"),
        sa.CheckConstraint("version >= 1"),
        sa.CheckConstraint("repository_id > 0 AND installation_id > 0"),
    )
    op.create_index("ix_github_publications_status", "github_publications", ["status"])


def downgrade():
    op.drop_table("github_publications")
    op.execute("DELETE FROM connection_service WHERE id = 2")
    op.drop_constraint("connection_service_id_check", "connection_service", type_="check")
    op.create_check_constraint("connection_service_id_check", "connection_service", "id = 1")
