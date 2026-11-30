"""Prices users entered. Every query here is for one user: there is no other kind."""

from datetime import date
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models.entered_price import EnteredPrice


def get_latest_entered_price(db: Session, user_id: int, ticker: str) -> Optional[EnteredPrice]:
    """The user's price with the latest date, or None."""
    return (
        db.query(EnteredPrice)
        .filter(EnteredPrice.user_id == user_id, EnteredPrice.ticker == ticker)
        .order_by(EnteredPrice.priced_on.desc())
        .first()
    )


def save_entered_price(
    db: Session, user_id: int, ticker: str, priced_on: date, **values: Any
) -> EnteredPrice:
    """Save the user's price for a day, replacing the one for that day if there is one."""
    key = {"user_id": user_id, "ticker": ticker, "priced_on": priced_on}
    row = db.query(EnteredPrice).filter_by(**key).first()
    if row is None:
        row = EnteredPrice(**key, **values)
        db.add(row)
        try:
            db.commit()
            return row
        except IntegrityError:
            # Saved twice at once, for example by a double click.
            db.rollback()
            row = db.query(EnteredPrice).filter_by(**key).one()
    for name, value in values.items():
        setattr(row, name, value)
    db.commit()
    return row


def delete_entered_prices(db: Session, user_id: int, ticker: str) -> None:
    """Delete every price the user entered for a ticker."""
    db.query(EnteredPrice).filter(
        EnteredPrice.user_id == user_id, EnteredPrice.ticker == ticker
    ).delete()
    db.commit()
