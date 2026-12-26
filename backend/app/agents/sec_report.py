"""
The report from SEC filings
===========================
What every new analysis makes (`Orchestrator.run_analysis`). It replaced
`SynthesisReportingAgent` and the price-based charts (#67).

It takes no price and gives no buy, hold or sell call. A report is copied to
other users, and a price is private to the user who entered it. Without a price
there is no call, so the report says where to get one.

Everything is from the company's annual filings: no market data is used. A
figure that was not found is shown as not available, never as 0.
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import date
from typing import Any, Optional

from ..core.sec_statements import Statements
from . import rating

SOURCE = "SEC EDGAR"
NOT_AVAILABLE = "Not available"

# Columns in the table of past years, and the bars in its chart.
HISTORY = (
    ("revenue", "income_statement", "revenue", "Revenue"),
    ("operating_income", "income_statement", "operatingIncome", "Operating income"),
    ("net_income", "income_statement", "netIncome", "Net income"),
    ("free_cash_flow", "cash_flow", "freeCashFlow", "Free cash flow"),
)

PERCENT, RATIO, TIMES = "percent", "ratio", "times"

# Each table: its heading, then the group, key, name and kind of each figure.
MEASURES = (
    (
        "Profitability",
        (
            ("profitability", "gross_margin", "Gross margin", PERCENT),
            ("profitability", "operating_margin", "Operating margin", PERCENT),
            ("profitability", "net_margin", "Net margin", PERCENT),
            ("profitability", "roe", "Return on equity", PERCENT),
            ("profitability", "roa", "Return on assets", PERCENT),
            ("profitability", "roic", "Return on invested capital", PERCENT),
        ),
    ),
    (
        "Growth",
        (
            ("growth", "revenue_growth", "Revenue, one year", PERCENT),
            ("growth", "net_income_growth", "Net income, one year", PERCENT),
            ("growth", "eps_growth", "Earnings per share, one year", PERCENT),
            ("growth", "revenue_cagr_3y", "Revenue, yearly over three years", PERCENT),
            ("growth", "net_income_cagr_3y", "Net income, yearly over three years", PERCENT),
        ),
    ),
    (
        "Financial Health",
        (
            ("liquidity", "current_ratio", "Current ratio", RATIO),
            ("leverage", "de_ratio", "Debt to equity", RATIO),
            ("leverage", "interest_coverage", "Interest coverage", TIMES),
            ("cash_flow", "ocf_to_net_income", "Operating cash flow to net income", TIMES),
        ),
    ),
)


@dataclass(frozen=True)
class SecReport:
    """The report's text, and the data for its charts."""

    content: str
    chart_data: dict[str, Any]


def _plain(text: str) -> str:
    """
    Text from outside, as plain text on one line.

    Markdown gives some characters a meaning, so a name could otherwise add a
    link, a heading or a table cell to the report.
    """
    one_line = " ".join(text.split())[:120]
    return re.sub(r"([\\`*_{}\[\]()<>#+!|~:@/&-])", r"\\\1", one_line)


def _amount(value: Optional[float], currency: Optional[str]) -> str:
    if value is None:
        return NOT_AVAILABLE
    sign, size = ("-" if value < 0 else ""), abs(value)
    for limit, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if size >= limit:
            return f"{sign}{currency} {size / limit:,.2f}{unit}"
    return f"{sign}{currency} {size:,.2f}"


def _measure(value: Optional[float], kind: str) -> str:
    if value is None:
        return NOT_AVAILABLE
    if kind == PERCENT:
        return f"{value:.1%}"
    return f"{value:.2f}x" if kind == TIMES else f"{value:.2f}"


def _score(value: Optional[float]) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.2f}"


def _table(headings: list[str], rows: list[list[str]]) -> str:
    lines = [headings, ["---"] * len(headings), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def _history(statements: Statements) -> list[dict[str, Any]]:
    """Each year's main figures, oldest first."""
    years = []
    for position, income in enumerate(statements.income_statement):
        year: dict[str, Any] = {"year_end": income["date"]}
        for name, part, field, _ in HISTORY:
            year[name] = getattr(statements, part)[position].get(field)
        years.append(year)
    return years[::-1]


# Each as a share of the same year's revenue, in the Margins table.
MARGINS = (
    ("operating_income", "Operating margin"),
    ("net_income", "Net margin"),
    ("free_cash_flow", "Free cash flow margin"),
)


def _margins(history: list[dict[str, Any]]) -> str:
    """Each year's margins, newest first. Not available without a revenue above zero."""

    def margin(year: dict[str, Any], key: str) -> str:
        revenue, part = year["revenue"], year[key]
        if revenue is None or revenue <= 0 or part is None:
            return NOT_AVAILABLE
        return _measure(part / revenue, PERCENT)

    return "\n\n".join(
        [
            "Each as a share of that year's revenue, to show how they moved over the years.",
            _table(
                ["Year ended", *(label for _, label in MARGINS)],
                [
                    [year["year_end"], *(margin(year, key) for key, _ in MARGINS)]
                    for year in reversed(history)
                ],
            ),
        ]
    )


def _call_note(ticker: str, statements: Statements, today: date) -> str:
    """Why there is no call, and where to get one if this company can have one."""
    start = "**This report has no buy, hold or sell call.** "
    # Asked without a price, so this is only about the company.
    reason = rating.rate_price(statements, None, today).reason
    if reason != rating.NO_PRICE:
        return start + f"This company cannot have one. {reason}"
    return start + (
        "That needs a share price, and it is only for you. To get one, enter a price on the "
        f"[Ratings page](/rating/{ticker}). Other users cannot see it."
    )


# A change smaller than this is not listed in What Changed: one percentage
# point for a percentage, a tenth of the value for the others.
POINT, TENTH = 0.01, 0.10

# What Worth Checking looks for. Written out in the report, so that a reader
# knows what was checked when nothing was found.
CHECKS = (
    "a loss, negative free cash flow, falling revenue, current assets below current "
    "liabilities, interest coverage below 3x, debt over twice equity, negative equity, "
    "and operating cash flow below 80% of net income"
)


def _changes(groups: dict[str, Any], before: dict[str, Any], year_end: str) -> str:
    """Each profitability and health measure that moved, in words."""
    lines, compared = [], 0
    for heading, figures in MEASURES:
        if heading == "Growth":
            continue
        for group, key, label, kind in figures:
            now, then = groups[group].get(key), before[group].get(key)
            if now is None or then is None:
                continue
            compared += 1
            if kind == PERCENT:
                if abs(now - then) < POINT:
                    continue
            elif then == 0 or abs(now - then) < TENTH * abs(then):
                continue
            way = "rose" if now > then else "fell"
            lines.append(f"- {label} {way} from {_measure(then, kind)} to {_measure(now, kind)}.")
    if not compared:
        return "No measure could be compared: the figures needed were not found for both years."
    if not lines:
        return (
            f"Of the {compared} measures that could be compared, none moved by much in the "
            f"year ended {year_end}: none by a percentage point or more, and no ratio by a "
            "tenth or more."
        )
    return (
        f"In the year ended {year_end}, compared with the year before. Only changes of a "
        "percentage point or more, or of a tenth or more for a ratio, are listed.\n\n"
        + "\n".join(lines)
    )


def _checks(
    statements: Statements, groups: dict[str, Any], currency: Optional[str]
) -> tuple[str, list[str]]:
    """Facts from the newest year that a reader may want to look into: the text, and each one."""
    newest_income = statements.income_statement[0]
    net = newest_income.get("netIncome")
    fcf = statements.cash_flow[0].get("freeCashFlow") if statements.cash_flow else None
    growth = groups["growth"].get("revenue_growth")
    current = groups["liquidity"].get("current_ratio")
    coverage = groups["leverage"].get("interest_coverage")
    leverage = groups["leverage"].get("de_ratio")
    cash = groups["cash_flow"].get("ocf_to_net_income")
    found = []
    if net is not None and net < 0:
        found.append(f"It made a loss: net income was {_amount(net, currency)}.")
    if fcf is not None and fcf < 0:
        found.append(f"Free cash flow was negative: {_amount(fcf, currency)}.")
    if growth is not None and growth < 0:
        found.append(f"Revenue fell by {_measure(-growth, PERCENT)}.")
    if current is not None and current < 1:
        found.append(
            f"Current liabilities were larger than current assets (current ratio {_measure(current, RATIO)})."
        )
    if coverage is not None and coverage < 3:
        found.append(f"Operating income covered interest only {_measure(coverage, TIMES)}.")
    if leverage is not None and leverage < 0:
        found.append("Shareholders' equity was negative, so debt to equity means little.")
    elif leverage is not None and leverage > 2:
        found.append(f"Debt was over twice equity (debt to equity {_measure(leverage, RATIO)}).")
    if cash is not None and net is not None and net > 0 and cash < 0.8:
        found.append(
            f"Operating cash flow was well below net income ({_measure(cash, TIMES)}), so less "
            "of the profit came in as cash."
        )
    unknown = sum(value is None for value in (net, fcf, growth, current, coverage, leverage))
    missing = (
        f" Not everything could be checked: {unknown} of the figures they use were not found."
        if unknown
        else ""
    )
    if not found:
        return (
            f"Nothing that these checks look for was found in the newest year: {CHECKS}.{missing}",
            [],
        )
    return (
        "\n".join(f"- {line}" for line in found)
        + f"\n\nThese are facts to look into, not a verdict. The checks look for {CHECKS}.{missing}"
    ), found


def _business_section(business: rating.Rating) -> str:
    if business.label is None:
        lines = [f"**No rating.** {business.reason}"]
    else:
        lines = [
            f"**{business.label.capitalize()}**, with a score of {_score(business.score)}. "
            "Scores go from -1 (worst) to 1 (best). "
            f"{rating.STRONG:.2f} or more is strong, and below {rating.WEAK:.2f} is weak."
        ]
    if business.parts:
        lines.append(
            _table(
                ["Part", "Weight", "Score"],
                [
                    [
                        rating.BUSINESS_LABELS[name],
                        f"{rating.BUSINESS_WEIGHTS[name]:.0%}",
                        _score(score),
                    ]
                    for name, score in business.parts.items()
                ],
            )
        )
    if business.drivers:
        lines.append("Based on: " + ", ".join(business.drivers) + ".")
    return "\n\n".join(["## Business Rating", *lines])


def _value_section(value: rating.EstimatedValue, currency: Optional[str]) -> str:
    if value.reason is not None:
        lines = [f"**No estimate.** {value.reason}"]
    else:
        lines = [
            f"**{_amount(value.low, currency)} to {_amount(value.high, currency)}** per "
            "ordinary share, from a discounted cash flow (DCF) at discount rates of 10% to "
            f"8%. At 9% it is {_amount(value.central, currency)}."
        ]
        if value.warnings:
            lines.append("\n".join(f"- {warning}" for warning in value.warnings))
    lines.append(
        "This does not count towards any call. It depends heavily on its assumptions, and "
        "nothing shows that it is accurate."
    )
    return "\n\n".join(["## Estimated Value", *lines])


def build(
    ticker: str,
    statements: Statements,
    today: date,
    begin: Callable[[str], None] = lambda step: None,
) -> SecReport:
    """
    The report for a company with statements. One that cannot be rated still
    gets its figures, and the reason.

    `begin` is told the name of each step just before it runs. The report does
    not depend on it.
    """
    if not statements.income_statement:
        raise ValueError("There are no statements to report on.")

    name = statements.name or ticker
    currency = statements.currency
    year_end = statements.income_statement[0]["date"]
    form = statements.form or "annual report"
    begin("business")
    business = rating.rate_business(statements, today)
    begin("value")
    value = rating.estimate_value(statements, today)
    begin("figures")
    groups = rating.measure(statements)
    # The same measures a year earlier, to show which way each is going. The
    # rows are consecutive years, so the year before is the next row.
    before = None
    if len(statements.income_statement) > 1:
        before_end = statements.income_statement[1]["date"]
        before = rating.measure(
            replace(
                statements,
                income_statement=statements.income_statement[1:],
                balance_sheet=statements.balance_sheet[1:],
                cash_flow=statements.cash_flow[1:],
            )
        )
    history = _history(statements)
    begin("report")
    checks_text, checks = _checks(statements, groups, currency)

    def percent_bars(heading: str) -> list[dict[str, Any]]:
        """One of the tables above as bars, which are in percent."""
        bars = []
        for group, key, label, _ in dict(MEASURES)[heading]:
            figure = groups[group].get(key)
            bars.append({"name": label, "value": None if figure is None else figure * 100})
        return bars

    summary = (
        f"The business is rated **{business.label}** ({_score(business.score)})."
        if business.label
        else f"The business is not rated. {business.reason}"
    )
    sections = [
        f"# {_plain(name)} ({_plain(ticker)})",
        f"**Source:** {SOURCE}, {_plain(form)} for the year ended {year_end}, in {currency}. "
        f"**Report made on:** {today.isoformat()}.",
        "## Summary",
        summary,
        _call_note(ticker, statements, today),
        "## Worth Checking",
        checks_text,
        _business_section(business),
        _value_section(value, currency),
        "## Past Years",
        _table(
            ["Year ended", *(label for _, _, _, label in HISTORY)],
            [
                [year["year_end"], *(_amount(year[key], currency) for key, _, _, _ in HISTORY)]
                for year in reversed(history)
            ],
        ),
    ]
    if len(history) > 1:
        sections += ["## Margins", _margins(history)]
    if before is not None:
        sections += ["## What Changed", _changes(groups, before, year_end)]
    for heading, figures in MEASURES:
        sections.append(f"## {heading}")
        if before is None:
            sections.append(
                _table(
                    ["Measure", "Newest year"],
                    [
                        [label, _measure(groups[group].get(key), kind)]
                        for group, key, label, kind in figures
                    ],
                )
            )
            continue
        sections.append(
            _table(
                ["Measure", f"Year ended {year_end}", f"Year ended {before_end}"],
                [
                    [
                        label,
                        _measure(groups[group].get(key), kind),
                        _measure(before[group].get(key), kind),
                    ]
                    for group, key, label, kind in figures
                ],
            )
        )
    sections += [
        "## About This Report",
        f"All the figures come from the company's annual reports to the SEC, and the newest "
        f"are for the year ended {year_end}. They can be many months old. "
        f'"{NOT_AVAILABLE}" means that a figure was not found or could not be trusted. It does '
        "not mean zero. Figures can still be wrong, so check the filing before relying on one. "
        "The rating has not been tested against later returns.",
        "This is not financial advice.",
    ]

    return SecReport(
        content="\n\n".join(sections) + "\n",
        chart_data={
            "ticker": ticker,
            "company_name": name,
            "profitability": percent_bars("Profitability"),
            "growth": percent_bars("Growth"),
            "sec": {
                "source": SOURCE,
                "year_end": year_end,
                "currency": currency,
                "form": statements.form,
                "business": asdict(business),
                "estimated_value": asdict(value),
                "years": history,
                "checks": checks,
            },
        },
    )
