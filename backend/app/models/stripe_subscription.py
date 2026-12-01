from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from ..db.base_class import Base, TableNameMixin, TimestampMixin


class StripeSubscription(Base, TableNameMixin, TimestampMixin):
    """
    Every Stripe subscription an account has had. There can be more than one,
    with different customers. The best one decides what the account gets.
    """

    id = Column(Integer, primary_key=True)
    stripe_id = Column(String, unique=True, nullable=False)
    customer_id = Column(String, nullable=False, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # In Stripe's words, or "missing". `User.subscription_status` uses ours.
    status = Column(String, nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<StripeSubscription(user_id={self.user_id}, status={self.status})>"
