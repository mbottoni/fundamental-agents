"""The steps of each analysis.

Older jobs have none. Older code neither reads nor writes the column, so it can
still add and run jobs after a rollback.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analysisjobs", sa.Column("step_log", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("analysisjobs", "step_log")
