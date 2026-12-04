"""Allow explicitly unlimited project cycles without rewriting historical evidence."""

import sqlalchemy as sa
from alembic import op

revision = "0010_optional_cycle_limits"
down_revision = "0009_parallel_decisions"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "development_cycles", "deadline", existing_type=sa.DateTime(timezone=True), nullable=True
    )
    op.drop_constraint("development_cycles_iteration_check", "development_cycles", type_="check")
    op.create_check_constraint(
        "development_cycle_iteration_positive", "development_cycles", "iteration >= 1"
    )


def downgrade():
    # Never invent a deadline or discard correction history to make old code fit.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (
                SELECT 1 FROM development_cycles WHERE deadline IS NULL OR iteration > 100
            ) THEN
                RAISE EXCEPTION 'Unlimited history requires a forward fix or backup restore';
            END IF;
        END $$
    """)
    op.drop_constraint("development_cycle_iteration_positive", "development_cycles", type_="check")
    op.create_check_constraint(
        "development_cycles_iteration_check", "development_cycles", "iteration BETWEEN 1 AND 100"
    )
    op.alter_column(
        "development_cycles", "deadline", existing_type=sa.DateTime(timezone=True), nullable=False
    )
