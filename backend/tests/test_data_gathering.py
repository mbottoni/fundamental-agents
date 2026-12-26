"""
Tests for the data gathering agent: caching, retries, and concurrent fetching.

All HTTP is stubbed — these assert on how the agent calls the network, not on
what the providers return.
"""

import httpx
import pytest

from app.agents import data_gathering_agent as module
from app.agents.data_gathering_agent import DataGatheringAgent
from app.core import market_data


@pytest.fixture(autouse=True)
def clear_cache():
    """The response cache is process-wide; isolate every test from the last."""
    market_data.CACHE.clear()
    yield
    market_data.CACHE.clear()


@pytest.fixture(autouse=True)
def no_backoff_sleep(monkeypatch):
    """Keep retry backoff out of the test runtime without patching time itself."""
    monkeypatch.setattr(market_data, "BACKOFF_BASE_SECONDS", 0)


class FakeHTTP:
    """Records requests and replays queued responses."""

    def __init__(self, default=None):
        self.calls: list[tuple[str, dict]] = []
        self.default = default if default is not None else []
        self.queues: dict[str, list] = {}

    def queue(self, url_fragment: str, responses: list):
        self.queues[url_fragment] = list(responses)

    def __call__(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        request = httpx.Request("GET", url)
        for fragment, queued in self.queues.items():
            if fragment in url and queued:
                item = queued.pop(0)
                if isinstance(item, int):
                    return httpx.Response(item, json={}, request=request)
                return httpx.Response(200, json=item, request=request)
        return httpx.Response(200, json=self.default, request=request)

    def urls_containing(self, fragment: str) -> list[str]:
        return [url for url, _ in self.calls if fragment in url]


@pytest.fixture
def http(monkeypatch) -> FakeHTTP:
    fake = FakeHTTP()
    monkeypatch.setattr(market_data.httpx, "get", fake)
    return fake


class TestCaching:
    def test_repeated_requests_hit_the_network_once(self, http):
        agent = DataGatheringAgent()
        agent.get_company_profile("AAPL")
        agent.get_company_profile("AAPL")
        agent.get_company_profile("AAPL")
        assert len(http.urls_containing("profile")) == 1

    def test_different_tickers_are_cached_separately(self, http):
        agent = DataGatheringAgent()
        agent.get_company_profile("AAPL")
        agent.get_company_profile("MSFT")
        assert len(http.urls_containing("profile")) == 2

    def test_cache_can_be_disabled(self, http):
        agent = DataGatheringAgent(use_cache=False)
        agent.get_company_profile("AAPL")
        agent.get_company_profile("AAPL")
        assert len(http.urls_containing("profile")) == 2

    def test_failed_responses_are_not_cached(self, http):
        """A transient outage must not be frozen in for the whole TTL."""
        http.queue("profile", [500, 500, 500, [{"companyName": "Apple"}]])
        agent = DataGatheringAgent()

        assert agent.get_company_profile("AAPL") is None
        assert agent.get_company_profile("AAPL") == {"companyName": "Apple"}

    def test_expired_entries_are_refetched(self, http, monkeypatch):
        agent = DataGatheringAgent()
        agent.get_company_profile("AAPL")

        # Jump past the profile TTL.
        real_monotonic = market_data.time.monotonic
        monkeypatch.setattr(
            market_data.time, "monotonic", lambda: real_monotonic() + module.PROFILE_TTL + 1
        )
        agent.get_company_profile("AAPL")
        assert len(http.urls_containing("profile")) == 2


class TestRetries:
    def test_throttling_is_retried(self, http):
        http.queue("profile", [429, 429, [{"companyName": "Apple"}]])
        agent = DataGatheringAgent()

        assert agent.get_company_profile("AAPL") == {"companyName": "Apple"}
        assert len(http.urls_containing("profile")) == 3

    def test_server_errors_are_retried(self, http):
        http.queue("profile", [503, [{"companyName": "Apple"}]])
        agent = DataGatheringAgent()

        assert agent.get_company_profile("AAPL") == {"companyName": "Apple"}

    def test_client_errors_fail_fast(self, http):
        """A bad symbol or revoked key will not fix itself on retry."""
        http.queue("profile", [404, 404, 404])
        agent = DataGatheringAgent()

        assert agent.get_company_profile("BADTICKER") is None
        assert len(http.urls_containing("profile")) == 1

    def test_retries_are_bounded(self, http):
        http.queue("profile", [500] * 10)
        agent = DataGatheringAgent()

        assert agent.get_company_profile("AAPL") is None
        assert len(http.urls_containing("profile")) == market_data.MAX_RETRIES

    def test_connection_errors_are_retried(self, monkeypatch):
        attempts = {"count": 0}

        def flaky(url, params=None, timeout=None):
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise httpx.ConnectError("boom")
            return httpx.Response(
                200, json=[{"companyName": "Apple"}], request=httpx.Request("GET", url)
            )

        monkeypatch.setattr(market_data.httpx, "get", flaky)
        assert DataGatheringAgent().get_company_profile("AAPL") == {"companyName": "Apple"}
        assert attempts["count"] == 3


class TestRun:
    @pytest.fixture(autouse=True)
    def analysable(self, http):
        """The two answers a run needs before it asks for anything else."""
        http.queue("profile", [[{"companyName": "Apple Inc."}]])
        http.queue("income-statement", [[{"revenue": 1}]])

    def test_payload_has_every_dataset(self, http):
        result = DataGatheringAgent().run("AAPL")

        for key in (
            "ticker",
            "financials",
            "prices",
            "benchmark_prices",
            "profile",
            "news",
            "revenue_segments",
            "dividend_history",
        ):
            assert key in result
        for key in ("income_statement", "balance_sheet", "cash_flow"):
            assert key in result["financials"]

    def test_price_requests_are_date_bounded(self, http):
        DataGatheringAgent().run("AAPL")
        price_calls = [params for url, params in http.calls if "historical-price-eod/full" in url]
        assert price_calls
        assert all("from" in params and "to" in params for params in price_calls)

    def test_benchmark_prices_are_fetched(self, http):
        DataGatheringAgent().run("AAPL")
        symbols = {
            params.get("symbol") for url, params in http.calls if "historical-price-eod/full" in url
        }
        assert DataGatheringAgent.BENCHMARK_TICKER in symbols

    def test_news_query_uses_the_company_name(self, http):
        http.queue("profile", [[{"companyName": "Ford Motor Company"}]])
        DataGatheringAgent().run("F")

        news_params = [params for url, params in http.calls if "newsapi" in url]
        assert news_params
        assert "Ford Motor Company" in news_params[0]["q"]

    def test_news_falls_back_to_the_ticker_alone(self, http):
        http.queue("profile", [[{"marketCap": 1e9}]])  # found, but unnamed
        DataGatheringAgent().run("AAPL")

        news_params = [params for url, params in http.calls if "newsapi" in url]
        assert news_params[0]["q"] == "AAPL"

    def test_one_failing_dataset_does_not_sink_the_run(self, monkeypatch, http):
        def explode(*args, **kwargs):
            raise RuntimeError("dividend service is down")

        monkeypatch.setattr(DataGatheringAgent, "get_dividend_history", explode)
        result = DataGatheringAgent().run("AAPL")

        assert result["dividend_history"] == []
        assert "financials" in result

    def test_datasets_are_fetched_concurrently(self, monkeypatch):
        """After the first two, the requests should overlap, not run end to end."""
        import threading

        in_flight = {"current": 0, "peak": 0}
        lock = threading.Lock()
        barrier_delay = 0.05

        def slow_get(url, params=None, timeout=None):
            with lock:
                in_flight["current"] += 1
                in_flight["peak"] = max(in_flight["peak"], in_flight["current"])
            import time as real_time

            real_time.sleep(barrier_delay)
            with lock:
                in_flight["current"] -= 1
            found = "profile" in url or "income-statement" in url
            return httpx.Response(
                200, json=[{"revenue": 1}] if found else [], request=httpx.Request("GET", url)
            )

        monkeypatch.setattr(market_data.httpx, "get", slow_get)
        DataGatheringAgent(use_cache=False).run("AAPL")

        assert in_flight["peak"] > 1


class PeerProvider:
    """
    A provider that lists peers and prices only some of them.

    Refused symbols get the answer the real one gives for a listing outside
    the plan: HTTP 402 with a plain-text body.
    """

    def __init__(
        self, listed: list[dict], refused: set[str] = frozenset(), empty: set[str] = frozenset()
    ):
        self.listed = listed
        self.refused = set(refused)
        self.empty = set(empty)
        self.ratio_requests: list[str] = []

    def __call__(self, url, params=None, timeout=None):
        request = httpx.Request("GET", url)
        symbol = (params or {}).get("symbol")
        if "stock-peers" in url:
            return httpx.Response(200, json=self.listed, request=request)
        if "ratios-ttm" in url:
            self.ratio_requests.append(symbol)
            if symbol in self.refused:
                return httpx.Response(
                    402,
                    text="Premium Query Parameter: 'Special Endpoint : This value set for "
                    "'symbol' is not available under your current subscription",
                    request=request,
                )
            if symbol in self.empty:
                return httpx.Response(200, json=[], request=request)
            return httpx.Response(
                200, json=[{"symbol": symbol, "priceToEarningsRatioTTM": 20.0}], request=request
            )
        if "profile" in url:
            return httpx.Response(
                200, json=[{"companyName": "Subject Inc.", "marketCap": 300e9}], request=request
            )
        if "income-statement" in url:
            return httpx.Response(200, json=[{"revenue": 1}], request=request)
        return httpx.Response(200, json=[], request=request)


def peer(symbol: str, cap_billions: float = 10.0) -> dict:
    return {"symbol": symbol, "companyName": f"{symbol} Corp", "mktCap": cap_billions * 1e9}


# What the provider returned for AAPL on 2026-11-27: alphabetical, and nine of
# the ten are listings the plan answers 402 for.
AAPL_PEERS = [
    peer("002241.SZ", 77.4),
    peer("066570.KS", 23500.5),
    peer("300857.SZ", 67.7),
    peer("300866.SZ", 60.0),
    peer("603296.SS", 96.2),
    peer("688036.SS", 67.5),
    peer("PCRFF", 41.7),
    peer("SONY", 163.0),
    peer("SSNLF", 843.1),
    peer("XIACF", 90.5),
]
AAPL_REFUSED = {p["symbol"] for p in AAPL_PEERS} - {"SONY"}

KO_PEERS = [
    peer("CELH", 7.6),
    peer("COCO", 3.5),
    peer("EMBVF", 20.9),
    peer("FIZZ", 3.5),
    peer("KDP", 48.2),
    peer("MNST", 83.4),
    peer("PEP", 197.1),
    peer("STBFF", 10.1),
    peer("VBL.NS", 1437.2),
    peer("ZVIA", 0.1),
]


class TestPeerOrder:
    def test_us_listings_are_asked_about_before_foreign_ones(self):
        ranked = [p["symbol"] for p in DataGatheringAgent.rank_peers(AAPL_PEERS, 3e12)]
        assert ranked[0] == "SONY"
        # Over-the-counter foreign shares next, exchange-suffixed listings last.
        assert set(ranked[1:4]) == {"PCRFF", "SSNLF", "XIACF"}
        assert all("." in symbol for symbol in ranked[4:])

    def test_the_nearest_in_size_come_first(self):
        """
        The provider's list is alphabetical, so its first five are an accident
        of spelling: Coca-Cola's would include Vita Coco and omit PepsiCo.
        """
        ranked = [p["symbol"] for p in DataGatheringAgent.rank_peers(KO_PEERS, 300e9)]
        assert ranked[:5] == ["PEP", "MNST", "KDP", "CELH", "COCO"]

    def test_size_is_measured_from_the_company_not_from_the_top(self):
        peers = [peer("BIG", 2000), peer("MID", 12), peer("TINY", 0.5)]
        ranked = [p["symbol"] for p in DataGatheringAgent.rank_peers(peers, 10e9)]
        assert ranked == ["MID", "TINY", "BIG"]

    def test_without_a_reference_size_the_largest_come_first(self):
        ranked = [p["symbol"] for p in DataGatheringAgent.rank_peers(KO_PEERS, None)]
        assert ranked[:3] == ["PEP", "MNST", "KDP"]

    def test_a_peer_without_a_market_cap_is_kept_and_asked_last_of_its_kind(self):
        peers = [{"symbol": "NOCAP"}, peer("AAA", 5), {"symbol": "BAD", "mktCap": "n/a"}]
        ranked = [p["symbol"] for p in DataGatheringAgent.rank_peers(peers, 10e9)]
        assert ranked == ["AAA", "NOCAP", "BAD"]

    def test_a_five_letter_us_listing_is_not_mistaken_for_a_foreign_one(self):
        assert DataGatheringAgent._listing_rank("GOOGL") == 0
        assert DataGatheringAgent._listing_rank("NSRGY") == 1
        assert DataGatheringAgent._listing_rank("VBL.NS") == 2

    def test_the_company_is_not_its_own_peer(self, monkeypatch):
        provider = PeerProvider([peer("KO", 300), peer("PEP", 197)])
        monkeypatch.setattr(market_data.httpx, "get", provider)
        assert [p["symbol"] for p in DataGatheringAgent().get_peers("KO")] == ["PEP"]


class TestPeerPricing:
    def test_a_refused_peer_is_replaced_by_the_next_one(self, monkeypatch):
        listed = [peer(s) for s in ("AA", "BB", "CC", "DD", "EE", "FF", "GG")]
        provider = PeerProvider(listed, refused={"BB", "DD"})
        monkeypatch.setattr(market_data.httpx, "get", provider)

        result = DataGatheringAgent().price_peers([p["symbol"] for p in listed])

        assert set(result["ratios"]) == {"AA", "CC", "EE", "FF", "GG"}
        assert result["restricted"] == ["BB", "DD"]
        assert result["unavailable"] == []

    def test_a_list_that_prices_straight_away_costs_five_requests(self, monkeypatch):
        listed = [peer(f"P{i}") for i in range(10)]
        provider = PeerProvider(listed)
        monkeypatch.setattr(market_data.httpx, "get", provider)

        result = DataGatheringAgent().price_peers([p["symbol"] for p in listed])

        assert len(result["ratios"]) == DataGatheringAgent.MAX_PEERS
        assert len(provider.ratio_requests) == DataGatheringAgent.MAX_PEERS

    def test_the_search_is_bounded(self, monkeypatch):
        listed = [peer(f"P{i}") for i in range(25)]
        provider = PeerProvider(listed, refused={p["symbol"] for p in listed})
        monkeypatch.setattr(market_data.httpx, "get", provider)

        result = DataGatheringAgent().price_peers([p["symbol"] for p in listed])

        assert result["ratios"] == {}
        assert len(provider.ratio_requests) == DataGatheringAgent.MAX_PEER_REQUESTS

    def test_a_peer_with_no_figures_is_told_apart_from_a_refused_one(self, monkeypatch):
        listed = [peer("AA"), peer("BB"), peer("CC")]
        provider = PeerProvider(listed, refused={"AA"}, empty={"BB"})
        monkeypatch.setattr(market_data.httpx, "get", provider)

        result = DataGatheringAgent().price_peers(["AA", "BB", "CC"])

        assert result["restricted"] == ["AA"]
        assert result["unavailable"] == ["BB"]
        assert set(result["ratios"]) == {"CC"}

    def test_refusals_are_not_paid_for_twice(self, monkeypatch):
        provider = PeerProvider(AAPL_PEERS, refused=AAPL_REFUSED)
        monkeypatch.setattr(market_data.httpx, "get", provider)
        agent = DataGatheringAgent()
        symbols = [p["symbol"] for p in AAPL_PEERS]

        agent.price_peers(symbols)
        first = len(provider.ratio_requests)
        again = agent.price_peers(symbols)

        assert len(provider.ratio_requests) == first
        assert sorted(again["restricted"]) == sorted(AAPL_REFUSED)


class TestPeersInARun:
    def test_the_one_peer_the_plan_prices_is_found(self, monkeypatch):
        """
        The case that was silently empty: the first five were all refused and
        the search stopped there, three places short of the one that works.
        """
        provider = PeerProvider(AAPL_PEERS, refused=AAPL_REFUSED)
        monkeypatch.setattr(market_data.httpx, "get", provider)

        peers = DataGatheringAgent().run("AAPL")["peers"]

        assert list(peers["ratios"]) == ["SONY"]
        assert [c["symbol"] for c in peers["companies"]] == ["SONY"]
        assert peers["listed"] == 10
        assert sorted(peers["restricted"]) == sorted(AAPL_REFUSED)

    def test_the_peer_group_is_chosen_by_size(self, monkeypatch):
        provider = PeerProvider(KO_PEERS, refused={"EMBVF", "STBFF", "VBL.NS"})
        monkeypatch.setattr(market_data.httpx, "get", provider)

        peers = DataGatheringAgent().run("KO")["peers"]

        assert list(peers["ratios"]) == ["PEP", "MNST", "KDP", "CELH", "COCO"]
        # Five that price are found in the first round; the refused ones are
        # never asked about.
        asked = [s for s in provider.ratio_requests if s != "KO"]  # KO's own ratios aside
        assert len(asked) == 5
        assert peers["restricted"] == []

    def test_unpriced_peers_are_logged(self, monkeypatch, caplog):
        provider = PeerProvider(AAPL_PEERS, refused=AAPL_REFUSED)
        monkeypatch.setattr(market_data.httpx, "get", provider)

        with caplog.at_level("WARNING", logger="stock_analyzer.agents.data_gathering"):
            DataGatheringAgent().run("AAPL")

        messages = [r.getMessage() for r in caplog.records if r.name.endswith("data_gathering")]
        assert any("10 listed, 1 priced, 9 not in the provider plan" in m for m in messages)

    def test_a_full_peer_group_is_not_a_warning(self, monkeypatch, caplog):
        provider = PeerProvider(KO_PEERS)
        monkeypatch.setattr(market_data.httpx, "get", provider)

        with caplog.at_level("WARNING", logger="stock_analyzer.agents.data_gathering"):
            DataGatheringAgent().run("KO")

        assert not [r for r in caplog.records if r.name.endswith("data_gathering")]


class TestStoppingEarly:
    """
    A ticker that cannot be analysed is found out in at most two requests, and
    the payload says why: an empty answer or a refusal will be the same on the
    next attempt, a failed request may not be.
    """

    @staticmethod
    def provider(monkeypatch, answers: dict[str, tuple[int, object]]) -> list[str]:
        """Answer by URL fragment with (status, body); returns the URLs asked for."""
        asked: list[str] = []

        def get(url, params=None, timeout=None):
            asked.append(url.rsplit("/stable/", 1)[-1])
            request = httpx.Request("GET", url)
            for fragment, (status, body) in answers.items():
                if fragment in url:
                    if isinstance(body, str):
                        return httpx.Response(status, text=body, request=request)
                    return httpx.Response(status, json=body, request=request)
            return httpx.Response(200, json=[], request=request)

        monkeypatch.setattr(market_data.httpx, "get", get)
        return asked

    FOUND = (200, [{"companyName": "Subject Inc."}])
    REFUSED = (402, "Premium Query Parameter: not available under your current subscription")

    def test_an_unknown_ticker_costs_one_request(self, monkeypatch):
        asked = self.provider(monkeypatch, {"profile": (200, [])})
        result = DataGatheringAgent().run("AAPLL")
        assert result["unavailable"] == module.UNKNOWN_TICKER
        assert asked == ["profile"]

    def test_a_fund_costs_two_requests(self, monkeypatch):
        asked = self.provider(monkeypatch, {"profile": self.FOUND, "income-statement": (200, [])})
        result = DataGatheringAgent().run("SPY")
        assert result["unavailable"] == module.NO_STATEMENTS
        assert asked == ["profile", "income-statement"]

    def test_a_ticker_outside_the_plan_costs_two_requests(self, monkeypatch):
        """The provider serves a profile for these, so the profile proves nothing."""
        asked = self.provider(
            monkeypatch, {"profile": self.FOUND, "income-statement": self.REFUSED}
        )
        result = DataGatheringAgent().run("MNST")
        assert result["unavailable"] == module.NOT_IN_PLAN
        assert asked == ["profile", "income-statement"]

    @pytest.mark.parametrize("failing", ["profile", "income-statement"])
    def test_an_outage_is_not_a_fact_about_the_ticker(self, monkeypatch, failing):
        answers = {"profile": self.FOUND, "income-statement": (200, [{"revenue": 1}])}
        answers[failing] = (503, {})
        self.provider(monkeypatch, answers)
        assert DataGatheringAgent().run("AAPL")["unavailable"] == module.PROVIDER_ERROR

    def test_the_payload_keeps_its_shape(self, monkeypatch, http):
        http.queue("profile", [[{"companyName": "Apple Inc."}]])
        http.queue("income-statement", [[{"revenue": 1}]])
        complete = DataGatheringAgent().run("AAPL")
        market_data.CACHE.clear()
        self.provider(monkeypatch, {"profile": (200, [])})
        stopped = DataGatheringAgent().run("AAPLL")

        assert complete["unavailable"] is None
        assert stopped.keys() == complete.keys()
        assert stopped["peers"].keys() == complete["peers"].keys()
