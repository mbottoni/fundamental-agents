from sqlalchemy import Column, Date, Float, ForeignKey, Integer, String, UniqueConstraint

from ..db.base_class import Base, TableNameMixin, TimestampMixin


class Holding(Base, TableNameMixin, TimestampMixin):
    """
    Shares one user owns, in US dollars. Private to that user, like
    `EnteredPrice`: it must never reach a report or another user.
    """

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    ticker = Column(String(10), nullable=False)
    quantity = Column(Float, nullable=False)
    # The average, so each ticker needs only one holding.
    cost_per_share = Column(Float, nullable=False)
    opened_on = Column(Date, nullable=True)
    notes = Column(String(500), nullable=True)

    # For what the ratings page cannot take a price for, such as a bank or a
    # fund. Both or neither. The newer of this and the rating's price is used.
    price = Column(Float, nullable=True)
    priced_on = Column(Date, nullable=True)

    __table_args__ = (UniqueConstraint("user_id", "ticker", name="uq_holding_ticker"),)

    def __repr__(self) -> str:
        # Nothing about what is held: this can end up in a log.
        return f"<Holding(id={self.id}, user_id={self.user_id})>"
