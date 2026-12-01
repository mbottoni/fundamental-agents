from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from ..db.base_class import Base, TableNameMixin, TimestampMixin


class StripeEvent(Base, TableNameMixin, TimestampMixin):
    """
    An event Stripe sent about a subscription, and what came of it.

    Not its payload, which can have a name, an address and payment details.
    Stripe's dashboard has the details, and its ids find the event there.
    """

    id = Column(Integer, primary_key=True)
    event_id = Column(String, unique=True, nullable=False)
    type = Column(String, nullable=False)
    # When Stripe made it, which can be long before it arrives.
    sent_at = Column(DateTime(timezone=True), nullable=False)
    customer_id = Column(String, nullable=True)
    subscription_id = Column(String, nullable=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # The status that was saved, or "ignored".
    result = Column(String, nullable=True)
    # Empty until it has been dealt with, so that a failed one is tried again.
    processed_at = Column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<StripeEvent(event_id={self.event_id}, type={self.type})>"
