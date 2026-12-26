"""
Tests for the market-data endpoints: chart, market, screener, compare and
watchlist. All provider traffic is stubbed.
"""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core import market_data


def price_history(days: int = 400, start: float = 100.0) -> list[dict]:
    """Newest-first daily bars, as FMP returns them."""
    from datetime import date, timedelta

    today = date.today()
    return [
        {
            "date": (today - timedelta(days=i)).isoformat(),
            "open": start + i * 0.1,
            "high": start + i * 0.1 + 1,
            "low": start + i * 0.1 - 1,
            "close": start + i * 0.1,
            "volume": 1_000_000 + i,
        }
        for i in range(days)
    ]


class Provider:
    """
    Serves canned responses, by exact endpoint name.

    Only names the real provider has been seen to answer are listed, with the
    field names it used then (checked on 2026-11-28; the values are made up).
    Anything else is a 404, as it is there. This used to match any part of the
    URL and make the fields up, so the tests passed while the whole market page
    and half of the comparison were broken.

    `company-screener` is the exception: the plan refuses it, so its answer
    here has never been checked.
    """

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.routes: dict[str, object] = {
            "historical-price-eod/full": price_history(),
            "profile": [
                {
                    "symbol": "AAPL",
                    "companyName": "Apple Inc.",
                    "sector": "Technology",
                    "industry": "Consumer Electronics",
                    "exchange": "NASDAQ",
                    "marketCap": 3e12,
                    "beta": 1.2,
                    "price": 200.0,
                    "change": 2.0,
                    "changePercentage": 1.01,
                    "volume": 5e7,
                    "averageVolume": 6e7,
                }
            ],
            "quote": [
                {
                    "symbol": "AAPL",
                    "name": "Apple Inc.",
                    "price": 200.0,
                    "change": 1.5,
                    "changePercentage": 0.75,
                    "marketCap": 3e12,
                    "volume": 5e7,
                }
            ],
            "ratios": [
                {
                    "priceToEarningsRatio": 30.0,
                    "priceToBookRatio": 45.0,
                    "priceToSalesRatio": 8.0,
                    "priceToEarningsGrowthRatio": 2.0,
                    "grossProfitMargin": 0.45,
                    "operatingProfitMargin": 0.3,
                    "netProfitMargin": 0.25,
                    "currentRatio": 1.1,
                    "debtToEquityRatio": 0.7,
                    "interestCoverageRatio": 12.0,
                    "dividendYield": 0.004,
                    "dividendPayoutRatio": 0.15,
                }
            ],
            "key-metrics": [
                {
                    "evToEBITDA": 22.0,
                    "returnOnEquity": 1.5,
                    "returnOnAssets": 0.3,
                    "returnOnInvestedCapital": 0.5,
                    "returnOnCapitalEmployed": 0.6,
                }
            ],
            "financial-growth": [
                {"revenueGrowth": 0.1, "netIncomeGrowth": 0.12, "epsgrowth": 0.13}
            ],
            "biggest-gainers": [
                {
                    "symbol": "AAA",
                    "name": "AAA Corp",
                    "price": 5.0,
                    "change": 0.5,
                    "changesPercentage": 12.0,
                }
            ],
            "biggest-losers": [
                {
                    "symbol": "BBB",
                    "name": "BBB Corp",
                    "price": 4.0,
                    "change": -0.4,
                    "changesPercentage": -9.0,
                }
            ],
            "most-actives": [
                {
                    "symbol": "CCC",
                    "name": "CCC Corp",
                    "price": 9.0,
                    "change": 0.1,
                    "changesPercentage": 1.0,
                }
            ],
            "sector-performance-snapshot": [
                {
                    "date": "2026-11-27",
                    "sector": "Technology",
                    "exchange": "NASDAQ",
                    "averageChange": 1.2,
                }
            ],
            "company-screener": [{"symbol": "DDD", "companyName": "DDD Corp", "marketCap": 5e9}],
            "search-symbol": [{"symbol": "AAPL", "name": "Apple Inc."}],
            "search-name": [
                {"symbol": "APC.DE", "name": "Apple Inc."},
                {"symbol": "AAPL", "name": "Apple Inc."},
                {"symbol": "APPLX", "name": "Appleseed Fund"},
            ],
        }

    def __call__(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        request = httpx.Request("GET", url)
        endpoint = url.removeprefix(market_data.FMP_BASE_URL + "/")
        if endpoint not in self.routes:
            return httpx.Response(404, json=[], request=request)
        payload = self.routes[endpoint]
        if callable(payload):
            payload = payload(dict(params or {}))
        if isinstance(payload, str):  # refused by the plan
            return httpx.Response(402, text=payload, request=request)
        return httpx.Response(200, json=payload, request=request)

    def params_for(self, fragment: str) -> list[dict]:
        return [p for url, p in self.calls if fragment in url]


@pytest.fixture(autouse=True)
def provider(monkeypatch) -> Provider:
    market_data.CACHE.clear()
    stub = Provider()
    monkeypatch.setattr(market_data.httpx, "get", stub)
    yield stub
    market_data.CACHE.clear()


class TestChart:
    def test_returns_prices_and_indicators(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/chart/AAPL?indicators=sma,rsi", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body.get("ohlcv")
        assert "indicators" in body

    def test_request_is_bounded_by_timeframe(self, client, auth_headers, provider):
        """A one-month chart must not download the full history."""
        client.get("/api/v1/chart/AAPL?timeframe=1m", headers=auth_headers)
        params = provider.params_for("historical-price-eod/full")
        assert params
        assert "from" in params[0] and "to" in params[0]

    def test_max_timeframe_asks_for_everything(self, client, auth_headers, provider):
        client.get("/api/v1/chart/AAPL?timeframe=max", headers=auth_headers)
        params = provider.params_for("historical-price-eod/full")
        assert "from" not in params[0]

    def test_shorter_timeframes_return_fewer_bars(self, client, auth_headers):
        short = client.get("/api/v1/chart/AAPL?timeframe=1m", headers=auth_headers).json()
        long = client.get("/api/v1/chart/AAPL?timeframe=1y", headers=auth_headers).json()
        assert len(short["ohlcv"]) <= len(long["ohlcv"])

    def test_unknown_ticker_is_a_404(self, client, auth_headers, provider):
        provider.routes["historical-price-eod/full"] = []
        response = client.get("/api/v1/chart/NOPE", headers=auth_headers)
        assert response.status_code == 404

    def test_repeat_requests_are_cached(self, client, auth_headers, provider):
        client.get("/api/v1/chart/AAPL", headers=auth_headers)
        first = len(provider.params_for("historical-price-eod/full"))
        client.get("/api/v1/chart/AAPL", headers=auth_headers)
        assert len(provider.params_for("historical-price-eod/full")) == first


class TestMarket:
    @pytest.mark.parametrize(
        "path",
        ["/api/v1/market/gainers", "/api/v1/market/losers", "/api/v1/market/most-active"],
    )
    def test_movers_are_served(self, client: TestClient, auth_headers, path):
        response = client.get(path, headers=auth_headers)
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_sector_performance_is_served(self, client: TestClient, auth_headers):
        assert (
            client.get("/api/v1/market/sector-performance", headers=auth_headers).status_code == 200
        )

    def test_curated_lists_are_served(self, client: TestClient, auth_headers):
        assert client.get("/api/v1/market/lists", headers=auth_headers).status_code == 200

    def test_market_data_is_cached_across_users(self, client, auth_headers, provider):
        """Movers are identical for everyone, so the second caller costs nothing."""
        client.get("/api/v1/market/gainers", headers=auth_headers)
        calls = len(provider.params_for("gainers"))
        client.get("/api/v1/market/gainers", headers=auth_headers)
        assert len(provider.params_for("gainers")) == calls

    def test_provider_failure_is_a_502(self, client, auth_headers, monkeypatch):
        monkeypatch.setattr(
            market_data.httpx,
            "get",
            lambda url, params=None, timeout=None: httpx.Response(
                500, json={}, request=httpx.Request("GET", url)
            ),
        )
        monkeypatch.setattr(market_data, "BACKOFF_BASE_SECONDS", 0)
        assert client.get("/api/v1/market/gainers", headers=auth_headers).status_code == 502


class TestScreener:
    def test_filters_are_passed_through(self, client, auth_headers, provider):
        client.get(
            "/api/v1/screener/?sector=Technology&marketCapMin=1000000000&limit=10",
            headers=auth_headers,
        )
        params = provider.params_for("company-screener")
        assert params
        assert params[0].get("sector") == "Technology"

    def test_limit_is_bounded(self, client: TestClient, auth_headers):
        assert client.get("/api/v1/screener/?limit=5000", headers=auth_headers).status_code == 422

    def test_sector_and_exchange_lists_are_served(self, client: TestClient, auth_headers):
        assert client.get("/api/v1/screener/sectors", headers=auth_headers).status_code == 200
        assert client.get("/api/v1/screener/exchanges", headers=auth_headers).status_code == 200

    def test_a_restricted_plan_is_explained_not_shown_as_no_results(
        self, client: TestClient, auth_headers, monkeypatch
    ):
        """
        FMP answers an out-of-plan endpoint with HTTP 200 and a plain-text
        body, which otherwise reads as "nothing matched your filters".
        """
        monkeypatch.setattr(
            market_data.httpx,
            "get",
            lambda url, params=None, timeout=None: httpx.Response(
                200,
                text="Restricted Endpoint: This endpoint is not available under your plan",
                request=httpx.Request("GET", url),
            ),
        )
        response = client.get("/api/v1/screener/?sector=Technology", headers=auth_headers)
        assert response.status_code == 503
        assert "plan" in response.json()["detail"].lower()


class TestCompare:
    def test_two_tickers_are_compared(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/compare/?ticker1=AAPL&ticker2=MSFT", headers=auth_headers)
        assert response.status_code == 200

    def test_identical_tickers_are_rejected(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/compare/?ticker1=AAPL&ticker2=AAPL", headers=auth_headers)
        assert response.status_code == 400


REFUSED_SYMBOL = (
    "Premium Query Parameter: 'Special Endpoint : This value set for 'symbol' is not "
    "available under your current subscription"
)


class TestSymbolsOutsideThePlan:
    """
    The provider answers HTTP 402 for a symbol the subscription excludes. The
    user should be told that, not that the provider is down (they would retry)
    and not be handed an empty object.
    """

    @pytest.fixture(autouse=True)
    def refuse_everything(self, monkeypatch):
        calls = {"n": 0}

        def refused(url, params=None, timeout=None):
            calls["n"] += 1
            return httpx.Response(402, text=REFUSED_SYMBOL, request=httpx.Request("GET", url))

        monkeypatch.setattr(market_data.httpx, "get", refused)
        return calls

    def test_a_quote_says_the_symbol_is_not_covered(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/dashboard/quote/MNST", headers=auth_headers)
        assert response.status_code == 404
        assert "MNST is not covered by the current market data plan" in response.json()["detail"]

    def test_a_chart_says_the_symbol_is_not_covered(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/chart/MNST", headers=auth_headers)
        assert response.status_code == 404
        assert "not covered by the current market data plan" in response.json()["detail"]

    def test_the_refusal_is_asked_for_once(self, client, auth_headers, refuse_everything):
        client.get("/api/v1/dashboard/quote/MNST", headers=auth_headers)
        client.get("/api/v1/dashboard/quote/MNST", headers=auth_headers)
        assert refuse_everything["n"] == 1

    def test_a_refused_search_is_not_an_empty_object(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/dashboard/search?q=monster", headers=auth_headers)
        assert response.status_code == 503
        assert "not included" in response.json()["detail"]

    def test_batch_quotes_treat_a_refused_symbol_as_missing(self, client, auth_headers):
        response = client.get(
            "/api/v1/dashboard/quote-batch?symbols=MNST,KDP", headers=auth_headers
        )
        assert response.status_code == 200


class TestDashboardStats:
    def test_quota_is_reported_so_the_frontend_need_not_hardcode_it(
        self, client: TestClient, auth_headers
    ):
        response = client.get("/api/v1/dashboard/stats", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["free_tier_daily_limit"] == 3
        assert body["analyses_today"] == 0

    def test_usage_reflects_started_analyses(self, client: TestClient, auth_headers):
        client.post("/api/v1/analysis/", json={"ticker": "AAPL"}, headers=auth_headers)
        body = client.get("/api/v1/dashboard/stats", headers=auth_headers).json()
        assert body["analyses_today"] == 1

    def test_premium_users_have_no_limit(self, client: TestClient, auth_headers, db):
        from app import crud

        user = crud.get_user_by_email(db, "test@example.com")
        user.subscription_status = "active"
        db.commit()

        body = client.get("/api/v1/dashboard/stats", headers=auth_headers).json()
        assert body["free_tier_daily_limit"] is None
        assert body["is_premium"] is True


class TestWatchlist:
    def test_add_list_and_remove(self, client: TestClient, auth_headers):
        created = client.post(
            "/api/v1/watchlist/",
            json={"ticker": "AAPL", "notes": "watching"},
            headers=auth_headers,
        )
        assert created.status_code == 201
        item_id = created.json()["id"]

        listed = client.get("/api/v1/watchlist/", headers=auth_headers)
        assert any(i["ticker"] == "AAPL" for i in listed.json())

        patched = client.patch(
            f"/api/v1/watchlist/{item_id}", json={"notes": "updated"}, headers=auth_headers
        )
        assert patched.status_code == 200
        assert patched.json()["notes"] == "updated"

        assert (
            client.delete(f"/api/v1/watchlist/{item_id}", headers=auth_headers).status_code == 204
        )
        assert client.get("/api/v1/watchlist/", headers=auth_headers).json() == []

    def test_another_users_item_is_not_reachable(self, client: TestClient, auth_headers):
        created = client.post("/api/v1/watchlist/", json={"ticker": "AAPL"}, headers=auth_headers)
        item_id = created.json()["id"]

        client.post(
            "/api/v1/auth/register",
            json={"email": "other@example.com", "password": "OtherPass123"},
        )
        token = client.post(
            "/api/v1/auth/login",
            data={"username": "other@example.com", "password": "OtherPass123"},
        ).json()["access_token"]
        other = {"Authorization": f"Bearer {token}"}

        assert client.delete(f"/api/v1/watchlist/{item_id}", headers=other).status_code in (
            403,
            404,
        )


class TestWhatThePagesShow:
    """A 200 is not enough: these were 200s with the values missing."""

    def test_every_comparison_value_is_filled_in(self, client: TestClient, auth_headers):
        body = client.get("/api/v1/compare/?ticker1=AAPL&ticker2=MSFT", headers=auth_headers).json()
        for side in ("stock1", "stock2"):
            assert [k for k, v in body[side].items() if v is None] == []
        assert body["stock1"]["roic"] == 0.5  # invested capital, not capital employed
        assert body["stock1"]["change_pct"] == 0.75

    def test_no_interest_expense_is_not_zero_coverage(self, client, auth_headers, provider):
        provider.routes["ratios"][0]["interestCoverageRatio"] = 0
        body = client.get("/api/v1/compare/?ticker1=AAPL&ticker2=MSFT", headers=auth_headers).json()
        assert body["stock1"]["interest_coverage"] is None

    def test_comparing_a_ticker_outside_the_plan_says_which(self, client, auth_headers, provider):
        ratios = provider.routes["ratios"]
        provider.routes["ratios"] = lambda p: REFUSED_SYMBOL if p["symbol"] == "MNST" else ratios
        response = client.get("/api/v1/compare/?ticker1=AAPL&ticker2=MNST", headers=auth_headers)
        assert response.status_code == 404
        assert "MNST is not covered" in response.json()["detail"]

    def test_lists_have_prices_without_using_quotes(self, client, auth_headers, provider):
        provider.routes["profile"] = lambda p: [
            {
                "symbol": p["symbol"],
                "companyName": p["symbol"] + " Inc.",
                "price": 10.0,
                "change": 0.1,
                "changePercentage": 1.0,
                "marketCap": 1e9,
                "volume": 5,
            }
        ]
        stocks = client.get("/api/v1/market/lists/magnificent-7", headers=auth_headers).json()[
            "stocks"
        ]
        assert len(stocks) == 7
        assert all(v is not None for stock in stocks for v in stock.values())
        assert stocks[0]["name"] == "AAPL Inc."
        assert {url.rsplit("/", 1)[-1] for url, _ in provider.calls} == {"profile"}

    def test_a_list_survives_a_missing_profile(self, client, auth_headers, provider):
        provider.routes["profile"] = lambda p: (
            [] if p["symbol"] == "TSLA" else [{"symbol": p["symbol"], "price": 10.0}]
        )
        stocks = client.get("/api/v1/market/lists/magnificent-7", headers=auth_headers).json()[
            "stocks"
        ]
        assert {s["ticker"]: s["price"] for s in stocks}["TSLA"] is None
        assert sum(s["price"] is not None for s in stocks) == 6

    def test_sectors_go_back_to_the_latest_trading_day(self, client, auth_headers, provider):
        asked = []
        rows = provider.routes["sector-performance-snapshot"]

        def snapshot(params):
            asked.append(params["date"])
            return rows if len(asked) == 3 else []

        provider.routes["sector-performance-snapshot"] = snapshot
        body = client.get("/api/v1/market/sector-performance", headers=auth_headers).json()
        assert body == [
            {
                "sector": "Technology",
                "changesPercentage": 1.2,
                "date": "2026-11-27",
                "exchange": "NASDAQ",
            }
        ]
        assert asked == sorted(asked, reverse=True) and len(set(asked)) == 3

    def test_a_sector_outage_is_asked_about_once(self, client, auth_headers, provider):
        del provider.routes["sector-performance-snapshot"]  # 404
        response = client.get("/api/v1/market/sector-performance", headers=auth_headers)
        assert response.status_code == 502
        assert len(provider.calls) == 1

    def test_search_finds_a_company_by_name_us_listing_first(self, client, auth_headers, provider):
        provider.routes["search-symbol"] = []
        rows = client.get("/api/v1/dashboard/search?q=apple", headers=auth_headers).json()
        assert [row["symbol"] for row in rows] == ["AAPL", "APPLX", "APC.DE"]

    def test_search_works_when_one_half_fails_and_lists_each_match_once(
        self, client, auth_headers, provider
    ):
        rows = client.get("/api/v1/dashboard/search?q=aapl", headers=auth_headers).json()
        assert sorted(row["symbol"] for row in rows) == ["AAPL", "APC.DE", "APPLX"]
        market_data.CACHE.clear()
        del provider.routes["search-name"]
        rows = client.get("/api/v1/dashboard/search?q=aapl", headers=auth_headers).json()
        assert [row["symbol"] for row in rows] == ["AAPL"]

    @pytest.mark.parametrize(
        "path", ["/api/v1/dashboard/search?q=apple", "/api/v1/market/lists/magnificent-7"]
    )
    def test_a_spent_allowance_is_the_reason_given(self, client, auth_headers, path):
        from app.core.budget import BUDGET, free_share

        BUDGET.refresh(free_share())
        response = client.get(path, headers=auth_headers)
        assert response.status_code == 503
        assert "allowance for free accounts" in response.json()["detail"]
