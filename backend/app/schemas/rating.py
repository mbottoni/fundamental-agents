from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Call = Literal["strong buy", "buy", "hold", "sell", "strong sell"]


class BusinessRating(BaseModel):
    """How good the business is. With no label, `reason` says why."""

    model_config = ConfigDict(from_attributes=True)

    label: Optional[Literal["strong", "average", "weak"]] = None
    score: Optional[float] = None
    reason: Optional[str] = None
    parts: dict[str, Optional[float]] = {}
    drivers: list[str] = []


class PriceRating(BusinessRating):
    """How the user's price compares with what the company earns."""

    label: Optional[Literal["cheap", "fair", "expensive"]] = None


class EstimatedValue(BaseModel):
    """
    A DCF value per ordinary share, in the currency of the statements, at
    discount rates of 10% (low), 9% and 8% (high). It does not count towards
    the call. With no values, `reason` says why.
    """

    model_config = ConfigDict(from_attributes=True)

    low: Optional[float] = None
    central: Optional[float] = None
    high: Optional[float] = None
    reason: Optional[str] = None
    warnings: list[str] = []


class EnteredPriceIn(BaseModel):
    # Berkshire's A shares cost hundreds of thousands of dollars each.
    price: float = Field(gt=0, le=10_000_000, allow_inf_nan=False)
    priced_on: date


class EnteredPrice(BaseModel):
    """The user's latest price, with the call as it was when they saved it."""

    model_config = ConfigDict(from_attributes=True)

    price: float
    priced_on: date
    call: Optional[Call] = None
    year_end: date


class CompanyRating(BaseModel):
    """A company's rating, and the signed-in user's own price and call."""

    ticker: str
    source: str = "SEC EDGAR"
    year_end: Optional[date] = None
    currency: Optional[str] = None
    form: Optional[str] = None
    business: BusinessRating
    estimated_value: EstimatedValue
    # False when a price could not be compared, so there is no point asking.
    accepts_price: bool
    price_rating: PriceRating
    entered: Optional[EnteredPrice] = None
    # Where the user's price is, next to the range of estimated values.
    price_position: Optional[Literal["below", "within", "above"]] = None
    # Worked out now from `entered`; `entered.call` is what it was when saved.
    call: Optional[Call] = None
