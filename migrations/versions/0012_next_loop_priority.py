"""One pending operator priority; existing cycles and connections stay unchanged."""

import sqlalchemy as sa
from alembic import op

revision = "0012_next_loop_priority"
down_revision = "0011_single_goal_loop"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "projects", sa.Column("next_loop_priority", sa.Text(), nullable=False, server_default="")
    )
    op.create_check_constraint(
        "project_priority_length", "projects", "char_length(next_loop_priority) <= 4000"
    )


def downgrade():
    # Pending text is lost on an explicit downgrade; cycle context snapshots survive.
    op.drop_constraint("project_priority_length", "projects", type_="check")
    op.drop_column("projects", "next_loop_priority")
