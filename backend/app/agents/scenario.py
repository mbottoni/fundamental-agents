"""
DCF scenarios
=============
The DCF with a user's own assumptions (#12), from the SEC statements alone.

It uses `ValuationAgent`, so every check there still applies: a company with
negative cash flow has no value whatever is assumed. The limits here are for
the assumptions. One that breaks them is refused with the reason, and never
moved to the nearest allowed value: that would answer a different question.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from ..core.sec_statements import Statements
from .rating import dcf_input, unusable
from .valuation_agent import ValuationAgent

# The rate used in the middle of the usual range.
DISCOUNT_RATE = 0.09

# What each is called in a message, and the lowest and highest allowed.
LIMITS = {
    "discount_rate": ("The discount rate", ValuationAgent.MIN_WACC, ValuationAgent.MAX_WACC),
    "growth": ("Growth", ValuationAgent.MIN_GROWTH, ValuationAgent.MAX_GROWTH),
    "terminal_growth": ("Long-term growth", 0.0, 0.04),
    "margin": ("The cash flow margin", 0.001, 1.0),
}

TOO_CLOSE = (
    "The discount rate must be at least {spread:.0%} above long-term growth. When they "
    "are closer, small changes in either make the value far too large."
)


ALMOST_NOTHING = (
    "With these assumptions, almost nothing is left for shareholders after the "
    "company's debt: less than one cent a share."
)


@dataclass(frozen=True)
class Scenario:
    value: Optional[float] = None
    reason: Optional[str] = None
    warnings: list[str] = field(default_factory=list)
    defaults: Optional[dict[str, float]] = None


def _refusal(chosen: dict[str, float], defaults: dict[str, float]) -> Optional[str]:
    problems = []
    for name, value in chosen.items():
        label, low, high = LIMITS[name]
        # Written this way round so that NaN, which compares as False, fails.
        if not low <= value <= high:
            problems.append(f"{label} must be between {low * 100:g}% and {high * 100:g}%.")
    if problems:
        return " ".join(problems)

    used = {**defaults, **chosen}
    if ValuationAgent.too_close(used["discount_rate"], used["terminal_growth"]):
        return TOO_CLOSE.format(spread=ValuationAgent.MIN_SPREAD_OVER_GROWTH)
    return None


def run(statements: Optional[Statements], today: date, chosen: dict[str, float]) -> Scenario:
    """The value per share with the chosen assumptions, and the usual ones for the rest."""
    reason = unusable(statements, today)
    if reason or statements is None:
        return Scenario(reason=reason)

    raw_data = dcf_input(statements)
    usual = ValuationAgent(discount_rate=DISCOUNT_RATE).run(raw_data)
    defaults = usual.get("assumptions")
    if defaults is None:
        return Scenario(reason=usual["error"])

    refusal = _refusal(chosen, defaults)
    if refusal:
        return Scenario(reason=refusal, defaults=defaults)

    result = ValuationAgent(
        discount_rate=chosen.get("discount_rate", DISCOUNT_RATE),
        perpetual_growth_rate=chosen.get("terminal_growth", defaults["terminal_growth"]),
        growth=chosen.get("growth"),
        margin=chosen.get("margin"),
    ).run(raw_data)
    if result["dcf_intrinsic_value_per_share"] == 0:
        # Above zero, but rounded down to it.
        return Scenario(reason=ALMOST_NOTHING, defaults=defaults)
    return Scenario(
        value=result["dcf_intrinsic_value_per_share"],
        reason=result.get("error"),
        warnings=result.get("warnings", []),
        defaults=defaults,
    )
