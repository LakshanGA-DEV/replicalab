"""room for "95% confidence interval"

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("published_results") as batch:
        batch.alter_column(
            "spread_kind", type_=sa.String(40), existing_type=sa.String(20), existing_nullable=False
        )


def downgrade() -> None:
    op.execute("UPDATE published_results SET spread_kind = substr(spread_kind, 1, 20)")
    with op.batch_alter_table("published_results") as batch:
        batch.alter_column(
            "spread_kind", type_=sa.String(20), existing_type=sa.String(40), existing_nullable=False
        )
