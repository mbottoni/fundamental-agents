"""Share prices users enter.

Each is private to the user who entered it, with the call it gave at the time.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "enteredprices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=10), nullable=False),
        sa.Column("price", sa.Float(), nullable=False),
        sa.Column("priced_on", sa.Date(), nullable=False),
        sa.Column("business", sa.String(length=10), nullable=True),
        sa.Column("price_rating", sa.String(length=10), nullable=True),
        sa.Column("call", sa.String(length=11), nullable=True),
        sa.Column("year_end", sa.Date(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "ticker", "priced_on", name="uq_entered_price_day"),
    )


def downgrade() -> None:
    op.drop_table("enteredprices")
