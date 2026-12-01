from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from ..db.base_class import Base, TableNameMixin, TimestampMixin


class SignInSession(Base, TableNameMixin, TimestampMixin):
    """
    One sign-in on one device, and which of its refresh tokens is the newest.

    Its tokens carry its id, so deleting the row ends it. It holds no token.
    """

    id = Column(String(32), primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Each refresh token carries the turn it was made for. Only this one is new.
    turn = Column(Integer, nullable=False)
    renewed_at = Column(DateTime(timezone=True), nullable=False)
    # When its newest refresh token runs out.
    expires_at = Column(DateTime(timezone=True), nullable=False)

    def __repr__(self) -> str:
        return f"<SignInSession(user_id={self.user_id}, turn={self.turn})>"
