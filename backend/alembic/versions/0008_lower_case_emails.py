"""Store email addresses in lower case, and allow each only once.

PostgreSQL compares text case-sensitively, so Name@example.com and
name@example.com could be two accounts, and each could only sign in exactly as
typed. The unique index on lower(email) keeps that from coming back by any
route, including an older version of the app during a rollback.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

INDEX = "uq_users_email_lower"


def upgrade() -> None:
    connection = op.get_bind()

    # Which of two such accounts to keep is a decision about someone's data.
    # Stopping here changes nothing. Ids only: this ends up in logs.
    clashes = connection.execute(
        sa.text(
            "SELECT a.id, b.id FROM users a JOIN users b "
            "ON lower(trim(a.email)) = lower(trim(b.email)) AND a.id < b.id "
            "ORDER BY a.id, b.id"
        )
    ).fetchall()
    if clashes:
        pairs = ", ".join(f"{first} and {second}" for first, second in clashes)
        raise RuntimeError(
            "These accounts have the same email address apart from capital letters or "
            f"spaces, so it cannot be made unique (user ids): {pairs}. Change or delete "
            "one of each pair, then start the app again."
        )

    connection.execute(
        sa.text("UPDATE users SET email = lower(trim(email)) WHERE email <> lower(trim(email))")
    )
    op.create_index(INDEX, "users", [sa.text("lower(email)")], unique=True)


def downgrade() -> None:
    # The original capitals are not kept anywhere, so they cannot be restored.
    op.drop_index(INDEX, table_name="users")
