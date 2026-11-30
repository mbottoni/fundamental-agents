"""
A user's own holdings (#10). Every query is for the signed-in user.

Holdings are named by id in the URL, not by ticker: URLs are logged, and a
ticker there would say what someone owns.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.agents.rating import MAX_PRICE_AGE_DAYS
from app.api.deps import get_current_user
from app.core.db import get_db
from app.services import portfolio

router = APIRouter()

MAX_HOLDINGS = 200


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _portfolio(db: Session, user: models.User) -> schemas.Portfolio:
    holdings = crud.get_holdings(db, user_id=user.id)
    rated = crud.get_latest_entered_prices(
        db, user_id=user.id, tickers=[holding.ticker for holding in holdings]
    )
    return portfolio.build(holdings, rated, _today())


def _check_dates(opened_on: Optional[date], priced_on: Optional[date]) -> None:
    today = _today()
    tomorrow = today + timedelta(days=1)  # it can already be tomorrow for the user
    if opened_on and opened_on > tomorrow:
        raise HTTPException(status_code=422, detail="The purchase date cannot be in the future.")
    if priced_on and not today - timedelta(days=MAX_PRICE_AGE_DAYS) <= priced_on <= tomorrow:
        raise HTTPException(
            status_code=422,
            detail=f"The price must be from the last {MAX_PRICE_AGE_DAYS} days.",
        )


def _own(db: Session, user: models.User, holding_id: int) -> models.Holding:
    holding = crud.get_holding(db, user_id=user.id, holding_id=holding_id)
    if holding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Holding not found.")
    return holding


@router.get("/", response_model=schemas.Portfolio)
def get_portfolio(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Your holdings, at the prices you entered. Only you can see them."""
    return _portfolio(db, current_user)


@router.post("/", response_model=schemas.Portfolio, status_code=status.HTTP_201_CREATED)
def add_holding(
    body: schemas.HoldingCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Add a holding. Each company can have one, with its average cost."""
    _check_dates(body.opened_on, body.priced_on)
    if len(crud.get_holdings(db, user_id=current_user.id)) >= MAX_HOLDINGS:
        raise HTTPException(
            status_code=422, detail=f"A portfolio can have up to {MAX_HOLDINGS} holdings."
        )
    if crud.add_holding(db, user_id=current_user.id, **body.model_dump()) is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{body.ticker} is already in your portfolio. Edit it to change it.",
        )
    return _portfolio(db, current_user)


@router.patch("/{holding_id}", response_model=schemas.Portfolio)
def update_holding(
    holding_id: int,
    body: schemas.HoldingUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Change a holding. Only what is sent changes."""
    holding = _own(db, current_user, holding_id)
    changes = body.model_dump(exclude_unset=True)
    _check_dates(changes.get("opened_on"), changes.get("priced_on"))
    crud.update_holding(db, holding, **changes)
    return _portfolio(db, current_user)


@router.delete("/{holding_id}", response_model=schemas.Portfolio)
def delete_holding(
    holding_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Delete a holding. Prices saved on the ratings page are kept."""
    crud.delete_holding(db, _own(db, current_user, holding_id))
    return _portfolio(db, current_user)
