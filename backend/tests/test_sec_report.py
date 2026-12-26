"""
The report from SEC filings. It is copied between users, so it must hold no
price and no call, and a missing figure must never look like 0.
"""

import inspect
import json
import re

import pytest

from app import crud, schemas
from app.agents import rating, sec_report
from app.core.sec_statements import Statements, build_statements
from tests.test_chart_data_schema import _assert_preserved
from tests.sec_samples import reportable as valued
from tests.test_rating import M, TODAY
from tests.test_sec_statements import BASE, company


def build(found=None, ticker="AAPL"):
    return sec_report.build(ticker, found or valued(), TODAY)


def section(content: str, heading: str) -> str:
    return content.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]


class TestContent:
    def test_it_names_its_source_year_and_currency(self):
        content = build().content
        assert "SEC EDGAR, 10\\-K for the year ended 2025-12-31, in USD" in content
        assert f"made on:** {TODAY.isoformat()}" in content
        assert "not financial advice" in content

    def test_it_uses_the_same_rating_and_value_as_the_ratings_page(self):
        found = valued()
        report = build(found)
        business = rating.rate_business(found, TODAY)
        value = rating.estimate_value(found, TODAY)
        shown = section(report.content, "Business Rating")
        assert business.label.capitalize() in shown and f"{business.score:.2f}" in shown
        assert all(driver in shown for driver in business.drivers)
        assert f"USD {value.low:,.2f} to USD {value.high:,.2f}" in report.content
        assert report.chart_data["sec"]["business"]["score"] == business.score
        assert report.chart_data["sec"]["estimated_value"]["central"] == value.central

    def test_the_weights_shown_are_the_ones_used(self):
        shown = section(build().content, "Business Rating")
        for name, weight in rating.BUSINESS_WEIGHTS.items():
            assert f"| {rating.BUSINESS_LABELS[name]} | {weight:.0%} |" in shown

    def test_a_company_that_cannot_be_rated_still_gets_its_figures(self):
        found = valued(totalCurrentAssets=None, totalCurrentLiabilities=None)
        report = build(found)
        assert rating.FINANCIAL in section(report.content, "Business Rating")
        assert rating.FINANCIAL in section(report.content, "Summary")
        assert "USD 1.00B" in section(report.content, "Past Years")
        assert report.chart_data["sec"]["business"]["label"] is None

    def test_no_statements_is_not_a_report(self):
        with pytest.raises(ValueError):
            sec_report.build("AAPL", Statements(), TODAY)

    def test_past_years_are_newest_first_in_the_text_and_oldest_first_for_the_chart(self):
        report = build()
        shown = re.findall(r"^\| (\d{4}-\d\d-\d\d) ", section(report.content, "Past Years"), re.M)
        assert shown == ["2025-12-31", "2024-12-31", "2023-12-31"]
        assert shown == ["2025-12-31", "2024-12-31", "2023-12-31"]
        assert [y["year_end"] for y in report.chart_data["sec"]["years"]] == shown[::-1]


class TestTheYearBefore:
    def test_each_measure_is_shown_for_the_year_before_too(self):
        found = valued()
        found.income_statement[1]["netIncome"] = 80 * M
        found.income_statement[1]["operatingIncome"] = 120 * M
        report = build(found)
        profitability = section(report.content, "Profitability")
        assert "| Measure | Year ended 2025-12-31 | Year ended 2024-12-31 |" in profitability
        # 120 of 900, and 80 of 900.
        assert "| Operating margin | 15.0% | 13.3% |" in profitability
        assert "| Net margin | 10.0% | 8.9% |" in profitability

    def test_it_is_worked_out_from_that_year_only(self):
        found = valued()
        older = Statements(
            income_statement=found.income_statement[1:],
            balance_sheet=found.balance_sheet[1:],
            cash_flow=found.cash_flow[1:],
        )
        expected = rating.measure(older)["leverage"]["de_ratio"]
        shown = expected and f"{expected:.2f}"
        row = re.search(r"^\| Debt to equity \| [^|]+ \| ([^|]+) \|$", build(found).content, re.M)
        assert row.group(1).strip() == (shown or "Not available")

    def test_with_one_year_there_is_no_year_before(self):
        found = valued()
        for rows in (found.income_statement, found.balance_sheet, found.cash_flow):
            del rows[1:]
        content = build(found).content
        assert "| Measure | Newest year |" in content
        assert "Year ended" not in section(content, "Profitability")


class TestMargins:
    def test_each_year_has_its_own_margins(self):
        found = valued()
        found.income_statement[1]["netIncome"] = 81 * M
        found.income_statement[1]["operatingIncome"] = 117 * M
        margins = section(build(found).content, "Margins")
        assert "| Year ended | Operating margin | Net margin | Free cash flow margin |" in margins
        assert "| 2025-12-31 | 15.0% | 10.0% | 10.0% |" in margins
        # 117, 81 and 90 of 900.
        assert "| 2024-12-31 | 13.0% | 9.0% | 10.0% |" in margins

    def test_without_revenue_above_zero_there_is_no_margin(self):
        found = valued()
        found.income_statement[1]["revenue"] = 0
        row = re.search(r"^\| 2024-12-31 \|.*$", section(build(found).content, "Margins"), re.M)
        assert row.group(0) == "| 2024-12-31 | Not available | Not available | Not available |"

    def test_with_one_year_there_is_no_such_section(self):
        found = valued()
        for rows in (found.income_statement, found.balance_sheet, found.cash_flow):
            del rows[1:]
        assert "## Margins" not in build(found).content


class TestWhatChanged:
    def test_it_lists_measures_that_moved(self):
        found = valued()
        found.income_statement[1]["netIncome"] = 80 * M
        found.income_statement[1]["operatingIncome"] = 120 * M
        changed = section(build(found).content, "What Changed")
        assert "- Operating margin rose from 13.3% to 15.0%." in changed
        assert "- Net margin rose from 8.9% to 10.0%." in changed

    def test_a_small_change_is_left_out(self):
        found = valued()
        found.income_statement[1]["netIncome"] = 95 * M
        found.income_statement[1]["operatingIncome"] = 140 * M
        changed = section(build(found).content, "What Changed")
        # 15.6% to 15.0%, and 10.6% to 10.0%: under a point each.
        assert "margin" not in changed
        assert "none moved by much" in changed

    def test_without_figures_for_both_years_it_says_so(self):
        changed = section(build().content, "What Changed")
        assert changed.strip() == (
            "No measure could be compared: the figures needed were not found for both years."
        )

    def test_with_one_year_there_is_no_such_section(self):
        found = valued()
        for rows in (found.income_statement, found.balance_sheet, found.cash_flow):
            del rows[1:]
        assert "## What Changed" not in build(found).content


class TestWorthChecking:
    def test_it_names_a_loss_and_negative_free_cash_flow(self):
        checks = section(
            build(valued(netIncome=-250 * M, freeCashFlow=-40 * M)).content, "Worth Checking"
        )
        assert "- It made a loss: net income was -USD 250.00M." in checks
        assert "- Free cash flow was negative: -USD 40.00M." in checks
        assert "not a verdict" in checks

    def test_heavy_debt_and_thin_cover(self):
        checks = section(
            build(valued(totalDebt=2_000 * M, interestExpense=100 * M)).content, "Worth Checking"
        )
        assert "Debt was over twice equity" in checks
        assert "covered interest only 1.50x" in checks

    def test_the_charts_get_the_same_findings_as_the_text(self):
        report = build(valued(netIncome=-250 * M, freeCashFlow=-40 * M))
        found = report.chart_data["sec"]["checks"]
        assert found[:2] == [
            "It made a loss: net income was -USD 250.00M.",
            "Free cash flow was negative: -USD 40.00M.",
        ]
        listed = re.findall(r"^- (.+)$", section(report.content, "Worth Checking"), re.M)
        assert listed == found
        assert schemas.ChartData(**report.chart_data).sec.checks == found
        assert build().chart_data["sec"]["checks"] == []

    def test_a_report_from_before_has_no_findings_rather_than_none_found(self):
        stored = build().chart_data
        del stored["sec"]["checks"]
        assert schemas.ChartData(**stored).sec.checks is None

    def test_when_nothing_is_found_it_says_what_was_checked(self):
        checks = section(build().content, "Worth Checking")
        assert checks.strip().startswith("Nothing that these checks look for was found")
        assert sec_report.CHECKS in checks

    def test_it_never_holds_a_call(self):
        checks = section(build(valued(netIncome=-250 * M)).content, "Worth Checking").lower()
        for word in ("buy", "sell", "hold"):
            assert not re.search(rf"\b{word}\b", checks)


class TestMissingFigures:
    def test_they_are_not_available_and_never_zero(self):
        found = valued(operatingIncome=None, totalDebt=None, freeCashFlow=None)
        report = build(found)
        newest = section(report.content, "Past Years").splitlines()[-1 - 2]
        assert "Not available" in newest
        assert "| Debt to equity | Not available |" in report.content
        year = report.chart_data["sec"]["years"][-1]
        assert (year["operating_income"], year["free_cash_flow"]) == (None, None)
        bars = {bar["name"]: bar["value"] for bar in report.chart_data["profitability"]}
        assert bars["Operating margin"] is None

    def test_a_reported_zero_is_shown_as_zero(self):
        report = build(valued(totalDebt=0))
        assert "| Debt to equity | 0.00 |" in report.content

    def test_a_loss_keeps_its_sign(self):
        report = build(valued(netIncome=-250 * M))
        assert "-USD 250.00M" in section(report.content, "Past Years")


class TestOtherCurrencies:
    def test_amounts_are_never_shown_as_dollars(self):
        report = build(valued(currency="JPY"))
        assert "JPY 1.00B" in report.content
        assert "$" not in report.content and "USD" not in report.content


class TestPrivacy:
    def test_it_cannot_be_given_a_price(self):
        assert list(inspect.signature(sec_report.build).parameters) == [
            "ticker",
            "statements",
            "today",
            "begin",
        ]

    def test_it_holds_no_price_and_no_call(self):
        report = build()
        keys = set()

        def collect(value):
            if isinstance(value, dict):
                keys.update(value)
                for item in value.values():
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)

        collect(report.chart_data)
        assert not {key for key in keys if "price" in key or "call" in key}
        assert "no buy, hold or sell call" in report.content
        values = json.dumps(report.chart_data).lower()
        for phrase in ("strong buy", "strong sell", '"buy"', '"hold"', '"sell"'):
            assert phrase not in values

    def test_it_says_where_to_get_a_call(self):
        assert "[Ratings page](/rating/BRK-B)" in build(ticker="BRK-B").content

    @pytest.mark.parametrize(
        "changes",
        [
            {"currency": "JPY"},
            {"form": "20-F"},
            {"end": "2014-12-31"},
            {"totalCurrentAssets": None, "totalCurrentLiabilities": None},
        ],
    )
    def test_it_does_not_ask_for_a_price_that_would_be_refused(self, changes):
        found = valued(**changes)
        reason = rating.rate_price(found, None, TODAY).reason
        assert reason != rating.NO_PRICE
        shown = section(build(found).content, "Summary")
        assert "Ratings page" not in shown
        assert f"This company cannot have one. {reason}" in shown


class TestTheCompanysName:
    def test_it_comes_from_the_sec(self):
        found = build_statements({**company(BASE), "entityName": " Apple Inc. "})
        assert found.name == "Apple Inc."

    @pytest.mark.parametrize("name", [None, "", "  ", 5, ["x"]])
    def test_without_a_usable_one_the_ticker_is_used(self, name):
        found = build_statements({**company(BASE), "entityName": name})
        assert found.name is None
        found = valued()
        found.name = None
        report = build(found)
        assert report.content.startswith("# AAPL (AAPL)")
        assert report.chart_data["company_name"] == "AAPL"

    @pytest.mark.parametrize(
        "name",
        [
            "[click](https://example.com)",
            "![x](https://example.com/a.png)",
            "<https://example.com>",
            "https://example.com",
            "www.example.com",
            "A\n\n# A heading",
            "A | B",
            "**bold**",
            "<script>alert(1)</script>",
            "a@example.com",
            "x" * 500,
        ],
    )
    def test_it_cannot_add_anything_to_the_report(self, name):
        found = valued()
        found.name = name
        content = build(found).content
        title, rest = content.split("\n", 1)
        usual = valued()
        usual.name = "A"
        assert rest == build(usual).content.split("\n", 1)[1]
        # Every character that Markdown could act on has a backslash before it.
        shown = title.removeprefix("# ").removesuffix(" (AAPL)")
        assert not re.search(r"(?<!\\)[`*_\[\]()<>#!|~:@/]", shown)
        assert len(shown) <= 240


class TestStorage:
    def test_the_schema_keeps_everything(self):
        chart_data = build().chart_data
        kept = schemas.ChartData.model_validate(chart_data).model_dump(mode="json")
        _assert_preserved(json.loads(json.dumps(chart_data)), kept)

    def test_an_unrated_company_can_be_stored_too(self):
        chart_data = build(valued(end="2014-12-31")).chart_data
        kept = schemas.ChartData.model_validate(chart_data)
        assert kept.sec.business.label is None and kept.sec.estimated_value.central is None

    def test_it_can_be_saved_and_read_back(self, client, auth_headers, db):
        user = crud.get_user_by_email(db, email="test@example.com")
        job = crud.create_analysis_job(
            db, job=schemas.AnalysisJobCreate(ticker="AAPL"), user_id=user.id
        )
        made = build()
        saved = crud.create_report(
            db, content=made.content, job_id=job.id, chart_data=made.chart_data
        )
        body = client.get(f"/api/v1/reports/{saved.id}", headers=auth_headers).json()
        assert body["content"] == made.content
        assert body["chart_data"]["sec"]["year_end"] == "2025-12-31"
        assert len(body["chart_data"]["sec"]["years"]) == 3

    def test_an_older_report_has_no_sec_part(self):
        assert schemas.ChartData.model_validate({"ticker": "AAPL"}).sec is None
