"""Verified per-project sources and bounded source-operation evidence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_project_sources"
down_revision = "0005_publishing"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("source", JSONB(), nullable=False, server_default="{}"))
    op.add_column(
        "connection_jobs", sa.Column("result", JSONB(), nullable=False, server_default="{}")
    )


def downgrade():
    op.drop_column("connection_jobs", "result")
    op.drop_column("projects", "source")
