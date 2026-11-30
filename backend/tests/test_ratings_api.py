"""
The rating endpoints: the same business rating for everyone, and a price and
call that only the user who entered the price can see.
"""

import json
from datetime import date, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app import crud, models
from app.agents import rating
from app.api.v1 import endpoints_ratings
from app.core import sec
from tests.test_rating import M, statements
from tests.test_shared_reuse import _completed_analysis, _register

TODAY = date(2026, 6, 1)
PRIVATE = ("entered", "call", "price_rating", "price_position")


def valued(**changes):
    """Statements with enough years for an estimated value."""
    found = statements(**changes)
    for rows, row in (
        (found.income_statement, {"revenue": 900 * M, "interestExpense": 10 * M}),
        (found.cash_flow, {"freeCashFlow": 90 * M}),
    ):
        rows[1:] = [dict(row), dict(row)]
    return found


@pytest.fixture(autouse=True)
def filings(monkeypatch):
    """What the SEC has: statements, None, or an exception to raise."""
    found = {"AAPL": valued(), "BRK-B": statements()}

    def get(ticker):
        answer = found.get(ticker)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(sec.client, "statements", get)
    monkeypatch.setattr(endpoints_ratings, "_today", lambda: TODAY)
    return found


@pytest.fixture
def other_headers(client):
    return _register(client, "other@example.com")


def save(client, headers, price=100, priced_on=TODAY, ticker="AAPL"):
    return client.put(
        f"/api/v1/ratings/{ticker}/price",
        json={"price": price, "priced_on": str(priced_on)}, headers=headers,
    )


def get(client, headers, ticker="AAPL"):
    response = client.get(f"/api/v1/ratings/{ticker}", headers=headers)
    assert response.status_code == 200
    return response.json()


class TestRating:
    def test_without_a_price_there_is_a_business_rating_and_no_call(self, client, auth_headers):
        body = get(client, auth_headers)
        assert body["source"] == "SEC EDGAR"
        assert (body["year_end"], body["currency"], body["form"]) == ("2025-12-31", "USD", "10-K")
        expected = rating.rate_business(valued(), TODAY)
        assert body["business"]["label"] == expected.label is not None
        assert body["business"]["score"] == expected.score
        assert body["business"]["parts"] == expected.parts
        assert body["accepts_price"] is True
        assert (body["call"], body["entered"]) == (None, None)
        assert body["price_rating"]["reason"] == rating.NO_PRICE

    def test_a_price_gives_a_call_that_is_kept(self, client, auth_headers):
        saved = save(client, auth_headers)
        assert saved.status_code == 200
        body = saved.json()
        assert body["price_rating"]["label"] == "cheap"
        assert body["call"] == rating.CALLS[body["business"]["label"]]["cheap"]
        assert body["entered"] == {
            "price": 100, "priced_on": str(TODAY), "call": body["call"],
            "year_end": "2025-12-31",
        }
        assert get(client, auth_headers) == body

    def test_the_saved_call_stays_when_newer_statements_change_the_current_one(
        self, client, auth_headers, filings
    ):
        before = save(client, auth_headers).json()["call"]
        filings["AAPL"] = statements(eps=1.0, freeCashFlow=1, ebitda=1)
        body = get(client, auth_headers)
        assert body["entered"]["call"] == before
        assert body["call"] not in (None, before)

    def test_nothing_is_found(self, client, auth_headers):
        body = get(client, auth_headers, "NOPE")
        assert body["business"]["reason"] == rating.NO_STATEMENTS
        assert (body["accepts_price"], body["year_end"]) == (False, None)

    @pytest.mark.parametrize("problem", [sec.SecNotConfigured("x"), sec.SecUnavailable("x")])
    def test_a_failure_is_not_reported_as_no_filings(
        self, client, auth_headers, filings, problem
    ):
        filings["AAPL"] = problem
        assert client.get("/api/v1/ratings/AAPL", headers=auth_headers).status_code == 503
        assert save(client, auth_headers).status_code == 503

    @pytest.mark.parametrize("ticker", ["TOOLONGTICKER", "A%20B", "A$"])
    def test_what_cannot_be_a_ticker_is_refused(self, client, auth_headers, ticker):
        response = client.get(f"/api/v1/ratings/{ticker}", headers=auth_headers)
        assert response.status_code == 422
        assert response.json()["detail"] == "That is not a valid ticker symbol."


class TestEstimatedValue:
    def test_it_is_a_range_that_does_not_change_the_call(
        self, client, auth_headers, monkeypatch
    ):
        body = save(client, auth_headers).json()
        value = body["estimated_value"]
        assert 0 < value["low"] < value["central"] < value["high"]
        monkeypatch.setattr(
            rating, "estimate_value", lambda *args: rating.EstimatedValue(1, 2, 3)
        )
        changed = get(client, auth_headers)
        assert changed["estimated_value"]["high"] == 3
        for name in ("call", "business", "price_rating"):
            assert changed[name] == body[name]

    def test_the_ends_are_10_and_8_percent(self):
        raw = {"profile": {}, "financials": {
            name: getattr(valued(), name)
            for name in ("income_statement", "balance_sheet", "cash_flow")
        }}
        low, central, high = (
            rating.ValuationAgent(discount_rate=rate).run(raw) for rate in (0.10, 0.09, 0.08)
        )
        assert [r["wacc"] for r in (low, central, high)] == [0.10, 0.09, 0.08]
        found = rating.estimate_value(valued(), TODAY)
        assert (found.low, found.central, found.high) == tuple(
            r["dcf_intrinsic_value_per_share"] for r in (low, central, high)
        )

    def test_one_end_missing_means_no_range(self):
        """At 10% the debt is more than the business is worth, but not at 8%."""
        for debt in range(1000, 3000, 10):
            values = [
                rating.ValuationAgent(discount_rate=rate).run({"profile": {}, "financials": {
                    name: getattr(valued(totalDebt=debt * M), name)
                    for name in ("income_statement", "balance_sheet", "cash_flow")
                }})["dcf_intrinsic_value_per_share"]
                for rate in rating.DISCOUNT_RATES
            ]
            if values[0] is not None and values[2] is None:
                break
        else:
            pytest.fail("no such debt was found")
        found = rating.estimate_value(valued(totalDebt=debt * M), TODAY)
        assert (found.low, found.central, found.high) == (None, None, None)
        assert found.reason

    @pytest.mark.parametrize("where", ["below", "within", "above"])
    def test_the_price_is_placed_next_to_the_range(self, client, auth_headers, where):
        value = get(client, auth_headers)["estimated_value"]
        price = {
            "below": value["low"] - 0.01, "within": value["low"], "above": value["high"] + 0.01,
        }[where]
        assert save(client, auth_headers, price=price).json()["price_position"] == where

    def test_there_is_no_comparison_without_a_current_price(
        self, client, auth_headers, monkeypatch
    ):
        assert get(client, auth_headers)["price_position"] is None
        assert save(client, auth_headers).json()["price_position"] is not None
        later = TODAY + timedelta(days=endpoints_ratings.MAX_PRICE_AGE_DAYS + 1)
        monkeypatch.setattr(endpoints_ratings, "_today", lambda: later)
        assert get(client, auth_headers)["price_position"] is None

    @pytest.mark.parametrize("changes", [{"currency": "JPY"}, {"form": "20-F"}])
    def test_a_price_saved_earlier_is_not_compared_when_it_cannot_be(
        self, client, auth_headers, filings, changes
    ):
        save(client, auth_headers)
        filings["AAPL"] = valued(**changes)
        body = get(client, auth_headers)
        assert body["estimated_value"]["central"] is not None
        assert (body["price_position"], body["call"]) == (None, None)

    def test_no_value_says_why(self, client, auth_headers, filings):
        filings["AAPL"] = statements()  # one year of cash flow
        value = get(client, auth_headers)["estimated_value"]
        assert value["central"] is None and "3 years" in value["reason"]
        assert rating.estimate_value(None, TODAY).reason == rating.NO_STATEMENTS


class TestEnteringAPrice:
    @pytest.mark.parametrize("price", ["0", "-1", "10000001", "NaN", "Infinity", "1e999", "null"])
    def test_it_must_be_a_real_price(self, client, auth_headers, price):
        response = client.put(
            "/api/v1/ratings/AAPL/price",
            content=f'{{"price": {price}, "priced_on": "{TODAY}"}}',
            headers={**auth_headers, "Content-Type": "application/json"},
        )
        assert response.status_code == 422
        assert all("input" not in error for error in response.json()["detail"])
        assert get(client, auth_headers)["entered"] is None

    @pytest.mark.parametrize("days, status", [(-30, 200), (-31, 422), (1, 200), (2, 422)])
    def test_it_must_be_recent(self, client, auth_headers, days, status):
        found = save(client, auth_headers, priced_on=TODAY + timedelta(days=days))
        assert found.status_code == status

    def test_one_saved_long_ago_gives_no_current_call(self, client, auth_headers, monkeypatch):
        before = save(client, auth_headers).json()["call"]
        later = TODAY + timedelta(days=endpoints_ratings.MAX_PRICE_AGE_DAYS + 1)
        monkeypatch.setattr(endpoints_ratings, "_today", lambda: later)
        body = get(client, auth_headers)
        assert (body["call"], body["price_rating"]["label"]) == (None, None)
        assert str(TODAY) in body["price_rating"]["reason"]
        assert (body["entered"]["call"], body["accepts_price"]) == (before, True)

    @pytest.mark.parametrize("found", [
        None, statements(currency="JPY"), statements(form="20-F"), statements(end="2014-12-31"),
    ])
    def test_it_is_refused_when_it_could_not_be_compared(
        self, client, auth_headers, db, filings, found
    ):
        filings["AAPL"] = found
        assert get(client, auth_headers)["accepts_price"] is False
        response = save(client, auth_headers)
        assert response.status_code == 422
        assert response.json()["detail"] == rating.rate_price(found, None, TODAY).reason
        assert db.query(models.EnteredPrice).count() == 0

    def test_the_same_day_is_replaced_and_the_latest_day_is_shown(
        self, client, auth_headers, db
    ):
        save(client, auth_headers, price=100)
        save(client, auth_headers, price=200)
        assert db.query(models.EnteredPrice).count() == 1
        older = save(client, auth_headers, price=50, priced_on=TODAY - timedelta(days=3))
        assert older.json()["entered"]["price"] == 200
        assert db.query(models.EnteredPrice).count() == 2

    def test_a_double_click_saves_one_price(self, client, db, auth_headers, monkeypatch):
        """Both requests find nothing saved, and the second one's insert fails."""
        save(client, auth_headers, price=100)
        user = crud.get_user_by_email(db, email="test@example.com")
        real, first = db.query, []

        class Nothing:
            def filter_by(self, **_):
                return self

            def first(self):
                return None

        def query(model):
            if not first:
                first.append(model)
                return Nothing()
            return real(model)

        monkeypatch.setattr(db, "query", query)
        row = crud.save_entered_price(
            db, user.id, "AAPL", TODAY, price=200, year_end=date(2025, 12, 31)
        )
        assert row.price == 200
        assert real(models.EnteredPrice).count() == 1

    def test_the_database_allows_one_price_a_day(self, client, auth_headers, db):
        save(client, auth_headers)
        user = crud.get_user_by_email(db, email="test@example.com")
        db.add(models.EnteredPrice(
            user_id=user.id, ticker="AAPL", price=1, priced_on=TODAY, year_end=TODAY
        ))
        with pytest.raises(IntegrityError):
            db.commit()

    def test_both_spellings_of_a_share_class_are_the_same(self, client, auth_headers):
        save(client, auth_headers, ticker="brk.b")
        assert get(client, auth_headers, "BRK-B")["entered"]["price"] == 100


class TestPrivacy:
    def test_another_user_sees_the_business_rating_and_nothing_else(
        self, client, auth_headers, other_headers
    ):
        before = get(client, other_headers)
        mine = save(client, auth_headers, price=123.45).json()
        theirs = get(client, other_headers)
        assert theirs == before
        assert theirs["business"] == mine["business"]
        assert all(theirs[name] != mine[name] for name in PRIVATE)
        assert "123.45" not in json.dumps(theirs)

    def test_each_user_has_their_own_price(self, client, auth_headers, other_headers):
        save(client, auth_headers, price=100)
        save(client, other_headers, price=900)
        assert get(client, auth_headers)["entered"]["price"] == 100
        assert get(client, other_headers)["entered"]["price"] == 900

    def test_deleting_removes_every_price_of_this_user_and_company_only(
        self, client, auth_headers, other_headers, db
    ):
        save(client, auth_headers)
        save(client, auth_headers, priced_on=TODAY - timedelta(days=3))
        save(client, auth_headers, ticker="BRK-B")
        save(client, other_headers)
        for _ in range(2):  # again: nothing left to delete is not an error
            response = client.delete("/api/v1/ratings/AAPL/price", headers=auth_headers)
            assert response.status_code == 204
        assert get(client, auth_headers)["entered"] is None
        assert get(client, auth_headers, "BRK-B")["entered"] is not None
        assert get(client, other_headers)["entered"] is not None
        assert db.query(models.EnteredPrice).count() == 2

    def test_a_copied_report_holds_nothing_the_first_user_entered(
        self, client, auth_headers, other_headers, db
    ):
        author = crud.get_user_by_email(db, email="other@example.com")
        save(client, other_headers, price=123.45)
        _completed_analysis(db, author.id)
        job = client.post("/api/v1/analysis/", json={"ticker": "AAPL"}, headers=auth_headers)
        assert job.json()["status"] == "complete"  # copied from the other user's
        copied = crud.get_report_by_job_id(db, job.json()["id"])
        report = client.get(f"/api/v1/reports/{copied.id}", headers=auth_headers)
        assert report.status_code == 200
        assert "123.45" not in report.text
        assert get(client, auth_headers)["entered"] is None

    def test_database_errors_do_not_print_it(self):
        from app.core.db import engine

        assert engine.hide_parameters is True

    def test_it_cannot_reach_a_log_through_the_row(self):
        row = models.EnteredPrice(id=1, user_id=2, ticker="AAPL", price=123.45, call="buy")
        assert "123.45" not in repr(row) and "buy" not in repr(row)
