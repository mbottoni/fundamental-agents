import uuid

from sqlalchemy import Boolean, Column, DateTime, Index, Integer, String, func
from sqlalchemy.orm import relationship, validates

from ..db.base_class import Base, TableNameMixin, TimestampMixin


def normalise_email(email: str) -> str:
    """The one form an address is stored and looked up in."""
    return email.strip().lower()


class User(Base, TableNameMixin, TimestampMixin):
    id = Column(Integer, primary_key=True, index=True)
    # What proves outside this database that something belongs to the account.
    # Never use `id` for that: after a restored backup, numbers are used again.
    # In production the database makes one too, for older code in a rollback.
    account_key = Column(
        String(32), default=lambda: uuid.uuid4().hex, unique=True, index=True, nullable=False
    )
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_verified = Column(Boolean, default=False, nullable=False, server_default="false")
    # In every sign-in token and reset link. Raising it ends all of them.
    token_version = Column(Integer, default=0, nullable=False, server_default="0")
    stripe_customer_id = Column(String, unique=True, nullable=True)
    # The best of the account's subscriptions (`StripeSubscription`), as Stripe
    # last said. See services/subscriptions.py.
    stripe_subscription_id = Column(String, nullable=True)
    subscription_status = Column(String, default="free", nullable=False)
    subscription_period_end = Column(DateTime(timezone=True), nullable=True)

    analysis_jobs = relationship(
        "AnalysisJob",
        back_populates="owner",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    watchlist_items = relationship(
        "WatchlistItem",
        back_populates="owner",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @validates("email")
    def _store_normalised(self, _key: str, email: str) -> str:
        # On the model, so that no way of creating or changing a user misses it.
        return normalise_email(email)

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email})>"


# A second guard, in the database: PostgreSQL would otherwise accept the same
# address again with different capitals.
Index("uq_users_email_lower", func.lower(User.email), unique=True)
