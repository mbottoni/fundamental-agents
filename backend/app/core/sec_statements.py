"""
Annual financial statements from SEC filings.

The SEC publishes every figure a company has tagged in its filings ("company
facts"), not statements. This turns them into rows with the field names the
agents already read, newest year first.

What makes that harder than it sounds, and the rule for each:

* **Companies use different tags for the same figure, and change them.** Each
  figure has a list of tags in order of preference, tried for each year
  separately.
* **A reported figure can be wrong for its name.** A debt total is dropped when
  another debt figure for the same day is clearly larger, and depreciation and
  amortisation when its own parts add up to more.
* **A missing figure stays missing.** It is left out of the row, never 0: debt
  that could not be found is not the same as no debt.
* **An annual report holds quarters too.** A flow (revenue, cash flow) counts
  only if it covers about a year; a balance only on the last day of that year.
* **Figures are restated**, by corrections and stock splits. The most recently
  filed value for a period is the one used. Years too old to have been restated
  for a split lose their per-share figures.
* **Rows have to be consecutive years**, because growth is worked out by
  position. They stop at a missing year or a change of year end.
* **A company can change accounting standard, and not report in dollars.** The
  standard with the newest annual figures is used, and every row says its
  currency. Amounts must not be combined with a price in another one.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Optional

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}
# 52 or 53 weeks, or a calendar year, with a little room.
YEAR_DAYS = range(350, 381)

Number = float
Tags = tuple[str, ...]

# ── US GAAP ───────────────────────────────────────────────────

US_GAAP_FLOWS: dict[str, Tags] = {
    "revenue": (
        "Revenues",
        # Banks and lenders. Their contract revenue is only part of the total.
        "RevenuesNetOfInterestExpense",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ),
    "costOfRevenue": ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"),
    "grossProfit": ("GrossProfit",),
    "operatingIncome": ("OperatingIncomeLoss",),
    "incomeBeforeTax": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
        "ExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
        "MinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ),
    "incomeTaxExpense": ("IncomeTaxExpenseBenefit",),
    "interestExpense": (
        "InterestExpense",
        "InterestExpenseNonoperating",
        "InterestExpenseDebt",
        "InterestAndDebtExpense",  # Boeing
    ),
    # What belongs to shareholders. ProfitLoss includes minority interests.
    "netIncome": ("NetIncomeLoss", "ProfitLoss"),
    "operatingCashFlow": (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ),
    "capitalExpenditurePaid": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
    # `Depreciation` alone leaves out amortisation, so it is not used here. Each
    # of these can cover only part, so the largest is used (`LARGEST_IS_TOTAL`).
    "depreciationAndAmortization": (
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
    ),
    "dividendsPaidOut": ("PaymentsOfDividendsCommonStock", "PaymentsOfDividends"),
}
US_GAAP_PER_SHARE: dict[str, Tags] = {
    "eps": ("EarningsPerShareBasic", "IncomeLossFromContinuingOperationsPerBasicShare"),
    "epsDiluted": ("EarningsPerShareDiluted", "IncomeLossFromContinuingOperationsPerDilutedShare"),
}
US_GAAP_SHARES: dict[str, Tags] = {
    "weightedAverageShsOut": (
        "WeightedAverageNumberOfSharesOutstandingBasic",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    ),
    "weightedAverageShsOutDil": (
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    ),
}
US_GAAP_BALANCES: dict[str, Tags] = {
    "totalAssets": ("Assets",),
    "totalCurrentAssets": ("AssetsCurrent",),
    "totalCurrentLiabilities": ("LiabilitiesCurrent",),
    "totalStockholdersEquity": ("StockholdersEquity",),
    "totalEquity": (
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "StockholdersEquity",
    ),
    "cashAndCashEquivalents": ("CashAndCashEquivalentsAtCarryingValue",),
    "shortTermInvestments": ("MarketableSecuritiesCurrent", "ShortTermInvestments"),
    "inventory": (
        "InventoryNet",
        "InventoryNetOfAllowancesCustomerAdvancesAndProgressBillings",  # Boeing
    ),
    "netReceivables": ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent"),
}
# Debt is reported in pieces that overlap. `_total_debt` puts them together.
US_GAAP_DEBT: dict[str, Tags] = {
    "long_noncurrent": (
        "LongTermDebtNoncurrent",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermNotesPayable",  # Oracle
        "LongTermNotesAndLoans",
    ),
    "long_all": ("LongTermDebt",),  # with or without its current part
    "all_current": ("DebtCurrent",),  # every kind of short-term debt
    "long_current": ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"),
    "short_borrowings": ("ShortTermBorrowings",),  # commercial paper included
    "commercial_paper": ("CommercialPaper",),
}

# Other figures for debt owed, only used to check a total (`_contradicted`).
# None is a total to rely on by itself: each can cover just part of the debt.
US_GAAP_DEBT_CHECKS: Tags = (
    "DebtLongtermAndShorttermCombinedAmount",
    "DebtInstrumentCarryingAmount",
    "LongTermDebtNoncurrent",
    "LongTermDebt",
    "LongTermNotesPayable",
    "LongTermNotesAndLoans",
    "SeniorNotes",
    "SeniorLongTermNotes",
    "ConvertibleNotesPayable",
    "NotesPayable",
    "UnsecuredDebt",
    "LongTermLineOfCredit",
    "DebtCurrent",
)

# Totals where a tag can be used for just one part, so the largest value for a
# year is the fullest. In 2026 Salesforce used the first of its tags for fixed
# assets only ($1.2bn); the total in its cash flow statement is $3.6bn.
LARGEST_IS_TOTAL = ("depreciationAndAmortization",)
# Parts of depreciation and amortisation, only used to check the total. They
# are not added up to make one: other kinds of amortisation can be missing.
US_GAAP_DEPRECIATION_PARTS: Tags = ("Depreciation", "AmortizationOfIntangibleAssets")

# ── IFRS (foreign companies filing 20-F or 40-F) ──────────────

IFRS_FLOWS: dict[str, Tags] = {
    "revenue": ("Revenue", "RevenueFromContractsWithCustomers"),
    "costOfRevenue": ("CostOfSales",),
    "grossProfit": ("GrossProfit",),
    "operatingIncome": ("ProfitLossFromOperatingActivities",),
    "incomeBeforeTax": ("ProfitLossBeforeTax",),
    "incomeTaxExpense": ("IncomeTaxExpenseContinuingOperations",),
    "interestExpense": ("InterestExpense",),
    "netIncome": ("ProfitLossAttributableToOwnersOfParent", "ProfitLoss"),
    "operatingCashFlow": ("CashFlowsFromUsedInOperatingActivities",),
    "capitalExpenditurePaid": (
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    ),
    "depreciationAndAmortization": ("DepreciationAndAmortisationExpense",),
    "dividendsPaidOut": ("DividendsPaidClassifiedAsFinancingActivities",),
}
IFRS_PER_SHARE: dict[str, Tags] = {
    "eps": ("BasicEarningsLossPerShare",),
    "epsDiluted": ("DilutedEarningsLossPerShare",),
}
IFRS_SHARES: dict[str, Tags] = {
    "weightedAverageShsOut": ("WeightedAverageShares",),
    "weightedAverageShsOutDil": ("AdjustedWeightedAverageShares",),
}
IFRS_BALANCES: dict[str, Tags] = {
    "totalAssets": ("Assets",),
    "totalCurrentAssets": ("CurrentAssets",),
    "totalCurrentLiabilities": ("CurrentLiabilities",),
    "totalStockholdersEquity": ("EquityAttributableToOwnersOfParent", "Equity"),
    "totalEquity": ("Equity",),
    "cashAndCashEquivalents": ("CashAndCashEquivalents",),
    "inventory": ("Inventories",),
    "netReceivables": ("TradeAndOtherCurrentReceivables", "CurrentTradeReceivables"),
}
IFRS_DEBT: dict[str, Tags] = {"long_all": ("Borrowings",)}
# Only used to check `Borrowings`. Sony's leaves out its short-term borrowings,
# and a bank's can leave out its bonds.
IFRS_DEBT_CHECKS: Tags = ("BondsIssued", "NetDebt")
IFRS_DEBT_PARTS: Tags = (
    "LongtermBorrowings",
    "CurrentPortionOfLongtermBorrowings",
    "ShorttermBorrowings",
)


@dataclass(frozen=True)
class Standard:
    name: str
    flows: dict[str, Tags]
    per_share: dict[str, Tags]
    shares: dict[str, Tags]
    balances: dict[str, Tags]
    debt: dict[str, Tags]
    debt_checks: Tags = ()
    debt_parts: Tags = ()  # added up, for a check
    depreciation_parts: Tags = ()


STANDARDS = (
    Standard(
        "us-gaap",
        US_GAAP_FLOWS,
        US_GAAP_PER_SHARE,
        US_GAAP_SHARES,
        US_GAAP_BALANCES,
        US_GAAP_DEBT,
        US_GAAP_DEBT_CHECKS,
        depreciation_parts=US_GAAP_DEPRECIATION_PARTS,
    ),
    Standard(
        "ifrs-full",
        IFRS_FLOWS,
        IFRS_PER_SHARE,
        IFRS_SHARES,
        IFRS_BALANCES,
        IFRS_DEBT,
        IFRS_DEBT_CHECKS,
        IFRS_DEBT_PARTS,
    ),
)

INCOME_FIELDS = (
    "revenue",
    "costOfRevenue",
    "grossProfit",
    "operatingIncome",
    "incomeBeforeTax",
    "incomeTaxExpense",
    "interestExpense",
    "netIncome",
    "depreciationAndAmortization",
    "ebitda",
    "eps",
    "epsDiluted",
    "weightedAverageShsOut",
    "weightedAverageShsOutDil",
)
BALANCE_FIELDS = (
    *US_GAAP_BALANCES,
    "cashAndShortTermInvestments",
    "totalDebt",
)
CASH_FLOW_FIELDS = (
    "netIncome",
    "operatingCashFlow",
    "capitalExpenditure",
    "freeCashFlow",
    "depreciationAndAmortization",
    "commonDividendsPaid",
)
# Without these a year says too little to be worth a row.
REQUIRED = ("revenue", "netIncome")


@dataclass
class Statements:
    """Annual statements, newest first, in one currency."""

    income_statement: list[dict[str, Any]] = field(default_factory=list)
    balance_sheet: list[dict[str, Any]] = field(default_factory=list)
    cash_flow: list[dict[str, Any]] = field(default_factory=list)
    currency: Optional[str] = None
    standard: Optional[str] = None
    # The kind of annual report the newest year came from: 10-K, 20-F or 40-F.
    form: Optional[str] = None
    # As the company gave it to the SEC, so it is text from outside.
    name: Optional[str] = None

    @property
    def missing(self) -> list[str]:
        """Fields with no value in the newest year, for showing what is not known."""
        if not self.income_statement:
            return []
        newest = (
            (self.income_statement[0], INCOME_FIELDS),
            (self.balance_sheet[0], BALANCE_FIELDS),
            (self.cash_flow[0], CASH_FLOW_FIELDS),
        )
        return sorted({f for row, names in newest for f in names if f not in row})


# ── reading facts ─────────────────────────────────────────────

Values = dict[str, Number]  # period end -> value


def _annual_values(facts: dict, tag: str, unit: str, flow: bool) -> Values:
    """One tag's value for each year end, from annual reports only."""
    best: dict[str, tuple[str, Number]] = {}
    for fact in ((facts.get(tag) or {}).get("units") or {}).get(unit) or []:
        end, value = fact.get("end"), fact.get("val")
        if fact.get("form") not in ANNUAL_FORMS or not end or value is None:
            continue
        start = fact.get("start")
        if flow:
            if not start:
                continue
            if (date.fromisoformat(end) - date.fromisoformat(start)).days not in YEAR_DAYS:
                continue
        elif start:
            continue
        filed = fact.get("filed") or ""
        if end not in best or filed > best[end][0]:
            best[end] = (filed, float(value))
    return {end: value for end, (_, value) in best.items()}


def _form(facts: dict, tags: Tags, unit: str, end: str) -> Optional[str]:
    """The annual report form last used to report a year, by any of the tags."""
    filings = [
        (fact.get("filed") or "", fact["form"])
        for tag in tags
        for fact in ((facts.get(tag) or {}).get("units") or {}).get(unit) or []
        if fact.get("end") == end and fact.get("form") in ANNUAL_FORMS
    ]
    return max(filings)[1] if filings else None


def _first_by_year(facts: dict, tags: Iterable[str], unit: str, flow: bool) -> Values:
    """For each year separately, the value from the first tag that has one."""
    found: Values = {}
    for tag in tags:
        for end, value in _annual_values(facts, tag, unit, flow).items():
            found.setdefault(end, value)
    return found


def _revenue_by_year(facts: dict, tags: Iterable[str], unit: str, flow: bool) -> Values:
    """
    As `_first_by_year`, but a 0 is used only when no tag has another value.

    Flowserve tags `Revenues` as 0 every year, beside $4.7bn of contract
    revenue in 2025. This is for revenue only: net income attributable to
    shareholders really can be 0 beside another profit. The largest is not
    used, because hedging losses can make the total smaller than contracts.
    """
    found: Values = {}
    for tag in tags:
        for end, value in _annual_values(facts, tag, unit, flow).items():
            if not found.get(end):
                found[end] = value
    return found


def _largest_by_year(facts: dict, tags: Iterable[str], unit: str, flow: bool) -> Values:
    """For each year separately, the largest value any of the tags has."""
    found: Values = {}
    for tag in tags:
        for end, value in _annual_values(facts, tag, unit, flow).items():
            found[end] = max(value, found.get(end, value))
    return found


def _currency(facts: dict, standard: Standard) -> tuple[Optional[str], str]:
    """The currency with the newest annual revenue, and the year end it reaches."""
    newest: tuple[str, str] = ("", "")  # (end, currency)
    for tag in standard.flows["revenue"]:
        for unit in (facts.get(tag) or {}).get("units") or {}:
            ends = _annual_values(facts, tag, unit, flow=True)
            # On a tie (a dollar "convenience" figure beside the real one),
            # the currency with more history is the one it reports in.
            if ends:
                candidate = (max(ends), unit)
                if candidate[0] > newest[0] or (
                    candidate[0] == newest[0]
                    and len(ends) > len(_annual_values(facts, tag, newest[1], flow=True))
                ):
                    newest = candidate
    return (newest[1] or None), newest[0]


# How large debt due within a year may be, next to `LongTermDebt`, before not
# knowing whether it is included makes the total too uncertain to use.
AMBIGUOUS_SHARE = 0.05


def _total_debt(parts: dict[str, Optional[Number]]) -> Optional[Number]:
    """
    Debt from pieces that overlap, counting each once; None if none was found.

    Leases are not added. If only short-term debt was reported, the long-term
    part is unknown rather than zero, so there is no total.
    """
    short_other = parts.get("short_borrowings")
    if short_other is None:
        short_other = parts.get("commercial_paper")

    noncurrent = parts.get("long_noncurrent")
    if noncurrent is not None:
        current = parts.get("all_current")
        if current is None:
            current = (parts.get("long_current") or 0.0) + (short_other or 0.0)
        return noncurrent + current

    long_all = parts.get("long_all")
    if long_all is None:
        return None
    # `LongTermDebt` by itself is ambiguous: Apple's includes the part due
    # within a year, Adobe's does not. When that part matters, adding it might
    # count it twice and leaving it out might miss it, so there is no total.
    due_soon = max(parts.get("long_current") or 0.0, parts.get("all_current") or 0.0)
    if due_soon > long_all * AMBIGUOUS_SHARE:
        return None
    return long_all + (short_other or 0.0)


# How much larger another debt figure may be. Face value and carrying amount
# differ by a few percent; a figure this much larger means debt was missed.
CONTRADICTION = 1.25


def _contradicted(total: Number, others: Iterable[Number]) -> bool:
    """
    Whether the same filings show clearly more debt than this total.

    A tag can be reported for only part of what its name says. In 2022 Oracle
    tagged `LongTermDebt` as 0 while owing $75.9 billion: a reported figure,
    not a missing one, so leaving out what is missing did not help.
    """
    return any(other > total * CONTRADICTION for other in others)


PER_SHARE_FIELDS = ("eps", "epsDiluted", "weightedAverageShsOut", "weightedAverageShsOutDil")
# Net income and EPS times shares differ with preferred dividends and more than
# one class of share, but not by this much: one is in the wrong unit. FIZZ gave
# its shares in thousands, NatWest an EPS in pence.
WRONG_UNIT = 10
# Too small an EPS is mostly rounding, so it cannot be checked this way.
SMALLEST_CHECKED_EPS = 0.05
# A larger change in shares in one year means a split, a merger or a listing.
# Only the years in the latest reports are restated for a split, so the older
# ones cannot be compared with them. The smallest usual split is 5 for 4.
SHARES_CHANGED = 1.2
# How far gross profit may be from revenue less cost, as a share of revenue.
GROSS_PROFIT_TOLERANCE = 0.02
# How much more its parts may add up to than depreciation and amortisation.
DEPRECIATION_TOLERANCE = 0.05
# A negative one has the wrong sign (all six of LKQ's interest figures) or is
# net of income. Which is not known, so it is not turned positive.
NEVER_NEGATIVE = ("costOfRevenue", "interestExpense", "depreciationAndAmortization")


def _drop_unreliable(values: dict[str, Number], depreciation_parts: Number = 0.0) -> None:
    """Remove figures with an impossible sign, or that others show to be wrong."""
    for name in NEVER_NEGATIVE:
        if values.get(name, 0.0) < 0:
            del values[name]
    total = values.get("depreciationAndAmortization")
    if total is not None and depreciation_parts > total * (1 + DEPRECIATION_TOLERANCE):
        del values["depreciationAndAmortization"]

    eps, shares = values.get("eps"), values.get("weightedAverageShsOut")
    if eps is not None and abs(eps) >= SMALLEST_CHECKED_EPS and shares:
        ratio = abs(values["netIncome"] / (eps * shares))
        if not 1 / WRONG_UNIT < ratio < WRONG_UNIT:
            for name in PER_SHARE_FIELDS:
                values.pop(name, None)

    if "grossProfit" in values and "costOfRevenue" in values:
        difference = values["revenue"] - values["costOfRevenue"] - values["grossProfit"]
        if abs(difference) > abs(values["revenue"]) * GROSS_PROFIT_TOLERANCE:
            # One is wrong, or was restated without the other. Which is not known.
            del values["grossProfit"], values["costOfRevenue"]


def _drop_old_share_basis(income_statement: list[dict[str, Any]]) -> None:
    """Remove per-share figures that cannot be compared with the newest year's."""
    if not income_statement:
        return
    newer = income_statement[0].get("weightedAverageShsOut")
    comparable = newer is not None
    for row in income_statement[1:]:
        shares = row.get("weightedAverageShsOut")
        if comparable and shares:
            comparable = 1 / SHARES_CHANGED <= newer / shares <= SHARES_CHANGED
            newer = shares
        if not comparable or not shares:
            for name in PER_SHARE_FIELDS:
                row.pop(name, None)


def _consecutive(ends: list[str]) -> list[str]:
    """The newest year ends, up to the first that is not a year before the last."""
    kept = ends[:1]
    for end in ends[1:]:
        if (date.fromisoformat(kept[-1]) - date.fromisoformat(end)).days not in YEAR_DAYS:
            break
        kept.append(end)
    return kept


def _derive(values: dict[str, Number]) -> None:
    """Add the figures worked out from others, only when every part is known."""

    def known(*names: str) -> bool:
        return all(name in values for name in names)

    if "grossProfit" not in values and known("revenue", "costOfRevenue"):
        values["grossProfit"] = values["revenue"] - values["costOfRevenue"]
    if known("operatingIncome", "depreciationAndAmortization"):
        values["ebitda"] = values["operatingIncome"] + values["depreciationAndAmortization"]
    if known("cashAndCashEquivalents"):
        values["cashAndShortTermInvestments"] = values["cashAndCashEquivalents"] + values.get(
            "shortTermInvestments", 0.0
        )
    # The agents expect money paid out to be negative.
    if known("capitalExpenditurePaid"):
        values["capitalExpenditure"] = -abs(values["capitalExpenditurePaid"])
    if known("operatingCashFlow", "capitalExpenditure"):
        values["freeCashFlow"] = values["operatingCashFlow"] + values["capitalExpenditure"]
    if known("dividendsPaidOut"):
        values["commonDividendsPaid"] = -abs(values["dividendsPaidOut"])


def build_statements(company_facts: dict[str, Any], years: int = 5) -> Statements:
    """Turn a company-facts response into statements. Empty if it has no annual ones."""
    all_facts = company_facts.get("facts") or {}

    chosen: Optional[tuple[str, Standard, str]] = None
    for standard in STANDARDS:
        currency, newest = _currency(all_facts.get(standard.name) or {}, standard)
        if currency and (chosen is None or newest > chosen[0]):
            chosen = (newest, standard, currency)
    if chosen is None:
        return Statements()
    _, standard, currency = chosen
    facts = all_facts[standard.name]

    series: dict[str, Values] = {}
    for names, unit, flow in (
        (standard.flows, currency, True),
        (standard.per_share, f"{currency}/shares", True),
        (standard.shares, "shares", True),
        (standard.balances, currency, False),
    ):
        for name, tags in names.items():
            by_year = _first_by_year
            if name == "revenue":
                by_year = _revenue_by_year
            elif name in LARGEST_IS_TOTAL:
                by_year = _largest_by_year
            series[name] = by_year(facts, tags, unit, flow)
    debt = {
        name: _first_by_year(facts, tags, currency, flow=False)
        for name, tags in standard.debt.items()
    }

    debt_checks = [_annual_values(facts, tag, currency, flow=False) for tag in standard.debt_checks]

    debt_parts = [_annual_values(facts, tag, currency, flow=False) for tag in standard.debt_parts]
    depreciation_parts = [
        _annual_values(facts, tag, currency, flow=True) for tag in standard.depreciation_parts
    ]

    ends = sorted(set.intersection(*(set(series[name]) for name in REQUIRED)), reverse=True)
    # If one of them goes on for longer, the newest years were not found, and
    # older ones must not pass for the newest. Morgan Stanley's stopped at 2014.
    if not ends or any(max(series[name]) > ends[0] for name in REQUIRED):
        return Statements()
    ends = _consecutive(ends)[:years]

    entity = company_facts.get("entityName")
    result = Statements(
        name=entity.strip() or None if isinstance(entity, str) else None,
        currency=currency,
        standard=standard.name,
        form=_form(facts, standard.flows["netIncome"], currency, ends[0]),
    )
    for end in ends:
        values = {name: by_end[end] for name, by_end in series.items() if end in by_end}
        total_debt = _total_debt({name: by_end.get(end) for name, by_end in debt.items()})
        others = [by_end[end] for by_end in debt_checks if end in by_end]
        others.append(sum(by_end.get(end, 0.0) for by_end in debt_parts))
        # A total that is too low makes a company look worth more than it is,
        # so a doubtful one is treated as not found.
        if total_debt is not None and not _contradicted(total_debt, others):
            values["totalDebt"] = total_debt
        _drop_unreliable(values, sum(by_end.get(end, 0.0) for by_end in depreciation_parts))
        _derive(values)

        about = {"date": end, "reportedCurrency": currency, "period": "FY"}
        for rows, fields in (
            (result.income_statement, INCOME_FIELDS),
            (result.balance_sheet, BALANCE_FIELDS),
            (result.cash_flow, CASH_FLOW_FIELDS),
        ):
            rows.append({**about, **{n: values[n] for n in fields if n in values}})
    _drop_old_share_basis(result.income_statement)
    return result
