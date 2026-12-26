"""
Tests for watchlist alerts: a changed call is told once, and no market price
is asked for.
"""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import crud
from app.core import market_data
from app.models.alert import KIND_PRICE_TARGET, Alert
from app.models.watchlist import WatchlistItem
from app.schemas.analysis_job import AnalysisJobCreate
from app.services.alerts import evaluate_alerts


@pytest.fixture(autouse=True)
def provider(monkeypatch):
    """Answers every quote, and lists what was asked for: it should be nothing."""
    market_data.CACHE.clear()
    asked = []

    def stub(url, params=None, timeout=None):
        asked.append(url)
        return httpx.Response(
            200,
            json=[{"symbol": (params or {}).get("symbol", "AAPL"), "price": 150.0}],
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(market_data.httpx, "get", stub)
    yield asked
    market_data.CACHE.clear()


@pytest.fixture
def user(db, test_user):
    return crud.get_user_by_email(db, test_user["email"])


def watch(client, auth_headers, ticker="AAPL"):
    return client.post("/api/v1/watchlist/", json={"ticker": ticker}, headers=auth_headers).json()


def snapshot(db, user_id, ticker, recommendation, *, score=0.2, age_days=1):
    job = crud.create_analysis_job(db, AnalysisJobCreate(ticker=ticker), user_id=user_id)
    crud.update_job_status(db, job_id=job.id, status="complete")
    row = crud.create_snapshot(
        db,
        user_id=user_id,
        job_id=job.id,
        ticker=ticker,
        assessment={"recommendation": recommendation, "composite_score": score, "confidence": 70},
        price=100.0,
        dcf_value=110.0,
        risk_rating="moderate",
    )
    row.created_at = datetime.now(timezone.utc) - timedelta(days=age_days)
    db.commit()
    return row


def changed_call(client, auth_headers, db, user, ticker="AAPL"):
    """A watched ticker whose last two analyses disagree."""
    watch(client, auth_headers, ticker=ticker)
    snapshot(db, user.id, ticker, "hold", age_days=10)
    snapshot(db, user.id, ticker, "buy", age_days=1)


class TestNoMarketData:
    def test_a_target_saved_earlier_raises_nothing_and_asks_for_no_price(
        self, client, auth_headers, db, user, provider
    ):
        """Targets are no longer used, but the ones people saved are kept."""
        item = db.get(WatchlistItem, watch(client, auth_headers)["id"])
        item.target_price, item.target_direction = 140.0, "above"
        db.commit()

        assert evaluate_alerts(db) == []
        assert client.post("/api/v1/alerts/check", headers=auth_headers).json()["created"] == 0
        assert provider == []
        db.refresh(item)
        assert (item.target_price, item.target_direction) == (140.0, "above")

    def test_a_changed_call_asks_for_no_price(self, client, auth_headers, db, user, provider):
        changed_call(client, auth_headers, db, user)
        assert len(evaluate_alerts(db)) == 1
        assert provider == []

    def test_a_price_target_alert_saved_earlier_is_still_listed(
        self, client, auth_headers, db, user
    ):
        db.add(
            Alert(
                user_id=user.id,
                ticker="AAPL",
                kind=KIND_PRICE_TARGET,
                triggered_value=150.0,
                message="AAPL is at $150.00, at or above your $140.00 target.",
            )
        )
        db.commit()

        (listed,) = client.get("/api/v1/alerts/", headers=auth_headers).json()["alerts"]
        assert listed["kind"] == "price_target"
        assert listed["triggered_value"] == 150.0


class TestRecommendationChanges:
    def test_a_changed_call_raises_an_alert(self, client, auth_headers, db, user):
        watch(client, auth_headers)
        snapshot(db, user.id, "AAPL", "hold", age_days=10)
        snapshot(db, user.id, "AAPL", "buy", age_days=1)

        alerts = evaluate_alerts(db, user_id=user.id)
        assert len(alerts) == 1
        assert "HOLD to BUY" in alerts[0].message

    def test_an_unchanged_call_is_silent(self, client, auth_headers, db, user):
        watch(client, auth_headers)
        snapshot(db, user.id, "AAPL", "buy", age_days=10)
        snapshot(db, user.id, "AAPL", "buy", age_days=1)

        assert evaluate_alerts(db, user_id=user.id) == []

    def test_a_single_analysis_is_not_a_change(self, client, auth_headers, db, user):
        watch(client, auth_headers)
        snapshot(db, user.id, "AAPL", "buy")
        assert evaluate_alerts(db, user_id=user.id) == []

    def test_only_watched_tickers_are_considered(self, client, auth_headers, db, user):
        watch(client, auth_headers, ticker="AAPL")
        snapshot(db, user.id, "TSLA", "hold", age_days=10)
        snapshot(db, user.id, "TSLA", "sell", age_days=1)

        assert evaluate_alerts(db, user_id=user.id) == []

    def test_a_change_is_told_once_however_long_it_stands(self, client, auth_headers, db, user):
        """It came back every day until the ticker was analysed again."""
        watch(client, auth_headers)
        snapshot(db, user.id, "AAPL", "hold", age_days=10)
        snapshot(db, user.id, "AAPL", "buy", age_days=5)

        (first,) = evaluate_alerts(db, user_id=user.id)
        first.created_at = datetime.now(timezone.utc) - timedelta(days=3)
        db.commit()

        assert evaluate_alerts(db, user_id=user.id) == []

    def test_a_later_change_is_still_told(self, client, auth_headers, db, user):
        watch(client, auth_headers)
        snapshot(db, user.id, "AAPL", "hold", age_days=10)
        snapshot(db, user.id, "AAPL", "buy", age_days=5)
        (first,) = evaluate_alerts(db, user_id=user.id)
        first.created_at = datetime.now(timezone.utc) - timedelta(days=3)
        db.commit()

        snapshot(db, user.id, "AAPL", "sell", age_days=1)
        (second,) = evaluate_alerts(db, user_id=user.id)
        assert "BUY to SELL" in second.message

    def test_a_change_soon_after_another_is_told_later(self, client, auth_headers, db, user):
        """The daily limit delays an alert. It must not lose it."""
        watch(client, auth_headers)
        snapshot(db, user.id, "AAPL", "hold", age_days=10)
        snapshot(db, user.id, "AAPL", "buy", age_days=2)
        (first,) = evaluate_alerts(db, user_id=user.id)
        first.created_at = datetime.now(timezone.utc) - timedelta(hours=23)
        db.commit()
        latest = snapshot(db, user.id, "AAPL", "sell", age_days=0)
        latest.created_at = datetime.now(timezone.utc) - timedelta(hours=22)
        db.commit()
        assert evaluate_alerts(db, user_id=user.id) == []

        first.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
        db.commit()
        (second,) = evaluate_alerts(db, user_id=user.id)
        assert "BUY to SELL" in second.message

    @pytest.mark.parametrize("calls", [(None, "buy"), ("buy", None), (None, None)])
    def test_an_analysis_without_a_call_is_not_a_change(
        self, client, auth_headers, db, user, calls
    ):
        """One of these would otherwise stop the sweep for every user."""
        watch(client, auth_headers)
        snapshot(db, user.id, "AAPL", calls[0], age_days=10)
        snapshot(db, user.id, "AAPL", calls[1], age_days=1)

        assert evaluate_alerts(db, user_id=user.id) == []


class TestAlertsApi:
    def test_requires_authentication(self, client: TestClient):
        assert client.get("/api/v1/alerts/").status_code == 401
        assert client.post("/api/v1/alerts/check").status_code == 401

    def test_check_creates_and_lists_alerts(self, client, auth_headers, db, user):
        changed_call(client, auth_headers, db, user)

        created = client.post("/api/v1/alerts/check", headers=auth_headers).json()
        assert created["created"] == 1

        listed = client.get("/api/v1/alerts/", headers=auth_headers).json()
        assert listed["unread_count"] == 1
        assert listed["alerts"][0]["ticker"] == "AAPL"

    def test_marking_read_clears_the_badge(self, client, auth_headers, db, user):
        changed_call(client, auth_headers, db, user)
        client.post("/api/v1/alerts/check", headers=auth_headers)

        alert_id = client.get("/api/v1/alerts/", headers=auth_headers).json()["alerts"][0]["id"]
        assert (
            client.post(f"/api/v1/alerts/{alert_id}/read", headers=auth_headers).status_code == 200
        )
        assert client.get("/api/v1/alerts/", headers=auth_headers).json()["unread_count"] == 0

    def test_read_all(self, client, auth_headers, db, user):
        changed_call(client, auth_headers, db, user, ticker="AAPL")
        changed_call(client, auth_headers, db, user, ticker="MSFT")
        client.post("/api/v1/alerts/check", headers=auth_headers)

        marked = client.post("/api/v1/alerts/read-all", headers=auth_headers).json()
        assert marked["marked_read"] == 2
        assert client.get("/api/v1/alerts/", headers=auth_headers).json()["unread_count"] == 0

    def test_unread_filter(self, client, auth_headers, db, user):
        changed_call(client, auth_headers, db, user)
        client.post("/api/v1/alerts/check", headers=auth_headers)
        client.post("/api/v1/alerts/read-all", headers=auth_headers)

        unread = client.get("/api/v1/alerts/?unread_only=true", headers=auth_headers).json()
        assert unread["alerts"] == []

    def test_another_users_alert_cannot_be_read(self, client, auth_headers, db, user):
        changed_call(client, auth_headers, db, user)
        client.post("/api/v1/alerts/check", headers=auth_headers)
        alert_id = db.query(Alert).first().id

        client.post(
            "/api/v1/auth/register",
            json={"email": "nosy@example.com", "password": "NosyPass123"},
        )
        token = client.post(
            "/api/v1/auth/login",
            data={"username": "nosy@example.com", "password": "NosyPass123"},
        ).json()["access_token"]

        response = client.post(
            f"/api/v1/alerts/{alert_id}/read",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403


class TestWatchlistTargets:
    def test_the_api_neither_takes_nor_shows_a_target(self, client, auth_headers, db):
        item = client.post(
            "/api/v1/watchlist/",
            json={"ticker": "AAPL", "target_price": 140.0, "target_direction": "above"},
            headers=auth_headers,
        ).json()
        assert not {"target_price", "target_direction"} & item.keys()
        assert db.get(WatchlistItem, item["id"]).target_price is None

    def test_updating_notes_leaves_a_saved_target_alone(self, client, auth_headers, db):
        item_id = watch(client, auth_headers)["id"]
        item = db.get(WatchlistItem, item_id)
        item.target_price, item.target_direction = 140.0, "above"
        db.commit()

        updated = client.patch(
            f"/api/v1/watchlist/{item_id}",
            json={"notes": "still watching", "target_price": 5.0},
            headers=auth_headers,
        ).json()
        assert updated["notes"] == "still watching"
        db.refresh(item)
        assert (item.target_price, item.target_direction) == (140.0, "above")
