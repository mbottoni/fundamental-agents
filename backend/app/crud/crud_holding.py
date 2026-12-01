"""Shares users own. Every query here is for one user: there is no other kind."""

from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models.entered_price import EnteredPrice
from ..models.holding import Holding


def get_holdings(db: Session, user_id: int) -> list[Holding]:
    return db.query(Holding).filter(Holding.user_id == user_id).order_by(Holding.ticker).all()


def get_holding(db: Session, user_id: int, holding_id: int) -> Optional[Holding]:
    """The user's own holding, or None. Another user's looks like it does not exist."""
    return (
        db.query(Holding)
        .filter(Holding.user_id == user_id, Holding.id == holding_id)
        .first()
    )


def add_holding(db: Session, user_id: int, **values: Any) -> Optional[Holding]:
    """Add a holding, or None if the user already has one for the ticker."""
    row = Holding(user_id=user_id, **values)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    return row


def update_holding(db: Session, holding: Holding, **values: Any) -> None:
    for name, value in values.items():
        setattr(holding, name, value)
    db.commit()


def delete_holding(db: Session, holding: Holding) -> None:
    db.delete(holding)
    db.commit()


def get_latest_entered_prices(
    db: Session, user_id: int, tickers: list[str]
) -> dict[str, EnteredPrice]:
    """The user's price with the latest date for each of these tickers."""
    rows = (
        db.query(EnteredPrice)
        .filter(EnteredPrice.user_id == user_id, EnteredPrice.ticker.in_(tickers))
        .order_by(EnteredPrice.priced_on)
        .all()
    )
    return {row.ticker: row for row in rows}  # the last one wins
