"""
The business and price ratings, and the table that turns them into a call.
"""

from copy import deepcopy
from datetime import date

import pytest

from app.agents import rating
from app.agents.rating import Rating, call, rate_business, rate_price
from app.core.sec_statements import Statements, build_statements

TODAY = date(2026, 6, 1)
M = 1_000_000


def statements(currency="USD", form="10-K", end="2025-12-31", **changes) -> Statements:
    """A sound company earning $10 a share. None in `changes` removes a figure."""
    rows = {
        "income_statement": [
            {
                "revenue": 1000 * M,
                "netIncome": 100 * M,
                "operatingIncome": 150 * M,
                "ebitda": 200 * M,
                "interestExpense": 10 * M,
                "incomeBeforeTax": 130 * M,
                "incomeTaxExpense": 30 * M,
                "eps": 10.0,
                "epsDiluted": 10.0,
                "weightedAverageShsOut": 10 * M,
                "weightedAverageShsOutDil": 10 * M,
            },
            {"revenue": 900 * M, "netIncome": 90 * M, "eps": 9.0},
        ],
        "balance_sheet": [
            {
                "totalDebt": 200 * M,
                "cashAndCashEquivalents": 200 * M,
                "totalStockholdersEquity": 500 * M,
                "totalAssets": 1200 * M,
                "totalCurrentAssets": 600 * M,
                "totalCurrentLiabilities": 300 * M,
            },
            {},
        ],
        "cash_flow": [{"freeCashFlow": 100 * M, "operatingCashFlow": 120 * M}, {}],
    }
    for name, value in changes.items():
        for part in rows.values():
            if name in part[0]:
                part[0][name] = value
                if value is None:
                    del part[0][name]
    for part in rows.values():
        part[0]["date"] = end
    return Statements(**deepcopy(rows), currency=currency, standard="us-gaap", form=form)


def test_the_approved_table():
    expected = {
        ("strong", "cheap"): "strong buy",
        ("strong", "fair"): "buy",
        ("strong", "expensive"): "hold",
        ("average", "cheap"): "buy",
        ("average", "fair"): "hold",
        ("average", "expensive"): "sell",
        ("weak", "cheap"): "hold",
        ("weak", "fair"): "sell",
        ("weak", "expensive"): "strong sell",
    }
    assert {(b, p): call(Rating(label=b), Rating(label=p)) for b, p in expected} == expected


@pytest.mark.parametrize("business, price", [(None, "cheap"), ("strong", None), (None, None)])
def test_no_call_without_both_ratings(business, price):
    assert call(Rating(label=business), Rating(label=price)) is None


def test_the_approved_weights_and_cut_offs():
    assert rating.BUSINESS_WEIGHTS == {
        "quality": 0.40,
        "growth": 0.30,
        "financial_health": 0.30,
    }
    assert rating.PRICE_WEIGHTS == {"pe_ratio": 0.40, "fcf_yield": 0.35, "ev_ebitda": 0.25}
    assert (rating.STRONG, rating.WEAK) == (0.60, 0.20)
    assert (rating.CHEAP, rating.EXPENSIVE) == (0.25, -0.25)


class TestLabels:
    @pytest.mark.parametrize(
        "score, label",
        [
            (0.60, "strong"),
            (0.599, "average"),
            (0.20, "average"),
            (0.199, "weak"),
        ],
    )
    def test_business(self, monkeypatch, score, label):
        monkeypatch.setattr(rating, "_weigh", lambda *args: score)
        assert rate_business(statements(), TODAY).label == label

    @pytest.mark.parametrize(
        "score, label",
        [
            (0.25, "cheap"),
            (0.249, "fair"),
            (-0.249, "fair"),
            (-0.25, "expensive"),
        ],
    )
    def test_price(self, monkeypatch, score, label):
        monkeypatch.setattr(rating, "_weigh", lambda *args: score)
        assert rate_price(statements(), 100, TODAY).label == label


class TestBusiness:
    def test_it_is_the_weighted_parts(self):
        found = rate_business(statements(), TODAY)
        assert found.score == pytest.approx(
            sum(found.parts[name] * w for name, w in rating.BUSINESS_WEIGHTS.items())
        )
        assert found.reason is None and found.drivers

    def test_health_needs_two_measures(self):
        """Unknown debt leaves only the current ratio, which can look perfect."""
        one = rate_business(statements(totalDebt=None, interestExpense=None), TODAY)
        two = rate_business(statements(totalDebt=None), TODAY)
        assert one.parts["financial_health"] is None
        assert two.parts["financial_health"] is not None
        assert one.label is not None  # quality and growth are enough
        assert not any("current ratio" in driver for driver in one.drivers)

    def test_one_part_is_not_enough(self):
        found = statements(totalDebt=None, interestExpense=None)
        for rows in (found.income_statement, found.balance_sheet, found.cash_flow):
            del rows[1:]  # no growth either
        result = rate_business(found, TODAY)
        assert (result.label, result.reason) == (None, rating.TOO_LITTLE)
        assert result.parts["quality"] is not None


class TestPrice:
    def test_the_ratios_use_the_price_typed_in(self):
        found = rate_price(statements(), 100, TODAY)
        # Ten times earnings, a 10% free cash flow yield, and EV of $1bn / $200m.
        assert found.drivers == [
            "P/E of 10.0",
            "free cash flow yield of 10.0% (newest year only)",
            "EV/EBITDA of 5.0",
        ]
        assert (found.score, found.label) == (1.0, "cheap")

    @staticmethod
    def with_years(*years):
        """Statements with these (free cash flow, revenue) pairs, newest first."""
        found = statements()
        found.cash_flow[:] = [{} if fcf is None else {"freeCashFlow": fcf * M} for fcf, _ in years]
        found.income_statement[1:] = [{} for _ in years[1:]]
        for row, (_, revenue) in zip(found.income_statement, years):
            row["revenue"] = revenue * M
        return found

    @pytest.mark.parametrize(
        "years, expected",
        [
            # The middle margin (10%) of three, times the newest revenue.
            ([(-20, 1000), (50, 500), (80, 400)], (100 * M, True)),
            # A fall counts once it has lasted two years, whatever came before.
            ([(-20, 1000), (-10, 1000), (200, 1000), (200, 1000), (200, 1000)], (-10 * M, True)),
            # Older years are not used.
            ([(50, 1000), (60, 1000), (70, 1000), (900, 1000), (900, 1000)], (60 * M, True)),
            # Too few years in a row: the newest one alone.
            ([(-20, 1000), (50, 500)], (-20 * M, False)),
            ([(-20, 1000), (None, 500), (80, 400), (80, 400)], (-20 * M, False)),
            ([(-20, 1000), (50, 0), (80, 400)], (-20 * M, False)),
            # Never an older year in place of a missing newest one.
            ([(None, 1000), (50, 500), (80, 400), (80, 400)], (None, False)),
        ],
    )
    def test_the_cash_flow_of_a_typical_year(self, years, expected):
        value, typical = rating._typical_fcf(self.with_years(*years))
        assert (value, typical) == (pytest.approx(expected[0]), expected[1])

    def test_the_yield_uses_a_typical_year(self):
        found = rate_price(self.with_years((-20, 1000), (50, 500), (80, 400)), 100, TODAY)
        assert "free cash flow yield of 10.0% (typical of 3 years)" in found.drivers
        assert found.parts["fcf_yield"] == 1.0

    def test_a_higher_price_never_looks_cheaper(self):
        scores = [rate_price(statements(), p, TODAY).score for p in range(50, 1000, 50)]
        assert scores == sorted(scores, reverse=True)
        assert rate_price(statements(), 1000, TODAY).label == "expensive"

    def test_a_loss_is_not_a_low_price(self):
        found = rate_price(statements(eps=-1.0), 100, TODAY)
        assert found.parts["pe_ratio"] == -1.0
        assert "negative earnings" in found.drivers

    def test_a_negative_ev_ebitda_is_not_counted(self):
        assert rate_price(statements(ebitda=-5 * M), 100, TODAY).parts["ev_ebitda"] is None

    def test_one_ratio_is_not_enough(self):
        found = rate_price(statements(freeCashFlow=None, totalDebt=None), 100, TODAY)
        assert (found.label, found.reason) == (None, rating.TOO_LITTLE)

    @pytest.mark.parametrize("price", [None, 0, -5])
    def test_no_price(self, price):
        found = rate_price(statements(), price, TODAY)
        assert (found.label, found.reason) == (None, rating.NO_PRICE)

    def test_another_currency_is_never_compared_with_the_price(self):
        found = rate_price(statements(currency="JPY"), 100, TODAY)
        assert found.label is None and "JPY" in found.reason and not found.parts
        assert rate_business(statements(currency="JPY"), TODAY).label is not None

    def test_a_us_listed_share_may_not_be_one_ordinary_share(self):
        for form in ("20-F", "20-F/A"):
            assert rate_price(statements(form=form), 100, TODAY).reason == rating.DEPOSITARY
        assert rate_price(statements(form="40-F"), 100, TODAY).label is not None


class TestWhatCannotBeRated:
    @staticmethod
    def reasons(found):
        business, price = rate_business(found, TODAY), rate_price(found, 100, TODAY)
        assert business.label is None and price.label is None
        assert business.reason == price.reason
        return business.reason

    @pytest.mark.parametrize("found", [None, Statements()])
    def test_no_statements(self, found):
        assert self.reasons(found) == rating.NO_STATEMENTS

    def test_old_statements(self):
        assert "2014-12-31" in self.reasons(statements(end="2014-12-31"))
        # 550 days before TODAY is 2024-11-28.
        assert "2024-11-27" in self.reasons(statements(end="2024-11-27"))
        assert rate_business(statements(end="2024-11-28"), TODAY).label is not None

    def test_banks_and_lenders(self):
        """The five in a sample of 39 had neither figure. Ferrari lacked only one."""
        found = statements(totalCurrentAssets=None, totalCurrentLiabilities=None)
        assert self.reasons(found) == rating.FINANCIAL
        ferrari = statements(totalCurrentLiabilities=None)
        assert rate_business(ferrari, TODAY).label is not None


@pytest.mark.parametrize(
    "forms, expected",
    [
        (["10-K"], "10-K"),
        (["20-F"], "20-F"),
        (["10-K", "20-F"], "20-F"),
        (["20-F", "10-K"], "10-K"),
    ],
)
def test_statements_say_which_form_last_reported_the_newest_year(forms, expected):
    def facts(value):
        return {
            "units": {
                "USD": [
                    {
                        "start": "2025-01-01",
                        "end": "2025-12-31",
                        "val": value,
                        "filed": f"2026-0{2 + i}-01",
                        "form": form,
                    }
                    for i, form in enumerate(forms)
                ]
            }
        }

    built = build_statements(
        {"facts": {"us-gaap": {"Revenues": facts(100), "NetIncomeLoss": facts(10)}}}
    )
    assert built.form == expected


def _with_profits(now: float, before: float) -> Statements:
    """Revenue up a third, with these profits."""
    s = statements()
    for row, value, revenue in zip(s.income_statement, (now, before), (1200 * M, 900 * M)):
        row.update(netIncome=value, eps=value / (10 * M), revenue=revenue)
    return s


def test_losses_every_year_do_not_score_as_the_best_growth():
    """With no growth rate from a loss, only revenue would have been left to score."""
    part = rate_business(_with_profits(-110 * M, -100 * M), TODAY)
    assert part.parts["growth"] == pytest.approx(0.45 - 0.55)
    assert "a net loss two years running" in part.drivers


def test_one_year_with_a_loss_has_no_growth_score():
    s = _with_profits(-110 * M, -100 * M)
    for rows in (s.income_statement, s.balance_sheet, s.cash_flow):
        del rows[1:]
    assert rate_business(s, TODAY).parts["growth"] is None


def test_a_profit_after_a_loss_is_scored_on_revenue_alone():
    part = rate_business(_with_profits(20 * M, -100 * M), TODAY)
    assert part.parts["growth"] == 1.0
    assert not any("net income growth" in driver for driver in part.drivers)
