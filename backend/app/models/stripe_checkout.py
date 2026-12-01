from sqlalchemy import Column, ForeignKey, Integer, String

from ..db.base_class import Base, TableNameMixin, TimestampMixin


class StripeCheckout(Base, TableNameMixin, TimestampMixin):
    """
    A checkout page that someone could still pay on.

    When its account is deleted the row stays, without a user. That is the only
    proof that a later payment is for an account that was deleted here. An
    account we cannot find proves nothing: after a restored backup, newer ones
    are missing, and their owners may well be paying.
    """

    id = Column(Integer, primary_key=True)
    # Random, and in the subscription's metadata, so it can only be ours.
    reference = Column(String(32), unique=True, nullable=False)
    # Empty until Stripe has made it. Before that, nobody has its address.
    session_id = Column(String, nullable=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    def __repr__(self) -> str:
        return f"<StripeCheckout(id={self.id}, user_id={self.user_id})>"
