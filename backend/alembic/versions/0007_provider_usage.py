"""Provider usage counters.

Requests to each data provider by hour and endpoint, added to by the API and
the worker, so the shared daily quota can be seen before it runs out.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

COUNTERS = ("requests", "throttled", "restricted", "errors", "cache_hits")


def upgrade() -> None:
    op.create_table(
        "providerusages",
        sa.Column("hour", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("endpoint", sa.String(), nullable=False),
        *(
            sa.Column(name, sa.Integer(), nullable=False, server_default="0")
            for name in COUNTERS
        ),
        sa.PrimaryKeyConstraint("hour", "provider", "endpoint"),
    )


def downgrade() -> None:
    op.drop_table("providerusages")
