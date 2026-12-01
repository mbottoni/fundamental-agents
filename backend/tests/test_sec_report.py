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
from tests import test_ratings_api
from tests.test_rating import M, TODAY
from tests.test_sec_statements import BASE, company


def valued(**changes) -> Statements:
    """Three years, each with its date, as real statements always have."""
    found = test_ratings_api.valued(**changes)
    for position, row in enumerate(found.income_statement):
        row["date"] = f"{int(found.income_statement[0]['date'][:4]) - position}-12-31"
    return found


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
            "ticker", "statements", "today",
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


    @pytest.mark.parametrize("changes", [
        {"currency": "JPY"}, {"form": "20-F"}, {"end": "2014-12-31"},
        {"totalCurrentAssets": None, "totalCurrentLiabilities": None},
    ])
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

    @pytest.mark.parametrize("name", [
        "[click](https://example.com)", "![x](https://example.com/a.png)",
        "<https://example.com>", "https://example.com", "www.example.com",
        "A\n\n# A heading", "A | B", "**bold**", "<script>alert(1)</script>",
        "a@example.com", "x" * 500,
    ])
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
