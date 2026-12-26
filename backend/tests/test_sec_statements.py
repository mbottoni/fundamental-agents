"""
Building statements from SEC facts.

The facts have the SEC's real structure; the numbers are made up. Each trap
here was seen in a real company's filings, or follows from how they are
reported.
"""

import pytest

from app.core.sec_statements import _total_debt, build_statements

END, PRIOR = "2025-12-31", "2024-12-31"


def flow(value, end=END, start=None, filed="2026-02-01", form="10-K") -> dict:
    start = start or f"{end[:4]}-01-01"
    return {"start": start, "end": end, "val": value, "filed": filed, "form": form}


def balance(value, end=END, filed="2026-02-01", form="10-K") -> dict:
    return {"end": end, "val": value, "filed": filed, "form": form}


def company(tags: dict, unit="USD", standard="us-gaap") -> dict:
    """Facts by tag. A (unit, facts) pair overrides the unit for that tag."""
    built = {}
    for tag, facts in tags.items():
        u, rows = facts if isinstance(facts, tuple) else (unit, facts)
        built[tag] = {"units": {u: rows}}
    return {"facts": {standard: built}}


BASE = {"Revenues": [flow(100)], "NetIncomeLoss": [flow(10)]}


def newest(tags: dict, statement="income_statement") -> dict:
    return getattr(build_statements(company({**BASE, **tags})), statement)[0]


def test_rows_use_the_fields_the_agents_read():
    found = build_statements(
        company(
            {
                **BASE,
                "CostOfRevenue": [flow(60)],
                "OperatingIncomeLoss": [flow(20)],
                "DepreciationDepletionAndAmortization": [flow(5)],
                "EarningsPerShareBasic": ("USD/shares", [flow(1.5)]),
                "WeightedAverageNumberOfSharesOutstandingBasic": ("shares", [flow(7)]),
                "StockholdersEquity": [balance(50)],
                "CashAndCashEquivalentsAtCarryingValue": [balance(8)],
                "MarketableSecuritiesCurrent": [balance(4)],
                "NetCashProvidedByUsedInOperatingActivities": [flow(30)],
                "PaymentsToAcquirePropertyPlantAndEquipment": [flow(12)],
                "PaymentsOfDividends": [flow(3)],
            }
        )
    )
    income, sheet, cash = (found.income_statement[0], found.balance_sheet[0], found.cash_flow[0])
    assert (found.standard, found.currency) == ("us-gaap", "USD")
    assert (income["date"], income["reportedCurrency"]) == (END, "USD")
    assert (income["grossProfit"], income["ebitda"], income["eps"]) == (40, 25, 1.5)
    assert income["weightedAverageShsOut"] == 7
    assert sheet["totalStockholdersEquity"] == sheet["totalEquity"] == 50
    assert sheet["cashAndShortTermInvestments"] == 12
    assert (cash["capitalExpenditure"], cash["commonDividendsPaid"]) == (-12, -3)
    assert cash["freeCashFlow"] == 18


class TestMissingIsNotZero:
    def test_a_missing_figure_is_left_out_and_listed(self):
        found = build_statements(company(BASE))
        for rows in (found.income_statement, found.balance_sheet, found.cash_flow):
            assert 0 not in rows[0].values() and None not in rows[0].values()
        assert "totalDebt" not in found.balance_sheet[0]
        assert {"totalDebt", "freeCashFlow", "operatingIncome"} <= set(found.missing)

    def test_a_reported_zero_is_kept(self):
        assert newest({"InterestExpense": [flow(0)]})["interestExpense"] == 0

    @pytest.mark.parametrize(
        ("tags", "statement", "field"),
        [
            (
                {"NetCashProvidedByUsedInOperatingActivities": [flow(30)]},
                "cash_flow",
                "freeCashFlow",
            ),
            ({"OperatingIncomeLoss": [flow(20)]}, "income_statement", "ebitda"),
            (
                {"OperatingIncomeLoss": [flow(20)], "Depreciation": [flow(5)]},
                "income_statement",
                "ebitda",
            ),
        ],
    )
    def test_nothing_is_worked_out_from_half_its_parts(self, tags, statement, field):
        assert field not in newest(tags, statement)


class TestChoosingTheValue:
    def test_a_year_takes_its_own_tag_when_a_company_switches(self):
        found = build_statements(
            company(
                {
                    "SalesRevenueNet": [flow(80, PRIOR)],
                    "RevenueFromContractWithCustomerExcludingAssessedTax": [flow(100)],
                    "NetIncomeLoss": [flow(10), flow(8, PRIOR)],
                }
            )
        )
        assert [r["revenue"] for r in found.income_statement] == [100, 80]

    def test_total_revenue_is_preferred_to_the_part_from_contracts(self):
        tags = {"RevenueFromContractWithCustomerExcludingAssessedTax": [flow(90)]}
        assert newest(tags)["revenue"] == 100

    def test_eps_can_be_under_continuing_operations(self):
        tags = {"IncomeLossFromContinuingOperationsPerBasicShare": ("USD/shares", [flow(2)])}
        assert newest(tags)["eps"] == 2

    @pytest.mark.parametrize("start", ["2025-10-01", "2025-07-01", "2024-01-01"])
    def test_only_periods_of_about_a_year_count(self, start):
        """An annual report also holds the fourth quarter, under the same tag."""
        tags = {"OperatingIncomeLoss": [flow(5, start=start, filed="2026-03-01"), flow(20)]}
        assert newest(tags)["operatingIncome"] == 20

    @pytest.mark.parametrize(
        ("start", "end"), [("2024-12-29", "2025-12-27"), ("2024-12-29", "2026-01-03")]
    )
    def test_years_of_52_and_53_weeks_count(self, start, end):
        found = build_statements(
            company(
                {
                    "Revenues": [flow(100, end, start)],
                    "NetIncomeLoss": [flow(10, end, start)],
                }
            )
        )
        assert found.income_statement[0]["date"] == end

    def test_quarterly_reports_are_ignored(self):
        found = build_statements(
            company(
                {
                    "Revenues": [flow(100, form="10-Q")],
                    "NetIncomeLoss": [flow(10, form="10-Q")],
                }
            )
        )
        assert found.income_statement == []

    def test_the_latest_filing_wins_in_any_order(self):
        """EPS reported before a split is restated after it."""
        old, new = flow(20, filed="2026-02-01"), flow(5, filed="2027-02-01", form="10-K/A")
        for facts in ([old, new], [new, old]):
            assert newest({"EarningsPerShareBasic": ("USD/shares", facts)})["eps"] == 5

    def test_a_balance_from_another_day_is_not_used(self):
        tags = {"Assets": [balance(999, "2025-09-30")]}
        assert "totalAssets" not in newest(tags, "balance_sheet")

    def test_newest_first_and_no_more_than_asked_for(self):
        years = [f"{y}-12-31" for y in range(2015, 2026)]
        facts = company(
            {
                "Revenues": [flow(1, y) for y in years],
                "NetIncomeLoss": [flow(1, y) for y in years],
            }
        )
        found = build_statements(facts, years=3)
        assert [r["date"] for r in found.income_statement] == years[:-4:-1]
        assert len(found.balance_sheet) == len(found.cash_flow) == 3

    @pytest.mark.parametrize("facts", [{}, {"facts": {}}, {"facts": {"us-gaap": {}}}])
    def test_a_company_without_annual_figures_is_empty(self, facts):
        found = build_statements(facts)
        assert found.income_statement == [] and found.missing == []


class TestRowsAreConsecutiveYears:
    """Growth is worked out by position, so a row must be a year before the last."""

    @staticmethod
    def years(*ends, revenue_ends=None):
        starts = {end: f"{int(end[:4]) - 1}{end[4:]}" for end in ends}
        return build_statements(
            company(
                {
                    "Revenues": [flow(100, e, starts[e]) for e in (revenue_ends or ends)],
                    "NetIncomeLoss": [flow(10, e, starts[e]) for e in ends],
                }
            )
        )

    def test_old_years_do_not_pass_for_the_newest(self):
        """Morgan Stanley's revenue under the tags then read stopped at 2014."""
        found = self.years("2025-12-31", "2014-12-31", revenue_ends=["2014-12-31"])
        assert found.income_statement == []

    def test_they_stop_at_a_missing_year(self):
        found = self.years("2025-12-31", "2024-12-31", "2022-12-31", "2021-12-31")
        assert [r["date"] for r in found.income_statement] == ["2025-12-31", "2024-12-31"]
        assert len(found.balance_sheet) == len(found.cash_flow) == 2

    def test_they_stop_where_the_year_end_changed(self):
        """KDP has a year to September 2017 and one to December 2017."""
        found = self.years("2018-12-31", "2017-12-31", "2017-09-30")
        assert [r["date"] for r in found.income_statement] == ["2018-12-31", "2017-12-31"]


class TestPerShareFigures:
    PER_SHARE = {"eps", "epsDiluted", "weightedAverageShsOut", "weightedAverageShsOutDil"}

    @staticmethod
    def rows(*years):
        """Income rows for (shares, EPS) pairs, newest first. None leaves shares out."""
        ends = [f"{2025 - i}-12-31" for i in range(len(years))]
        shares = [flow(n, e) for (n, _), e in zip(years, ends) if n]
        eps = [flow(x, e) for (_, x), e in zip(years, ends)]
        return build_statements(
            company(
                {
                    "Revenues": [flow(1000, e) for e in ends],
                    "NetIncomeLoss": [flow(100, e) for e in ends],
                    "EarningsPerShareBasic": ("USD/shares", eps),
                    "EarningsPerShareDiluted": ("USD/shares", eps),
                    "WeightedAverageNumberOfSharesOutstandingBasic": ("shares", shares),
                    "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", shares),
                }
            )
        ).income_statement

    def kept(self, *years):
        return [bool(self.PER_SHARE & set(row)) for row in self.rows(*years)]

    def test_years_before_a_split_lose_theirs(self):
        """ServiceNow split 5 for 1, and only its three newest years were restated."""
        rows = self.rows((100, 1.0), (101, 1.0), (102, 1.0), (20, 5.0), (20, 5.0))
        assert [self.PER_SHARE <= set(row) for row in rows] == [True, True, True, False, False]
        assert not any(self.PER_SHARE & set(row) for row in rows[3:])
        assert all(row["netIncome"] == 100 for row in rows)

    def test_a_five_for_four_split_and_a_reverse_split_count(self):
        assert self.kept((125, 0.8), (100, 1.0)) == [True, False]
        assert self.kept((10, 10.0), (100, 1.0)) == [True, False]

    def test_ordinary_changes_do_not_count_even_when_they_add_up(self):
        assert self.kept((140, 0.7), (120, 0.8), (105, 0.95), (100, 1.0)) == [True] * 4

    def test_an_older_year_without_a_share_count_cannot_be_compared(self):
        assert self.kept((100, 1.0), (None, 1.0), (100, 1.0)) == [True, False, True]
        # A split in the year without one still shows in the year before it.
        assert self.kept((100, 1.0), (None, 1.0), (20, 5.0)) == [True, False, False]

    @pytest.mark.parametrize("shares, eps", [(0.1, 1.0), (100, 100.0), (100_000, 1.0)])
    def test_figures_in_the_wrong_unit_are_dropped(self, shares, eps):
        assert self.kept((shares, eps)) == [False]

    def test_preferred_dividends_do_not_look_like_a_wrong_unit(self):
        assert self.kept((100, 0.5)) == [True]


class TestGrossProfit:
    def test_it_is_dropped_with_cost_when_they_do_not_add_up(self):
        row = newest({"CostOfRevenue": [flow(60)], "GrossProfit": [flow(43)]})
        assert "grossProfit" not in row and "costOfRevenue" not in row

    def test_a_small_difference_is_kept(self):
        row = newest({"CostOfRevenue": [flow(60)], "GrossProfit": [flow(41)]})
        assert (row["grossProfit"], row["costOfRevenue"]) == (41, 60)


@pytest.mark.parametrize(
    "total, contracts, expected",
    [
        (0, 4729, 4729),  # Flowserve, 2025
        (0, 0, 0),
        (0, None, 0),  # a company with nothing to sell yet
        (4619, 6510, 4619),  # Antero, 2021: hedging losses are in the total
    ],
)
def test_zero_revenue_is_used_only_when_nothing_contradicts_it(total, contracts, expected):
    tags = {"Revenues": [flow(total)], "NetIncomeLoss": [flow(10)]}
    if contracts is not None:
        tags["RevenueFromContractWithCustomerExcludingAssessedTax"] = [flow(contracts)]
    assert build_statements(company(tags)).income_statement[0]["revenue"] == expected


def test_zero_net_income_is_kept_beside_another_profit():
    """Before they were listed, none of some companies' profit was shareholders'."""
    row = newest({"NetIncomeLoss": [flow(0)], "ProfitLoss": [flow(124)]})
    assert row["netIncome"] == 0


class TestDepreciation:
    """Comparing with the filings themselves found these; other checks had not."""

    DEPLETION = "DepreciationDepletionAndAmortization"
    OPERATING = {"OperatingIncomeLoss": [flow(8331)]}

    def test_the_fullest_total_is_used(self):
        """Salesforce, 2026: the first tag covers its fixed assets only."""
        row = newest(
            {
                **self.OPERATING,
                self.DEPLETION: [flow(1200)],
                "DepreciationAndAmortization": [flow(3631)],
            }
        )
        assert row["depreciationAndAmortization"] == 3631
        assert row["ebitda"] == 8331 + 3631

    def test_it_is_chosen_for_each_year_separately(self):
        rows = build_statements(
            company(
                {
                    "Revenues": [flow(100), flow(90, PRIOR)],
                    "NetIncomeLoss": [flow(10), flow(9, PRIOR)],
                    self.DEPLETION: [flow(5), flow(8, PRIOR)],
                    "DepreciationAndAmortization": [flow(7), flow(6, PRIOR)],
                }
            )
        ).income_statement
        assert [row["depreciationAndAmortization"] for row in rows] == [7, 8]

    def test_a_total_smaller_than_its_parts_is_unknown(self):
        """Marsh, 2025: the total is depreciation alone."""
        row = newest(
            {
                **self.OPERATING,
                self.DEPLETION: [flow(361)],
                "Depreciation": [flow(361)],
                "AmortizationOfIntangibleAssets": [flow(549)],
            }
        )
        assert "depreciationAndAmortization" not in row and "ebitda" not in row

    @pytest.mark.parametrize("parts", [(60, 40), (60, 44), (30, 20)])
    def test_parts_up_to_the_total_or_slightly_over_are_fine(self, parts):
        row = newest(
            {
                self.DEPLETION: [flow(100)],
                "Depreciation": [flow(parts[0])],
                "AmortizationOfIntangibleAssets": [flow(parts[1])],
            }
        )
        assert row["depreciationAndAmortization"] == 100

    def test_parts_are_not_added_up_to_make_a_total(self):
        row = newest(
            {
                "Depreciation": [flow(60)],
                "AmortizationOfIntangibleAssets": [flow(40)],
            }
        )
        assert "depreciationAndAmortization" not in row


@pytest.mark.parametrize(
    "tag, field",
    [
        ("InterestExpenseNonoperating", "interestExpense"),  # LKQ
        ("CostOfRevenue", "costOfRevenue"),
        ("DepreciationAndAmortization", "depreciationAndAmortization"),
    ],
)
def test_a_negative_cost_is_unknown_and_zero_is_kept(tag, field):
    row = newest({tag: [flow(-5)]})
    assert field not in row and "grossProfit" not in row and "ebitda" not in row
    assert newest({tag: [flow(0)]})[field] == 0


def test_boeings_tags_for_interest_and_inventory():
    assert newest({"InterestAndDebtExpense": [flow(2)]})["interestExpense"] == 2
    tag = "InventoryNetOfAllowancesCustomerAdvancesAndProgressBillings"
    assert newest({tag: [balance(8)]}, "balance_sheet")["inventory"] == 8


def test_a_lenders_contract_revenue_is_not_its_total():
    """American Express: $41bn from contracts out of $72bn in 2025."""
    row = build_statements(
        company(
            {
                "NetIncomeLoss": [flow(10)],
                "RevenueFromContractWithCustomerExcludingAssessedTax": [flow(41)],
                "RevenuesNetOfInterestExpense": [flow(72)],
            }
        )
    ).income_statement[0]
    assert row["revenue"] == 72


class TestStandardAndCurrency:
    def test_the_standard_with_the_newest_year_is_used_in_its_currency(self):
        """Sony: US GAAP until 2021, IFRS since, and in yen."""
        old = company(
            {"Revenues": [flow(1, "2020-12-31")], "NetIncomeLoss": [flow(1, "2020-12-31")]}
        )
        new = company(
            {
                "Revenue": [flow(900, form="20-F")],
                "ProfitLoss": [flow(90, form="20-F")],
                "DilutedEarningsLossPerShare": ("JPY/shares", [flow(7, form="20-F")]),
            },
            unit="JPY",
            standard="ifrs-full",
        )
        found = build_statements({"facts": {**old["facts"], **new["facts"]}})
        assert (found.standard, found.currency) == ("ifrs-full", "JPY")
        row = found.income_statement[0]
        assert (row["revenue"], row["epsDiluted"], row["reportedCurrency"]) == (900, 7, "JPY")

    @pytest.mark.parametrize("order", [("EUR", "USD"), ("USD", "EUR")])
    def test_a_dollar_translation_of_one_year_is_not_mixed_in(self, order):
        """Some foreign companies also give their latest year in dollars."""

        def both(euros, euros_prior, dollars):
            units = {"EUR": [flow(euros), flow(euros_prior, PRIOR)], "USD": [flow(dollars)]}
            return {"units": {unit: units[unit] for unit in order}}

        found = build_statements(
            {
                "facts": {
                    "ifrs-full": {
                        "Revenue": both(100, 90, 117),
                        "ProfitLoss": both(10, 9, 12),
                    }
                }
            }
        )
        assert found.currency == "EUR"
        assert [r["revenue"] for r in found.income_statement] == [100, 90]


class TestDebt:
    """Each piece is counted once. The parts overlap in different ways."""

    @pytest.mark.parametrize(
        ("parts", "total"),
        [
            # Apple: the long-term total and its two parts, plus commercial paper.
            (dict(long_noncurrent=68, long_current=10, long_all=78, commercial_paper=2), 80),
            (dict(long_noncurrent=68, all_current=12, long_current=10, commercial_paper=2), 80),
            (dict(long_noncurrent=68), 68),
            (dict(long_all=78), 78),
            (dict(long_all=78, short_borrowings=2), 80),
            # Adobe, 2024. LongTermDebt might include the part due within a
            # year (Apple's does) or not (Adobe's does not).
            (dict(long_all=4129, all_current=1499, long_current=1500), None),
            (dict(long_all=78, all_current=12), None),
            (dict(long_all=78, long_current=10), None),
            # Too small for that to matter.
            (dict(long_all=78, long_current=1), 78),
            # Commercial paper is part of short-term borrowings.
            (dict(long_noncurrent=68, short_borrowings=5, commercial_paper=2), 73),
            (dict(long_noncurrent=0, all_current=0), 0),
            # The long-term part is unknown, which is not the same as none.
            (dict(commercial_paper=2), None),
            (dict(all_current=12), None),
            ({}, None),
        ],
    )
    def test_total(self, parts, total):
        assert _total_debt(parts) == total

    def test_it_reaches_the_balance_sheet(self):
        tags = {"LongTermDebt": [balance(78)], "CommercialPaper": [balance(2)]}
        assert newest(tags, "balance_sheet")["totalDebt"] == 80

    def test_notes_payable_are_long_term_debt(self):
        tags = {"LongTermNotesPayable": [balance(72)], "DebtCurrent": [balance(4)]}
        assert newest(tags, "balance_sheet")["totalDebt"] == 76

    @pytest.mark.parametrize(
        "elsewhere",
        [
            "DebtLongtermAndShorttermCombinedAmount",
            "DebtInstrumentCarryingAmount",
            "SeniorNotes",
            "DebtCurrent",
        ],
    )
    @pytest.mark.parametrize("reported", [0, 10])
    def test_a_total_contradicted_by_a_larger_figure_is_unknown(self, elsewhere, reported):
        """Oracle's 2022 LongTermDebt was reported as 0, with $75.9bn owed."""
        tags = {"LongTermDebt": [balance(reported)], elsewhere: [balance(76)]}
        assert "totalDebt" not in newest(tags, "balance_sheet")

    def test_oracle_2022(self):
        sheet = newest(
            {
                "LongTermDebt": [balance(0)],
                "LongTermNotesPayable": [balance(72_110)],
                "DebtCurrent": [balance(3_749)],
                "DebtInstrumentCarryingAmount": [balance(76_166)],
                "DebtLongtermAndShorttermCombinedAmount": [balance(75_859)],
            },
            "balance_sheet",
        )
        assert sheet["totalDebt"] == 75_859

    @pytest.mark.parametrize(
        "others, total",
        [
            # Sony, 2025, in billions of yen: the short-term part is not in the total.
            (
                {
                    "LongtermBorrowings": 2067,
                    "CurrentPortionOfLongtermBorrowings": 287,
                    "ShorttermBorrowings": 1844,
                },
                None,
            ),
            # Without it, the parts add up to the total.
            ({"LongtermBorrowings": 2067, "CurrentPortionOfLongtermBorrowings": 287}, 2354),
            ({"BondsIssued": 4000}, None),
            ({"BondsIssued": 664}, 2354),
            ({}, 2354),
        ],
    )
    def test_ifrs_borrowings_are_checked_too(self, others, total):
        sheet = build_statements(
            company(
                {
                    "Revenue": [flow(100)],
                    "ProfitLoss": [flow(10)],
                    "Borrowings": [balance(2354)],
                    **{tag: [balance(value)] for tag, value in others.items()},
                },
                unit="JPY",
                standard="ifrs-full",
            )
        ).balance_sheet[0]
        assert sheet.get("totalDebt") == total

    def test_a_zero_that_nothing_contradicts_is_kept(self):
        tags = {
            "LongTermDebtNoncurrent": [balance(0)],
            "DebtInstrumentCarryingAmount": [balance(0)],
        }
        assert newest(tags, "balance_sheet")["totalDebt"] == 0

    def test_small_differences_and_other_dates_do_not_count(self):
        tags = {
            "LongTermDebt": [balance(100)],
            "DebtInstrumentCarryingAmount": [balance(104), balance(900, PRIOR)],
        }
        assert newest(tags, "balance_sheet")["totalDebt"] == 100
