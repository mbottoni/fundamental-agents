from sqlalchemy import Column, Date, Float, ForeignKey, Integer, String, UniqueConstraint

from ..db.base_class import Base, TableNameMixin, TimestampMixin


class EnteredPrice(Base, TableNameMixin, TimestampMixin):
    """
    A share price one user typed in, and the call it gave at the time.

    Private to that user (#67). It must never reach a report, which other
    users can be given a copy of, or anything else they can see.
    """

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    ticker = Column(String(10), nullable=False)
    price = Column(Float, nullable=False)
    # The day the price is from, not the day it was typed in.
    priced_on = Column(Date, nullable=False)

    # As they were when it was saved. Newer statements can change them.
    business = Column(String(10), nullable=True)
    price_rating = Column(String(10), nullable=True)
    call = Column(String(11), nullable=True)
    year_end = Column(Date, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "ticker", "priced_on", name="uq_entered_price_day"),
    )

    def __repr__(self) -> str:
        # Not the price or the call: this can end up in a log.
        return f"<EnteredPrice(id={self.id}, user_id={self.user_id})>"
