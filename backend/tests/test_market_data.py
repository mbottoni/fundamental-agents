"""
Tests for the shared market data client: caching, retries, and concurrency.
"""

import httpx
import pytest

from app.core import market_data
from app.core.market_data import MarketDataClient, TTLCache, cache_key


@pytest.fixture(autouse=True)
def clear_cache():
    market_data.CACHE.clear()
    yield
    market_data.CACHE.clear()


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    monkeypatch.setattr(market_data, "BACKOFF_BASE_SECONDS", 0)


class Recorder:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = list(responses or [])

    def __call__(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        request = httpx.Request("GET", url)
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, int):
                return httpx.Response(item, json={}, request=request)
            return httpx.Response(200, json=item, request=request)
        return httpx.Response(200, json=[{"ok": True}], request=request)


@pytest.fixture
def http(monkeypatch) -> Recorder:
    recorder = Recorder()
    monkeypatch.setattr(market_data.httpx, "get", recorder)
    return recorder


class TestCacheKey:
    def test_api_key_is_never_part_of_the_key(self):
        """Cache keys can end up in logs or Redis; the credential must not."""
        key = cache_key("quote", {"symbol": "AAPL", "apikey": "secret-value"})
        assert "secret-value" not in key
        assert "AAPL" in key

    def test_parameter_order_does_not_matter(self):
        assert cache_key("q", {"a": 1, "b": 2}) == cache_key("q", {"b": 2, "a": 1})

    def test_different_parameters_produce_different_keys(self):
        assert cache_key("quote", {"symbol": "AAPL"}) != cache_key("quote", {"symbol": "MSFT"})


class TestTTLCache:
    def test_entries_expire(self, monkeypatch):
        cache = TTLCache()
        cache.set("k", "v", ttl=10)
        assert cache.get("k") == "v"

        real = market_data.time.monotonic
        monkeypatch.setattr(market_data.time, "monotonic", lambda: real() + 11)
        assert cache.get("k") is market_data._MISS

    def test_eviction_keeps_the_cache_bounded(self):
        cache = TTLCache(maxsize=3)
        for i in range(10):
            cache.set(f"k{i}", i, ttl=60)
        assert len(cache._entries) <= 3

    def test_missing_key_is_a_miss_not_none(self):
        """None is a legitimate cached value, so misses need their own sentinel."""
        cache = TTLCache()
        cache.set("present", None, ttl=60)
        assert cache.get("present") is None
        assert cache.get("absent") is market_data._MISS


class TestClient:
    def test_responses_are_cached(self, http):
        client = MarketDataClient()
        client.get("quote", {"symbol": "AAPL"}, ttl=60)
        client.get("quote", {"symbol": "AAPL"}, ttl=60)
        assert len(http.calls) == 1

    def test_the_api_key_is_sent_but_not_cached(self, http):
        client = MarketDataClient()
        client.get("quote", {"symbol": "AAPL"}, ttl=60)
        assert "apikey" in http.calls[0][1]

    def test_failures_are_not_cached(self, http):
        http.responses = [500, 500, 500, [{"ok": True}]]
        client = MarketDataClient()
        assert client.get("quote", {"symbol": "AAPL"}, ttl=60) is None
        assert client.get("quote", {"symbol": "AAPL"}, ttl=60) == [{"ok": True}]

    def test_throttling_is_retried(self, http):
        http.responses = [429, [{"ok": True}]]
        assert MarketDataClient().get("quote", {}) == [{"ok": True}]
        assert len(http.calls) == 2

    def test_client_errors_fail_fast(self, http):
        http.responses = [404, 404, 404]
        assert MarketDataClient().get("quote", {}) is None
        assert len(http.calls) == 1

    def test_get_many_runs_concurrently(self, monkeypatch):
        import threading
        import time as real_time

        state = {"current": 0, "peak": 0}
        lock = threading.Lock()

        def slow(url, params=None, timeout=None):
            with lock:
                state["current"] += 1
                state["peak"] = max(state["peak"], state["current"])
            real_time.sleep(0.05)
            with lock:
                state["current"] -= 1
            return httpx.Response(200, json=[], request=httpx.Request("GET", url))

        monkeypatch.setattr(market_data.httpx, "get", slow)
        client = MarketDataClient(use_cache=False)
        results = client.get_many(
            {s: (lambda sym=s: client.get("quote", {"symbol": sym})) for s in "ABCDEF"}
        )
        assert len(results) == 6
        assert state["peak"] > 1

    def test_a_restricted_endpoint_is_distinguishable(self, monkeypatch):
        """
        The provider answers out-of-plan endpoints with 200 and a text body, so
        without this they look like a successful empty response.
        """
        monkeypatch.setattr(
            market_data.httpx,
            "get",
            lambda url, params=None, timeout=None: httpx.Response(
                200,
                text="Restricted Endpoint: not available under your current subscription",
                request=httpx.Request("GET", url),
            ),
        )
        result = MarketDataClient(use_cache=False).get("company-screener", {})
        assert result is market_data.PLAN_RESTRICTED
        assert not result  # falsy, so `if not data` guards still work

    def test_a_refusal_is_asked_for_once(self, monkeypatch):
        """
        A refusal will not change until the subscription does, and every
        repeat spends a request from the daily quota to hear it again.
        """
        calls = {"n": 0}

        def restricted(url, params=None, timeout=None):
            calls["n"] += 1
            return httpx.Response(
                200, text="Restricted Endpoint: nope", request=httpx.Request("GET", url)
            )

        monkeypatch.setattr(market_data.httpx, "get", restricted)
        client = MarketDataClient()
        first = client.get("company-screener", {})
        second = client.get("company-screener", {})
        assert calls["n"] == 1
        # Callers test with `is`, so the cached answer has to be the sentinel
        # itself and not whatever it was stored as.
        assert first is market_data.PLAN_RESTRICTED
        assert second is market_data.PLAN_RESTRICTED

    def test_a_refused_symbol_is_a_restriction_not_an_outage(self, monkeypatch):
        """
        A listing outside the plan is answered with HTTP 402, not with the 200
        a restricted endpoint gets. Read as an ordinary client error it comes
        back as None, which is what an outage looks like.
        """
        calls = {"n": 0}

        def payment_required(url, params=None, timeout=None):
            calls["n"] += 1
            return httpx.Response(
                402,
                text="Premium Query Parameter: 'Special Endpoint : This value set for "
                     "'symbol' is not available under your current subscription",
                request=httpx.Request("GET", url),
            )

        monkeypatch.setattr(market_data.httpx, "get", payment_required)
        result = MarketDataClient(use_cache=False).get("ratios-ttm", {"symbol": "066570.KS"})
        assert result is market_data.PLAN_RESTRICTED
        assert calls["n"] == 1  # never retried

    def test_one_refused_symbol_does_not_refuse_the_endpoint(self, monkeypatch):
        def by_symbol(url, params=None, timeout=None):
            request = httpx.Request("GET", url)
            if params["symbol"] == "066570.KS":
                return httpx.Response(402, text="Premium Query Parameter", request=request)
            return httpx.Response(200, json=[{"symbol": params["symbol"]}], request=request)

        monkeypatch.setattr(market_data.httpx, "get", by_symbol)
        client = MarketDataClient()
        assert client.get("ratios-ttm", {"symbol": "066570.KS"}) is market_data.PLAN_RESTRICTED
        assert client.get("ratios-ttm", {"symbol": "SONY"}) == [{"symbol": "SONY"}]

    def test_a_non_json_body_is_a_failure_not_a_crash(self, monkeypatch):
        monkeypatch.setattr(
            market_data.httpx,
            "get",
            lambda url, params=None, timeout=None: httpx.Response(
                200, text="<html>gateway error</html>", request=httpx.Request("GET", url)
            ),
        )
        assert MarketDataClient(use_cache=False).get("quote", {}) is None

    def test_get_many_isolates_failures(self):
        def boom():
            raise RuntimeError("upstream died")

        results = MarketDataClient(use_cache=False).get_many({"ok": lambda: 1, "bad": boom})
        assert results["ok"] == 1
        assert results["bad"] is None
