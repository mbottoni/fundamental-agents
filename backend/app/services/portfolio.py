"""
What a user's holdings are worth, at the prices they entered.

No market data is used, and nothing is requested: the call beside a holding is
the one saved with the user's price on the ratings page.

Only prices from the last 30 days count towards the totals and weights.
Adding a month-old price to a year-old one gives the value of no day. An older
price is still shown for its own holding, with its date.
"""

from datetime import date
from typing import Optional

from ..agents.rating import MAX_PRICE_AGE_DAYS
from ..models.entered_price import EnteredPrice
from ..models.holding import Holding
from ..schemas.portfolio import HoldingView, Portfolio, PortfolioSummary


def _fraction(gain: float, cost: float) -> Optional[float]:
    # Shares can have cost nothing, and then there is no percentage.
    return gain / cost if cost > 0 else None


def _view(holding: Holding, rated: Optional[EnteredPrice], today: date) -> HoldingView:
    price, priced_on = holding.price, holding.priced_on
    # On the same day, the price typed in for this holding is used.
    if rated and (priced_on is None or rated.priced_on > priced_on):
        price, priced_on = rated.price, rated.priced_on

    cost = holding.quantity * holding.cost_per_share
    value = None if price is None else holding.quantity * price
    gain = None if value is None else value - cost
    return HoldingView(
        id=holding.id,
        ticker=holding.ticker,
        quantity=holding.quantity,
        cost_per_share=holding.cost_per_share,
        opened_on=holding.opened_on,
        notes=holding.notes,
        cost=cost,
        price=price,
        priced_on=priced_on,
        is_current=priced_on is not None and (today - priced_on).days <= MAX_PRICE_AGE_DAYS,
        value=value,
        gain=gain,
        gain_fraction=None if gain is None else _fraction(gain, cost),
        call=rated.call if rated else None,
        call_on=rated.priced_on if rated and rated.call else None,
    )


def build(
    holdings: list[Holding], rated: dict[str, EnteredPrice], today: date
) -> Portfolio:
    views = [_view(holding, rated.get(holding.ticker), today) for holding in holdings]
    counted = [view for view in views if view.is_current]
    summary = PortfolioSummary(counted=len(counted), left_out=len(views) - len(counted))
    if counted:
        summary.cost = sum(view.cost for view in counted)
        summary.value = sum(view.value for view in counted)
        summary.gain = summary.value - summary.cost
        summary.gain_fraction = _fraction(summary.gain, summary.cost)
        for view in counted:
            view.weight = view.value / summary.value
    return Portfolio(holdings=views, summary=summary)
