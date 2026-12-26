"""
Business and price ratings
==========================
The score that replaces `RecommendationEngine` (#67). `/api/v1/ratings`
and the new reports use it. It still uses some of that engine's scoring.

Two ratings and a fixed table, not one blended number. A good business is not
the same as a good price: blended together, the business part outweighed the
price, and almost nothing was ever a sell.

* **Business** (strong, average, weak) needs no price, so it can be shared.
* **Price** (cheap, fair, expensive) needs the price a user typed in. It and
  the call are private to that user and must not be stored in a shared report.

The free cash flow yield uses a typical year, so one year of heavy investment
cannot decide it, but a fall that lasts two years does.

Without both there is no call, and the reason is given. The DCF does not count:
it is steadier since #82, but nothing shows that it is right. The cut-offs were chosen on the same 21 companies they were
tried on: the calls respond to price, but nothing shows that they are right.
"""

from dataclasses import dataclass, field
from datetime import date
from statistics import median
from typing import Any, Optional

from ..core.sec_statements import Statements
from .financial_metrics_agent import FinancialMetricsAgent
from .recommendation import Factor, RecommendationEngine
from .valuation_agent import ValuationAgent

BUSINESS_WEIGHTS = {"quality": 0.40, "growth": 0.30, "financial_health": 0.30}
BUSINESS_LABELS = {
    "quality": "Profitability & Quality",
    "growth": "Growth",
    "financial_health": "Financial Health",
}
STRONG, WEAK = 0.60, 0.20

PRICE_WEIGHTS = {"pe_ratio": 0.40, "fcf_yield": 0.35, "ev_ebitda": 0.25}
CHEAP, EXPENSIVE = 0.25, -0.25

# The estimated value is shown for each, and never counts towards the call.
DISCOUNT_RATES = (0.08, 0.09, 0.10)

# Of the three parts of each rating, and the three measures of health.
MIN_PARTS = 2

# With three years, the middle one changes once a fall has lasted two. Five
# years hid lasting falls, and a plain average marked down growing companies.
TYPICAL_YEARS = 3

# An old price beside today's statements would give a call for neither day. It
# cannot be entered, and one saved earlier gives no current call.
MAX_PRICE_AGE_DAYS = 30

# A year, plus the months a company has to file the next report.
MAX_AGE_DAYS = 550

CALLS = {
    "strong": {"cheap": "strong buy", "fair": "buy", "expensive": "hold"},
    "average": {"cheap": "buy", "fair": "hold", "expensive": "sell"},
    "weak": {"cheap": "hold", "fair": "sell", "expensive": "strong sell"},
}

NO_STATEMENTS = "No annual statements were found."
TOO_OLD = "The newest annual statements found are too old (year ended {end})."
FINANCIAL = (
    "This looks like a bank, lender or insurer, or another company that does not "
    "report current assets and liabilities. These measures do not suit it."
)
TOO_LITTLE = "Too few of the figures this rating needs were found."
NO_PRICE = "Enter a share price to get a price rating and a call."
OTHER_CURRENCY = "The statements are in {currency}, so a price in dollars cannot be compared."
DEPOSITARY = (
    "This is a foreign company, and one of its US-listed shares may not equal one of the "
    "shares in its statements, so the price cannot be compared."
)


@dataclass(frozen=True)
class Rating:
    """One rating, or the reason there is none. `parts` holds each part's score."""

    label: Optional[str] = None
    score: Optional[float] = None
    reason: Optional[str] = None
    parts: dict[str, Optional[float]] = field(default_factory=dict)
    drivers: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class EstimatedValue:
    """
    A DCF value per share at 10%, 9% and 8%, or the reason there is none.

    In the currency of the statements, and per ordinary share.
    """

    low: Optional[float] = None
    central: Optional[float] = None
    high: Optional[float] = None
    reason: Optional[str] = None
    warnings: list[str] = field(default_factory=list)


_engine = RecommendationEngine()
_metrics = FinancialMetricsAgent()


def measure(statements: Statements, price: Optional[float] = None) -> dict[str, Any]:
    shares = statements.income_statement[0].get("weightedAverageShsOutDil")
    market = {"marketCap": price * shares} if price and shares else {}
    return _metrics.run(
        {
            "financials": {
                "income_statement": statements.income_statement,
                "balance_sheet": statements.balance_sheet,
                "cash_flow": statements.cash_flow,
            },
            "prices": [{"close": price}] if price else [],
            "profile": market,
        }
    )["groups"]


def _typical_fcf(statements: Statements) -> tuple[Optional[float], bool]:
    """
    Newest revenue times the median free cash flow margin of the latest years.
    With too few years it is the newest year's figure, and the flag is False.
    """
    newest = statements.cash_flow[0].get("freeCashFlow")
    margins = []
    years = zip(statements.cash_flow[:TYPICAL_YEARS], statements.income_statement)
    for cash_row, income_row in years:
        fcf, revenue = cash_row.get("freeCashFlow"), income_row.get("revenue")
        if fcf is None or revenue is None or revenue <= 0:
            break
        margins.append(fcf / revenue)
    if len(margins) < TYPICAL_YEARS:
        return newest, False
    return statements.income_statement[0]["revenue"] * median(margins), True


def unusable(statements: Optional[Statements], today: date) -> Optional[str]:
    """Why these statements cannot be rated at all, or None."""
    if statements is None or not statements.income_statement:
        return NO_STATEMENTS
    end = statements.income_statement[0]["date"]
    if (today - date.fromisoformat(end)).days > MAX_AGE_DAYS:
        return TOO_OLD.format(end=end)
    sheet = statements.balance_sheet[0]
    if "totalCurrentAssets" not in sheet and "totalCurrentLiabilities" not in sheet:
        return FINANCIAL
    return None


def _weigh(parts: dict[str, Optional[float]], weights: dict[str, float]) -> Optional[float]:
    if sum(score is not None for score in parts.values()) < MIN_PARTS:
        return None
    return _engine._blend([(parts[name], weight) for name, weight in weights.items()])


def rate_business(statements: Optional[Statements], today: date) -> Rating:
    """How good the business is, from its statements alone."""
    reason = unusable(statements, today)
    if reason:
        return Rating(reason=reason)

    groups = measure(statements)
    factors = {
        name: Factor(name, BUSINESS_LABELS[name], weight)
        for name, weight in BUSINESS_WEIGHTS.items()
    }
    _engine._score_quality(factors["quality"], {"groups": groups})
    _engine._score_growth(factors["growth"], {"groups": groups})

    # On one measure, a company whose debt is unknown can look perfectly safe.
    measures = (
        groups["liquidity"]["current_ratio"],
        groups["leverage"]["de_ratio"],
        groups["leverage"]["interest_coverage"],
    )
    if sum(value is not None for value in measures) >= MIN_PARTS:
        _engine._score_financial_health(factors["financial_health"], {"groups": groups})

    parts = {name: factor.score for name, factor in factors.items()}
    drivers = [driver for factor in factors.values() for driver in factor.drivers]
    score = _weigh(parts, BUSINESS_WEIGHTS)
    if score is None:
        return Rating(reason=TOO_LITTLE, parts=parts, drivers=drivers)
    label = "strong" if score >= STRONG else "weak" if score < WEAK else "average"
    return Rating(label, score, None, parts, drivers)


def rate_price(statements: Optional[Statements], price: Optional[float], today: date) -> Rating:
    """How a price in dollars compares with what the company earns."""
    reason = unusable(statements, today)
    if reason:
        return Rating(reason=reason)
    if statements.currency != "USD":
        return Rating(reason=OTHER_CURRENCY.format(currency=statements.currency))
    # 40-F is for Canadian companies, whose own shares trade in the US.
    if (statements.form or "").startswith("20-F"):
        return Rating(reason=DEPOSITARY)
    if not price or price <= 0:
        return Rating(reason=NO_PRICE)

    groups = measure(statements, price)
    pe = groups["valuation"]["pe_ratio"]
    ev_ebitda = groups["valuation"]["ev_ebitda"]

    shares = statements.income_statement[0].get("weightedAverageShsOutDil")
    fcf, typical = _typical_fcf(statements)
    fcf_yield = fcf / (price * shares) if fcf is not None and shares else None

    # A negative P/E is a loss, not a low price. A negative EV/EBITDA can be
    # a loss or a lot of cash, so it says nothing.
    parts = {
        "pe_ratio": -1.0 if pe is not None and pe < 0 else _engine._scale(pe, 40, 10),
        "fcf_yield": _engine._scale(fcf_yield, 0.005, 0.07),
        "ev_ebitda": (
            _engine._scale(ev_ebitda, 25, 8) if ev_ebitda is not None and ev_ebitda > 0 else None
        ),
    }
    drivers = []
    if pe is not None:
        drivers.append(f"P/E of {pe:.1f}" if pe >= 0 else "negative earnings")
    if fcf_yield is not None:
        basis = f"typical of {TYPICAL_YEARS} years" if typical else "newest year only"
        drivers.append(f"free cash flow yield of {fcf_yield:.1%} ({basis})")
    if parts["ev_ebitda"] is not None:
        drivers.append(f"EV/EBITDA of {ev_ebitda:.1f}")

    score = _weigh(parts, PRICE_WEIGHTS)
    if score is None:
        return Rating(reason=TOO_LITTLE, parts=parts, drivers=drivers)
    label = "cheap" if score >= CHEAP else "expensive" if score <= EXPENSIVE else "fair"
    return Rating(label, score, None, parts, drivers)


def dcf_input(statements: Statements) -> dict[str, Any]:
    """What `ValuationAgent` reads, with no market data."""
    return {
        "profile": {},
        "financials": {
            "income_statement": statements.income_statement,
            "balance_sheet": statements.balance_sheet,
            "cash_flow": statements.cash_flow,
        },
    }


def estimate_value(statements: Optional[Statements], today: date) -> EstimatedValue:
    """The DCF at fixed discount rates. It needs no price, so it can be shared."""
    reason = unusable(statements, today)
    if reason:
        return EstimatedValue(reason=reason)
    raw_data = dcf_input(statements)
    results = [ValuationAgent(discount_rate=rate).run(raw_data) for rate in DISCOUNT_RATES]
    # A range with an end missing would look surer than it is.
    for result in results:
        if result["dcf_intrinsic_value_per_share"] is None:
            return EstimatedValue(reason=result["error"])
    high, central, low = (result["dcf_intrinsic_value_per_share"] for result in results)
    warnings = list(dict.fromkeys(w for result in results for w in result["warnings"]))
    return EstimatedValue(low, central, high, None, warnings)


def call(business: Rating, price: Rating) -> Optional[str]:
    """Buy, hold or sell, or None unless there are both ratings."""
    if business.label is None or price.label is None:
        return None
    return CALLS[business.label][price.label]
