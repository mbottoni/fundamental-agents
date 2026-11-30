"""
The business rating from SEC filings, and each user's own price and call (#67).

The business rating is the same for everyone. The price and everything worked
out from it belong to the user who entered it, so every query is for the
signed-in user. The price travels in the request body, never in the URL,
because URLs are logged.
"""

import re
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.agents import rating, scenario
from app.api.deps import get_current_user
from app.core import sec
from app.core.db import get_db
from app.core.sec_statements import Statements

router = APIRouter()

# An old price beside today's statements would give a call for neither day. It
# cannot be entered, and one saved earlier gives no current call.
MAX_PRICE_AGE_DAYS = 30
PRICE_TOO_OLD = "Your price is from {day}. Enter a newer one to get a current call."


def _ticker(ticker: str) -> str:
    """One spelling for each ticker: BRK.B and BRK-B are the same shares."""
    if not re.fullmatch(r"[A-Za-z0-9.\-]{1,10}", ticker):
        raise HTTPException(status_code=422, detail="That is not a valid ticker symbol.")
    return ticker.upper().replace(".", "-")


Ticker = Annotated[str, Depends(_ticker)]


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _statements(ticker: str) -> Optional[Statements]:
    try:
        return sec.client.statements(ticker)
    except sec.SecNotConfigured:
        detail = "Company filings are not set up on this site."
    except sec.SecUnavailable:
        detail = "The SEC's filings could not be loaded just now. Please try again later."
    raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)


def _response(
    ticker: str,
    statements: Optional[Statements],
    entered: Optional[models.EnteredPrice],
    today: date,
) -> schemas.CompanyRating:
    business = rating.rate_business(statements, today)
    without_price = rating.rate_price(statements, None, today)
    accepts_price = without_price.reason == rating.NO_PRICE
    value = rating.estimate_value(statements, today)
    position = None
    if entered is None or not accepts_price:
        price = without_price
    elif (today - entered.priced_on).days > MAX_PRICE_AGE_DAYS:
        price = rating.Rating(reason=PRICE_TOO_OLD.format(day=entered.priced_on))
    else:
        price = rating.rate_price(statements, entered.price, today)
        if value.reason is None:
            position = (
                "below" if entered.price < value.low
                else "above" if entered.price > value.high
                else "within"
            )
    return schemas.CompanyRating(
        ticker=ticker,
        year_end=statements.income_statement[0]["date"] if statements else None,
        currency=statements.currency if statements else None,
        form=statements.form if statements else None,
        business=schemas.BusinessRating.model_validate(business),
        estimated_value=schemas.EstimatedValue.model_validate(value),
        accepts_price=accepts_price,
        price_rating=schemas.PriceRating.model_validate(price),
        entered=schemas.EnteredPrice.model_validate(entered) if entered else None,
        price_position=position,
        call=rating.call(business, price),
    )


@router.get("/{ticker}", response_model=schemas.CompanyRating)
def get_rating(
    ticker: Ticker,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The company's rating, with your own latest price and call if you saved one."""
    statements = _statements(ticker)
    entered = crud.get_latest_entered_price(db, user_id=current_user.id, ticker=ticker)
    return _response(ticker, statements, entered, _today())


@router.get("/{ticker}/scenario", response_model=schemas.Scenario)
def get_scenario(
    ticker: Ticker,
    chosen: Annotated[schemas.ChosenAssumptions, Query()],
    current_user: models.User = Depends(get_current_user),
):
    """
    The DCF with your own assumptions. Any left out is the usual one.

    Nothing is saved. Assumptions that cannot be used are not an error: the
    answer has no value, and `reason` says why.
    """
    found = scenario.run(_statements(ticker), _today(), chosen.model_dump(exclude_none=True))
    return schemas.Scenario.model_validate(found)


@router.put("/{ticker}/price", response_model=schemas.CompanyRating)
def save_price(
    ticker: Ticker,
    body: schemas.EnteredPriceIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Save a share price in US dollars. Only you can see it, or the call it gives."""
    today = _today()
    # It can already be tomorrow where the user is.
    if not today - timedelta(days=MAX_PRICE_AGE_DAYS) <= body.priced_on <= today + timedelta(days=1):
        raise HTTPException(
            status_code=422,
            detail=f"The price must be from the last {MAX_PRICE_AGE_DAYS} days.",
        )

    statements = _statements(ticker)
    unusable = rating.rate_price(statements, None, today).reason
    if unusable != rating.NO_PRICE:
        raise HTTPException(status_code=422, detail=unusable)

    business = rating.rate_business(statements, today)
    price = rating.rate_price(statements, body.price, today)
    crud.save_entered_price(
        db,
        user_id=current_user.id,
        ticker=ticker,
        priced_on=body.priced_on,
        price=body.price,
        business=business.label,
        price_rating=price.label,
        call=rating.call(business, price),
        year_end=date.fromisoformat(statements.income_statement[0]["date"]),
    )
    # What was saved may not have the latest date.
    latest = crud.get_latest_entered_price(db, user_id=current_user.id, ticker=ticker)
    return _response(ticker, statements, latest, today)


@router.delete("/{ticker}/price", status_code=status.HTTP_204_NO_CONTENT)
def delete_prices(
    ticker: Ticker,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Delete every price you saved for this company, and the calls they gave."""
    crud.delete_entered_prices(db, user_id=current_user.id, ticker=ticker)
