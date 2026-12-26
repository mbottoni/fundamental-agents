"""A user's own holdings, at the prices they entered. Private to that user."""

from datetime import date, timedelta

import pytest

from app import crud, models
from app.api.v1 import endpoints_portfolio
from app.core import market_data, sec
from tests.test_shared_reuse import _completed_analysis, _register

TODAY = date(2026, 6, 1)
OLD = TODAY - timedelta(days=31)
URL = "/api/v1/portfolio/"


@pytest.fixture(autouse=True)
def no_requests(monkeypatch):
    """Nothing here may ask a provider for anything."""

    def refuse(*args, **kwargs):
        raise AssertionError("a provider was asked for data")

    monkeypatch.setattr(sec.httpx, "get", refuse)
    monkeypatch.setattr(market_data.httpx, "get", refuse)
    monkeypatch.setattr(endpoints_portfolio, "_today", lambda: TODAY)


@pytest.fixture
def other_headers(client):
    return _register(client, "other@example.com")


def add(client, headers, ticker="AAPL", quantity=10, cost=100, **more):
    body = {"ticker": ticker, "quantity": quantity, "cost_per_share": cost, **more}
    return client.post(URL, json=body, headers=headers)


def get(client, headers):
    response = client.get(URL, headers=headers)
    assert response.status_code == 200
    return response.json()


def priced(price, day=TODAY):
    return {"price": price, "priced_on": str(day)}


def rate(db, email="test@example.com", ticker="AAPL", price=150.0, day=TODAY, call="hold"):
    user = crud.get_user_by_email(db, email=email)
    crud.save_entered_price(
        db, user.id, ticker, day, price=price, call=call, year_end=date(2025, 12, 31)
    )


class TestValue:
    def test_an_empty_portfolio(self, client, auth_headers):
        assert get(client, auth_headers) == {
            "holdings": [],
            "summary": {
                "counted": 0,
                "left_out": 0,
                "cost": None,
                "value": None,
                "gain": None,
                "gain_fraction": None,
            },
        }

    def test_gains_weights_and_totals(self, client, auth_headers):
        add(client, auth_headers, "AAPL", 10, 100, **priced(150))
        body = add(client, auth_headers, "KO", 5, 120, **priced(100)).json()
        apple, coke = body["holdings"]
        assert (apple["cost"], apple["value"], apple["gain"]) == (1000, 1500, 500)
        assert (coke["cost"], coke["value"], coke["gain"]) == (600, 500, -100)
        assert apple["gain_fraction"] == 0.5
        assert coke["gain_fraction"] == pytest.approx(-1 / 6)
        assert (apple["weight"], coke["weight"]) == (0.75, 0.25)
        assert body["summary"] == {
            "counted": 2,
            "left_out": 0,
            "cost": 1600,
            "value": 2000,
            "gain": 400,
            "gain_fraction": 0.25,
        }

    def test_a_holding_with_no_price_is_left_out_of_both_sides(self, client, auth_headers):
        """Counting only its cost would look like a loss."""
        add(client, auth_headers, "AAPL", 10, 100, **priced(150))
        body = add(client, auth_headers, "KO", 5, 1000).json()
        coke = body["holdings"][1]
        assert (coke["value"], coke["gain"], coke["weight"]) == (None, None, None)
        assert coke["is_current"] is False
        summary = body["summary"]
        assert (summary["counted"], summary["left_out"]) == (1, 1)
        assert (summary["cost"], summary["gain"]) == (1000, 500)

    def test_an_old_price_is_shown_but_not_counted(self, client, auth_headers, monkeypatch):
        add(client, auth_headers, **priced(150))
        later = TODAY + timedelta(days=30)
        monkeypatch.setattr(endpoints_portfolio, "_today", lambda: later)
        assert get(client, auth_headers)["summary"]["counted"] == 1
        monkeypatch.setattr(endpoints_portfolio, "_today", lambda: later + timedelta(days=1))
        body = get(client, auth_headers)
        holding = body["holdings"][0]
        assert (holding["value"], holding["is_current"]) == (1500, False)
        assert (holding["priced_on"], holding["weight"]) == (str(TODAY), None)
        assert body["summary"]["value"] is None
        assert (body["summary"]["counted"], body["summary"]["left_out"]) == (0, 1)

    def test_shares_that_cost_nothing_have_a_gain_but_no_percentage(self, client, auth_headers):
        body = add(client, auth_headers, cost=0, **priced(150)).json()
        for found in (body["holdings"][0], body["summary"]):
            assert (found["gain"], found["gain_fraction"]) == (1500, None)


class TestRatingPrices:
    def test_a_rating_price_and_its_saved_call_are_used(self, client, auth_headers, db):
        rate(db)
        holding = add(client, auth_headers).json()["holdings"][0]
        assert (holding["price"], holding["priced_on"]) == (150, str(TODAY))
        assert (holding["call"], holding["call_on"]) == ("hold", str(TODAY))

    @pytest.mark.parametrize("rated_days_ago, expected", [(5, 110), (4, 110), (3, 150)])
    def test_the_newer_price_is_used_and_on_the_same_day_the_holdings_own(
        self, client, auth_headers, db, rated_days_ago, expected
    ):
        rate(db, day=TODAY - timedelta(days=rated_days_ago))
        body = add(client, auth_headers, **priced(110, TODAY - timedelta(days=4))).json()
        holding = body["holdings"][0]
        assert holding["price"] == expected
        # The call keeps its own date, whichever price is used.
        assert holding["call_on"] == str(TODAY - timedelta(days=rated_days_ago))

    def test_the_latest_of_several_rating_prices_is_used(self, client, auth_headers, db):
        for days, price in ((1, 111.0), (9, 119.0), (4, 114.0)):
            rate(db, price=price, day=TODAY - timedelta(days=days))
        assert add(client, auth_headers).json()["holdings"][0]["price"] == 111

    def test_a_price_saved_without_a_call_has_no_call_date(self, client, auth_headers, db):
        rate(db, call=None)
        holding = add(client, auth_headers).json()["holdings"][0]
        assert (holding["price"], holding["call"], holding["call_on"]) == (150, None, None)

    def test_both_spellings_of_a_share_class_match(self, client, auth_headers, db):
        rate(db, ticker="BRK-B")
        holding = add(client, auth_headers, " brk.b ").json()["holdings"][0]
        assert (holding["ticker"], holding["price"]) == ("BRK-B", 150)

    def test_deleting_a_holding_keeps_the_rating_price(self, client, auth_headers, db):
        rate(db)
        holding = add(client, auth_headers).json()["holdings"][0]
        response = client.delete(f"{URL}{holding['id']}", headers=auth_headers)
        assert response.json()["holdings"] == []
        assert db.query(models.EnteredPrice).count() == 1


class TestChanging:
    @pytest.fixture
    def holding(self, client, auth_headers):
        return add(
            client, auth_headers, opened_on="2025-01-02", notes="first", **priced(150)
        ).json()["holdings"][0]

    def patch(self, client, headers, holding, **changes):
        return client.patch(f"{URL}{holding['id']}", json=changes, headers=headers)

    def test_only_what_is_sent_changes(self, client, auth_headers, holding):
        changed = self.patch(client, auth_headers, holding, quantity=4).json()["holdings"][0]
        assert changed == {**holding, "quantity": 4, "cost": 400, "value": 600, "gain": 200}

    def test_null_clears_what_can_be_empty(self, client, auth_headers, holding):
        cleared = {"opened_on": None, "notes": None, "price": None, "priced_on": None}
        body = self.patch(client, auth_headers, holding, **cleared).json()
        assert {name: body["holdings"][0][name] for name in cleared} == cleared
        assert body["summary"]["counted"] == 0

    @pytest.mark.parametrize(
        "changes",
        [
            {"price": None},
            {"priced_on": None},
            {"price": 5},
            {"priced_on": str(TODAY)},
            {"price": 5, "priced_on": None},
            {"price": None, "priced_on": str(TODAY)},
            {"quantity": None},
            {"cost_per_share": None},
            {"quantity": 0},
            {"opened_on": str(TODAY + timedelta(days=2))},
            priced(5, OLD),
            priced(5, TODAY + timedelta(days=2)),
            {"notes": "x" * 501},
        ],
    )
    def test_a_change_that_cannot_be_made_changes_nothing(
        self, client, auth_headers, holding, changes
    ):
        assert self.patch(client, auth_headers, holding, **changes).status_code == 422
        assert get(client, auth_headers)["holdings"] == [holding]

    def test_an_old_price_does_not_stop_other_changes(
        self, client, auth_headers, holding, monkeypatch
    ):
        later = TODAY + timedelta(days=90)
        monkeypatch.setattr(endpoints_portfolio, "_today", lambda: later)
        assert self.patch(client, auth_headers, holding, notes="second").status_code == 200

    def test_the_ticker_cannot_be_changed(self, client, auth_headers, holding):
        body = self.patch(client, auth_headers, holding, ticker="KO").json()
        assert body["holdings"][0]["ticker"] == "AAPL"


class TestAdding:
    @pytest.mark.parametrize(
        "bad",
        [
            {"ticker": "TOOLONGTICKER"},
            {"ticker": ""},
            {"ticker": "A B"},
            {"quantity": 0},
            {"quantity": -1},
            {"quantity": 1e10},
            {"cost": -1},
            {"cost": 1e8},
            {"price": 5},
            {"priced_on": str(TODAY)},
            priced(0),
            priced(5, OLD),
            {"opened_on": "2026-06-03"},
        ],
    )
    def test_what_cannot_be_a_holding_is_refused(self, client, auth_headers, db, bad):
        assert add(client, auth_headers, **bad).status_code == 422
        assert db.query(models.Holding).count() == 0

    @pytest.mark.parametrize("number", ["NaN", "Infinity", "1e999"])
    def test_numbers_must_be_finite(self, client, auth_headers, number):
        response = client.post(
            URL,
            content=f'{{"ticker": "AAPL", "quantity": {number}, "cost_per_share": 1}}',
            headers={**auth_headers, "Content-Type": "application/json"},
        )
        assert response.status_code == 422

    def test_each_company_can_have_one(self, client, auth_headers, db):
        add(client, auth_headers, "BRK.B")
        again = add(client, auth_headers, "brk-b", quantity=99)
        assert again.status_code == 409 and "BRK-B" in again.json()["detail"]
        assert db.query(models.Holding).one().quantity == 10

    def test_there_is_a_limit(self, client, auth_headers, monkeypatch):
        monkeypatch.setattr(endpoints_portfolio, "MAX_HOLDINGS", 1)
        assert add(client, auth_headers, "AAPL").status_code == 201
        assert add(client, auth_headers, "KO").status_code == 422


class TestPrivacy:
    def test_users_see_only_their_own_holdings_and_prices(
        self, client, auth_headers, other_headers, db
    ):
        rate(db, price=123.45)
        add(client, auth_headers, quantity=77)
        assert get(client, other_headers)["holdings"] == []
        theirs = add(client, other_headers, quantity=3).json()["holdings"]
        assert [(h["quantity"], h["price"], h["call"]) for h in theirs] == [(3, None, None)]
        mine = get(client, auth_headers)["holdings"]
        assert [(h["quantity"], h["price"]) for h in mine] == [(77, 123.45)]

    def test_another_users_holding_looks_like_it_does_not_exist(
        self, client, auth_headers, other_headers
    ):
        mine = add(client, auth_headers).json()["holdings"]
        for number in (mine[0]["id"], 999):
            url = f"{URL}{number}"
            changed = client.patch(url, json={"quantity": 1}, headers=other_headers)
            deleted = client.delete(url, headers=other_headers)
            assert changed.status_code == deleted.status_code == 404
            assert changed.json() == deleted.json() == {"detail": "Holding not found."}
        assert get(client, auth_headers)["holdings"] == mine

    def test_a_copied_report_holds_nothing_about_holdings(
        self, client, auth_headers, other_headers, db
    ):
        add(client, other_headers, quantity=98765, notes="private note", **priced(123.45))
        author = crud.get_user_by_email(db, email="other@example.com")
        _completed_analysis(db, author.id)
        job = client.post("/api/v1/analysis/", json={"ticker": "AAPL"}, headers=auth_headers)
        copied = crud.get_report_by_job_id(db, job.json()["id"])
        report = client.get(f"/api/v1/reports/{copied.id}", headers=auth_headers)
        assert report.status_code == 200
        assert not any(x in report.text for x in ("98765", "private note", "123.45"))

    def test_nothing_about_it_reaches_the_log(self, client, auth_headers, caplog):
        with caplog.at_level("DEBUG", logger="stock_analyzer"):
            add(client, auth_headers, "ZZZQ", quantity=98765, notes="private note")
        assert not any(x in caplog.text for x in ("ZZZQ", "98765", "private note"))
        row = models.Holding(id=1, user_id=2, ticker="ZZZQ", quantity=98765)
        assert "ZZZQ" not in repr(row) and "98765" not in repr(row)
