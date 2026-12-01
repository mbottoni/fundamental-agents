"""A random key for each account, which is never used again.

A restored backup also restores the counter for account numbers, so a new
account can get a number that someone else had. A number proves nothing (#142).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-01
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

INDEX = "ix_users_account_key"


def upgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        # PostgreSQL works this out for each row, so every account gets its own.
        # It stays, so that older code can still add accounts in a rollback.
        op.add_column(
            "users",
            sa.Column(
                "account_key",
                sa.String(length=32),
                server_default=sa.text("replace(gen_random_uuid()::text, '-', '')"),
                nullable=False,
            ),
        )
    else:
        # SQLite, in tests only. It can only add a column with a fixed default,
        # so each account gets its own key afterwards.
        op.add_column(
            "users",
            sa.Column("account_key", sa.String(length=32), server_default="", nullable=False),
        )
        for (user_id,) in connection.execute(sa.text("SELECT id FROM users")).fetchall():
            connection.execute(
                sa.text("UPDATE users SET account_key = :key WHERE id = :id"),
                {"key": uuid.uuid4().hex, "id": user_id},
            )
    op.create_index(INDEX, "users", ["account_key"], unique=True)


def downgrade() -> None:
    op.drop_index(INDEX, table_name="users")
    op.drop_column("users", "account_key")
