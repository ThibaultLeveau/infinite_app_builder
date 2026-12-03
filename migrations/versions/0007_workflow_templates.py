"""Saved workflow template selection and application objective."""

import sqlalchemy as sa
from alembic import op

revision = "0007_workflow_templates"
down_revision = "0006_project_sources"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "loop_settings",
        sa.Column("template_id", sa.String(32), nullable=False, server_default="custom"),
    )
    op.add_column(
        "loop_settings",
        sa.Column("template_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "loop_settings", sa.Column("objective", sa.Text(), nullable=False, server_default="")
    )
    op.create_check_constraint(
        "loop_template_id",
        "loop_settings",
        "template_id IN ('custom', 'continuous_improvement', 'feature_delivery', "
        "'bug_repair', 'quality_tests', 'performance')",
    )
    op.create_check_constraint("loop_template_version", "loop_settings", "template_version = 1")
    op.create_check_constraint(
        "loop_template_objective",
        "loop_settings",
        "length(objective) <= 4000 AND (template_id = 'custom' OR length(trim(objective)) > 0)",
    )


def downgrade():
    for constraint in ("loop_template_objective", "loop_template_version", "loop_template_id"):
        op.drop_constraint(constraint, "loop_settings", type_="check")
    for column in ("objective", "template_version", "template_id"):
        op.drop_column("loop_settings", column)
