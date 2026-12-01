from datetime import date
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, Field, model_validator

from ..core.tickers import normalise_ticker
from .rating import Call

Quantity = Annotated[float, Field(gt=0, le=1_000_000_000, allow_inf_nan=False)]
# Shares can cost nothing, for example when given by an employer.
Cost = Annotated[float, Field(ge=0, le=10_000_000, allow_inf_nan=False)]
Price = Annotated[float, Field(gt=0, le=10_000_000, allow_inf_nan=False)]
Notes = Annotated[str, Field(max_length=500)]


class _PriceWithDate(BaseModel):
    price: Optional[Price] = None
    priced_on: Optional[date] = None

    @model_validator(mode="after")
    def price_and_date_go_together(self):
        # Sent together too: clearing only one would leave the other stored.
        sent = {"price", "priced_on"} & self.model_fields_set
        if len(sent) == 1 or (self.price is None) != (self.priced_on is None):
            raise ValueError("A price needs its date, and a date needs its price.")
        return self


class HoldingCreate(_PriceWithDate):
    ticker: Annotated[str, AfterValidator(normalise_ticker)]
    quantity: Quantity
    cost_per_share: Cost
    opened_on: Optional[date] = None
    notes: Optional[Notes] = None


class HoldingUpdate(_PriceWithDate):
    """Only what is sent changes. Null clears the date, notes, or price and its date."""

    # Not Optional: null is refused, and the default is never used.
    quantity: Quantity = 1
    cost_per_share: Cost = 0
    opened_on: Optional[date] = None
    notes: Optional[Notes] = None


class HoldingView(BaseModel):
    """A holding, and what it is worth at the user's latest price. US dollars."""

    id: int
    ticker: str
    quantity: float
    cost_per_share: float
    opened_on: Optional[date] = None
    notes: Optional[str] = None
    cost: float
    price: Optional[float] = None
    priced_on: Optional[date] = None
    # Whether the price is recent enough for the totals.
    is_current: bool
    value: Optional[float] = None
    gain: Optional[float] = None
    # Fractions, so 0.1 is 10%. `weight` is of the holdings that count.
    gain_fraction: Optional[float] = None
    weight: Optional[float] = None
    # The call saved with the latest price on the ratings page, and that
    # price's date. Not a new one.
    call: Optional[Call] = None
    call_on: Optional[date] = None


class PortfolioSummary(BaseModel):
    """Totals for the holdings with a price from the last 30 days, if any."""

    counted: int
    left_out: int
    cost: Optional[float] = None
    value: Optional[float] = None
    gain: Optional[float] = None
    gain_fraction: Optional[float] = None


class Portfolio(BaseModel):
    holdings: list[HoldingView]
    summary: PortfolioSummary
