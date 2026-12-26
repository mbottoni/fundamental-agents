"""
Data Gathering Agent
====================
Fetches everything the analysis pipeline needs from Financial Modeling Prep
and NewsAPI.

Two things matter here beyond the raw fetching:

* **Concurrency.** An analysis needs 20 or more separate responses. Issued serially
  they dominate the runtime of the whole pipeline, so they are fanned out
  across a small thread pool.
* **Shared transport.** Retries, backoff and caching live in
  `app/core/market_data.py`, so the pipeline and the interactive endpoints
  behave identically against the provider's quota.
"""

import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any, Callable, Optional

from ..core.config import settings
from ..core.market_data import (
    _MISS,
    PLAN_RESTRICTED,
    TTL_NEWS,
    TTL_PRICES,
    TTL_PROFILE,
    TTL_STATEMENTS,
    MarketDataClient,
    cache_key,
    identify,
)
from ..core.usage import USAGE

logger = logging.getLogger("stock_analyzer.agents.data_gathering")

NEWS_URL = "https://newsapi.org/v2/everything"

# Why a ticker could not be gathered, in `raw_data["unavailable"]`. The first
# three are facts about the ticker and will be the same on the next attempt;
# the last is a fact about the moment.
UNKNOWN_TICKER = "unknown_ticker"
NO_STATEMENTS = "no_statements"
NOT_IN_PLAN = "not_in_plan"
PROVIDER_ERROR = "provider_error"

# Retained as module-level names so existing callers and tests keep working.
STATEMENT_TTL = TTL_STATEMENTS
PROFILE_TTL = TTL_PROFILE
PRICE_TTL = TTL_PRICES
NEWS_TTL = TTL_NEWS


class DataGatheringAgent:
    """Gathers raw financial data from external APIs for a given ticker."""

    # Three years covers the longest window any agent needs (200-day SMA,
    # 52-week range, 1-year risk statistics) without pulling decades of bars.
    PRICE_HISTORY_YEARS = 3
    # Market proxy used to regress beta.
    BENCHMARK_TICKER = "SPY"

    MAX_WORKERS = 8

    # Peer ratios cost one request each, so the group is capped. Peers overlap
    # heavily between companies, so the cache absorbs most of the repeat cost.
    MAX_PEERS = 5
    # How many listed peers may be asked about in the search for MAX_PEERS the
    # plan will price. Refusals are cached for a day, so the worst case (a list
    # the plan covers almost none of) is paid once per process, not per
    # analysis.
    MAX_PEER_REQUESTS = 10
    # Sector snapshots are only published for trading days; how many days back
    # to look before giving up.
    MAX_TRADING_DAY_LOOKBACK = 5

    def __init__(self, use_cache: bool = True) -> None:
        self.news_api_key = settings.NEWS_API_KEY
        self.use_cache = use_cache
        self.client = MarketDataClient(use_cache=use_cache, limited=False)

    # ── HTTP ──────────────────────────────────────────────────

    def _fmp_get(
        self,
        endpoint: str,
        params: Optional[dict[str, str]] = None,
        ttl: float = STATEMENT_TTL,
    ) -> Any:
        """GET from the Financial Modeling Prep /stable API, via the cache."""
        return self.client.get(endpoint, params, ttl)

    # ── individual datasets ───────────────────────────────────

    def _price_window(self) -> dict[str, str]:
        """Date range parameters for the price history request."""
        today = date.today()
        start = today - timedelta(days=365 * self.PRICE_HISTORY_YEARS)
        return {"from": start.isoformat(), "to": today.isoformat()}

    def get_financial_statements(self, ticker: str) -> dict[str, Any]:
        """Fetch income statement, balance sheet, and cash flow statement."""
        params = {"symbol": ticker}
        return {
            "income_statement": self._fmp_get("income-statement", params) or [],
            "balance_sheet": self._fmp_get("balance-sheet-statement", params) or [],
            "cash_flow": self._fmp_get("cash-flow-statement", params) or [],
        }

    def get_stock_price_history(self, ticker: str) -> list[dict]:
        """Fetch historical daily stock prices over the analysis window."""
        # The /stable API returns a flat list of price records directly.
        data = self._fmp_get(
            "historical-price-eod/full",
            {"symbol": ticker, **self._price_window()},
            ttl=PRICE_TTL,
        )
        return data if isinstance(data, list) else []

    def get_benchmark_prices(self) -> list[dict]:
        """Fetch price history for the market benchmark, used to regress beta."""
        return self.get_stock_price_history(self.BENCHMARK_TICKER)

    def get_company_profile(self, ticker: str) -> Optional[dict]:
        """Fetch the company profile (includes beta, market cap, etc.)."""
        data = self._fmp_get("profile", {"symbol": ticker}, ttl=PROFILE_TTL)
        if data and isinstance(data, list):
            return data[0]
        return None

    @staticmethod
    def _why_missing(response: Any, when_empty: str) -> str:
        """
        Classify a response that did not carry what was asked for.

        The three look alike to a caller that only tests for truth, and call
        for different things: a refusal and an empty answer will be the same
        tomorrow, a failed request may not be.
        """
        if response is PLAN_RESTRICTED:
            return NOT_IN_PLAN
        if response is None:
            return PROVIDER_ERROR
        return when_empty

    def get_news(self, ticker: str, company_name: Optional[str] = None) -> list[dict]:
        """
        Fetch recent news articles from NewsAPI.

        Querying the bare ticker returns mostly unrelated articles for short
        symbols (F, A, IT), so the company name is included when known.
        Without a key there is no news source, and no request is made.
        """
        if not self.news_api_key:
            return []

        if company_name:
            query = f'"{company_name}" OR "{ticker}"'
        else:
            query = ticker

        # NewsAPI is not an FMP endpoint, so it is cached by hand against the
        # same backend rather than going through MarketDataClient.get.
        key = cache_key("newsapi", {"q": query})
        if self.use_cache:
            cached = self.client.cache.get(key)
            if cached is not _MISS:
                USAGE.add(*identify(NEWS_URL), "cache_hits")
                return cached

        articles = self.client.request(
            NEWS_URL,
            {
                "q": query,
                "apiKey": self.news_api_key,
                "sortBy": "publishedAt",
                "pageSize": "20",
                "language": "en",
            },
            "NewsAPI",
        )
        result = (articles or {}).get("articles", []) if isinstance(articles, dict) else []

        if self.use_cache and result:
            self.client.cache.set(key, result, NEWS_TTL)
        return result

    def get_revenue_segments(self, ticker: str) -> dict[str, Any]:
        """Fetch revenue segmentation (by product/geography) from FMP."""
        params = {"symbol": ticker, "period": "annual"}
        return {
            "product": self._fmp_get("revenue-product-segmentation", params) or [],
            "geographic": self._fmp_get("revenue-geographic-segmentation", params) or [],
        }

    def get_ttm_metrics(self, ticker: str) -> dict[str, Any]:
        """
        Fetch trailing-twelve-month ratios and key metrics.

        Annual statements can be fifteen months stale by the time they are the
        latest filing, which makes a P/E computed from them describe a company
        that no longer exists.
        """
        params = {"symbol": ticker}
        ratios = self._fmp_get("ratios-ttm", params, ttl=PROFILE_TTL)
        key_metrics = self._fmp_get("key-metrics-ttm", params, ttl=PROFILE_TTL)
        return {
            "ratios": ratios[0] if isinstance(ratios, list) and ratios else {},
            "key_metrics": key_metrics[0] if isinstance(key_metrics, list) and key_metrics else {},
        }

    # The current plan caps this endpoint's `limit` at 5 and rejects anything
    # larger with a plain-text error rather than a smaller result set.
    EARNINGS_LIMIT = 5

    def get_earnings(self, ticker: str) -> list[dict]:
        """Fetch the earnings calendar: upcoming dates and recent surprises."""
        data = self._fmp_get(
            "earnings", {"symbol": ticker, "limit": str(self.EARNINGS_LIMIT)}, ttl=PROFILE_TTL
        )
        return data if isinstance(data, list) else []

    @staticmethod
    def _listing_rank(symbol: str) -> int:
        """
        How likely the plan is to price a listing: lower is likelier.

        The provider's peer lists mix US exchange listings with foreign ones
        (`066570.KS`) and over-the-counter shares of foreign companies
        (`SSNLF`, `NSRGY`), and the current plan answered 402 for every one of
        the last two kinds that was tried. It refuses many US listings as well
        (which ones cannot be told from the symbol), so this is not a test of
        coverage. It only orders the attempts: nothing is skipped on the
        strength of its name, and a wider plan is used as soon as it exists.
        """
        if "." in symbol:
            return 2
        if len(symbol) == 5 and symbol[-1] in "FY":
            return 1
        return 0

    @classmethod
    def rank_peers(cls, peers: list[dict], company_market_cap: Optional[float]) -> list[dict]:
        """
        Order listed peers by which to ask about first.

        Listings the plan can price come first, and among those the companies
        nearest the subject's own size: the provider's list is alphabetical, so
        its first five are an accident of spelling (Coca-Cola's would include
        Vita Coco and leave out PepsiCo).
        """

        def size_gap(peer: dict) -> float:
            try:
                cap = float(peer.get("mktCap") or 0)
            except (TypeError, ValueError):
                cap = 0.0
            if cap <= 0:
                return math.inf
            if company_market_cap and company_market_cap > 0:
                return abs(math.log(cap / company_market_cap))
            return -cap  # no reference size: largest first

        # sorted() is stable, so ties keep the provider's order.
        return sorted(peers, key=lambda p: (cls._listing_rank(p["symbol"]), size_gap(p)))

    def get_peers(self, ticker: str, company_market_cap: Optional[float] = None) -> list[dict]:
        """
        Fetch comparable companies, ordered by which to price first.

        A multiple only means something next to the multiples of similar
        businesses, so this is what makes the relative valuation possible.
        The whole list is returned: which of them can be priced is only known
        by asking (`price_peers`).
        """
        data = self._fmp_get("stock-peers", {"symbol": ticker}, ttl=PROFILE_TTL)
        if not isinstance(data, list):
            return []
        peers = [
            p for p in data if isinstance(p, dict) and p.get("symbol") and p["symbol"] != ticker
        ]
        return self.rank_peers(peers, company_market_cap)

    def price_peers(self, symbols: list[str]) -> dict[str, Any]:
        """
        Fetch TTM ratios for peers, in order, until MAX_PEERS have them.

        The company itself is measured with the same endpoint, so the
        comparison is like for like rather than provider-computed figures set
        against ones we derived ourselves.

        A peer the plan refuses is replaced by the next one down the list
        instead of leaving a hole in the group. Each round asks only for as
        many as are still missing, so a list that prices straight away costs
        MAX_PEERS requests and no more.
        """
        ratios: dict[str, dict] = {}
        restricted: list[str] = []
        unavailable: list[str] = []
        queue = list(symbols)[: self.MAX_PEER_REQUESTS]

        while queue and len(ratios) < self.MAX_PEERS:
            wanted = self.MAX_PEERS - len(ratios)
            batch, queue = queue[:wanted], queue[wanted:]
            with ThreadPoolExecutor(max_workers=min(len(batch), self.MAX_WORKERS)) as pool:
                futures = {
                    symbol: pool.submit(
                        self._fmp_get, "ratios-ttm", {"symbol": symbol}, PROFILE_TTL
                    )
                    for symbol in batch
                }
                for symbol, future in futures.items():
                    try:
                        payload = future.result()
                    except Exception as e:
                        logger.warning("Peer ratios failed for %s: %s", symbol, e)
                        unavailable.append(symbol)
                        continue
                    if payload is PLAN_RESTRICTED:
                        restricted.append(symbol)
                    elif isinstance(payload, list) and payload and isinstance(payload[0], dict):
                        ratios[symbol] = payload[0]
                    else:
                        unavailable.append(symbol)

        return {"ratios": ratios, "restricted": restricted, "unavailable": unavailable}

    def get_peer_ratios(self, symbols: list[str]) -> dict[str, dict]:
        """TTM ratios for the peers that could be priced. See `price_peers`."""
        return self.price_peers(symbols)["ratios"]

    def get_sector_valuation(
        self, sector: Optional[str], industry: Optional[str], exchange: Optional[str]
    ) -> dict[str, Any]:
        """
        Fetch sector and industry P/E snapshots.

        Snapshots exist only for trading days, so recent dates are tried in
        turn — asking for a Sunday returns an empty list.
        """
        if not exchange or not (sector or industry):
            return {}

        result: dict[str, Any] = {"sector": sector, "industry": industry}
        day = date.today()
        for _ in range(self.MAX_TRADING_DAY_LOOKBACK):
            params = {"date": day.isoformat(), "exchange": exchange}
            sector_rows = (
                self._fmp_get("sector-pe-snapshot", {**params, "sector": sector}, ttl=PROFILE_TTL)
                if sector
                else None
            )
            industry_rows = (
                self._fmp_get(
                    "industry-pe-snapshot", {**params, "industry": industry}, ttl=PROFILE_TTL
                )
                if industry
                else None
            )

            sector_pe = self._first_pe(sector_rows)
            industry_pe = self._first_pe(industry_rows)
            if sector_pe is not None or industry_pe is not None:
                result.update(
                    {"sector_pe": sector_pe, "industry_pe": industry_pe, "date": day.isoformat()}
                )
                return result
            day -= timedelta(days=1)

        logger.info("No sector or industry P/E snapshot found for %s", exchange)
        return result

    @staticmethod
    def _first_pe(rows: Any) -> Optional[float]:
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            try:
                pe = rows[0].get("pe")
                return float(pe) if pe is not None else None
            except (TypeError, ValueError):
                return None
        return None

    def get_dividend_history(self, ticker: str) -> list[dict]:
        """Fetch historical dividend payouts."""
        # The /stable API serves these from `dividends`; the old
        # historical-price-eod/dividend path 404s.
        data = self._fmp_get("dividends", {"symbol": ticker})
        if isinstance(data, list):
            return data[:20]  # last 20 dividends
        return []

    # ── main entry point ──────────────────────────────────────

    def run(self, ticker: str) -> dict[str, Any]:
        """
        Run all data gathering tasks for a ticker, concurrently.

        Two requests go first, one after the other. The profile, because the
        news query is materially better with the company name in it; then the
        income statement, because the analysis cannot proceed without either
        and a ticker that lacks them (mistyped, a fund, outside the plan) is
        the common way for an analysis to fail. Finding that out costs two
        requests; finding it out after the fan-out cost eighteen.
        """
        logger.info("Starting data gathering for %s", ticker)
        started = time.monotonic()
        params = {"symbol": ticker}

        profile_response = self._fmp_get("profile", params, ttl=PROFILE_TTL)
        profile = (
            profile_response[0]
            if isinstance(profile_response, list)
            and profile_response
            and isinstance(profile_response[0], dict)
            else None
        )
        if profile is None:
            return self._unavailable(
                ticker, None, self._why_missing(profile_response, UNKNOWN_TICKER)
            )

        income_statement = self._fmp_get("income-statement", params)
        if not (isinstance(income_statement, list) and income_statement):
            return self._unavailable(
                ticker, profile, self._why_missing(income_statement, NO_STATEMENTS)
            )

        company_name = profile.get("companyName")
        segment_params = {"symbol": ticker, "period": "annual"}
        tasks: dict[str, Callable[[], Any]] = {
            "balance_sheet": lambda: self._fmp_get("balance-sheet-statement", params),
            "cash_flow": lambda: self._fmp_get("cash-flow-statement", params),
            "prices": lambda: self.get_stock_price_history(ticker),
            "benchmark_prices": self.get_benchmark_prices,
            "news": lambda: self.get_news(ticker, company_name),
            "revenue_product": lambda: self._fmp_get(
                "revenue-product-segmentation", segment_params
            ),
            "revenue_geographic": lambda: self._fmp_get(
                "revenue-geographic-segmentation", segment_params
            ),
            "dividend_history": lambda: self.get_dividend_history(ticker),
            "ttm": lambda: self.get_ttm_metrics(ticker),
            "earnings": lambda: self.get_earnings(ticker),
            "peers": lambda: self.get_peers(ticker, profile.get("marketCap")),
            "sector_valuation": lambda: self.get_sector_valuation(
                profile.get("sector"),
                profile.get("industry"),
                profile.get("exchange"),
            ),
        }

        results: dict[str, Any] = {"income_statement": income_statement}
        with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as pool:
            futures = {key: pool.submit(task) for key, task in tasks.items()}
            for key, future in futures.items():
                try:
                    results[key] = future.result()
                except Exception as e:  # a single dataset must not sink the run
                    logger.error("Data gathering task '%s' failed: %s", key, e, exc_info=True)
                    results[key] = None

        # Second wave: peer ratios can only be requested once the peer list is
        # known. Still concurrent, just necessarily after the list arrives.
        listed_peers = results.get("peers") or []
        priced = self.price_peers([p["symbol"] for p in listed_peers])
        peer_ratios = priced["ratios"]
        if priced["restricted"] or priced["unavailable"]:
            # Said out loud because nothing downstream fails: an analysis with
            # no peers completes and looks like any other.
            logger.log(
                logging.INFO if len(peer_ratios) >= self.MAX_PEERS else logging.WARNING,
                "Peers for %s: %d listed, %d priced, %d not in the provider plan (%s), "
                "%d without data (%s)",
                ticker,
                len(listed_peers),
                len(peer_ratios),
                len(priced["restricted"]),
                ", ".join(priced["restricted"]) or "none",
                len(priced["unavailable"]),
                ", ".join(priced["unavailable"]) or "none",
            )

        payload = self._payload(ticker, profile, results, listed_peers, priced)
        logger.info(
            "Data gathering complete for %s in %.1fs: profile=found, prices=%d, benchmark=%d, "
            "news=%d, divs=%d, peers=%d",
            ticker,
            time.monotonic() - started,
            len(payload["prices"]),
            len(payload["benchmark_prices"]),
            len(payload["news"]),
            len(payload["dividend_history"]),
            len(peer_ratios),
        )
        return payload

    def _unavailable(self, ticker: str, profile: Optional[dict], reason: str) -> dict[str, Any]:
        """The payload for a ticker that was given up on before the fan-out."""
        logger.warning(
            "Data gathering for %s stopped before the fan-out: %s (profile %s)",
            ticker,
            reason,
            "found" if profile else "missing",
        )
        payload = self._payload(ticker, profile, {}, [], None)
        payload["unavailable"] = reason
        return payload

    @staticmethod
    def _payload(
        ticker: str,
        profile: Optional[dict],
        results: dict[str, Any],
        listed_peers: list[dict],
        priced: Optional[dict[str, Any]],
    ) -> dict[str, Any]:
        """Every dataset under its key, empty where nothing came back."""
        priced = priced or {"ratios": {}, "restricted": [], "unavailable": []}
        peer_ratios = priced["ratios"]
        return {
            "ticker": ticker,
            # None when everything needed was found; otherwise why it was not.
            "unavailable": None,
            "financials": {
                "income_statement": results.get("income_statement") or [],
                "balance_sheet": results.get("balance_sheet") or [],
                "cash_flow": results.get("cash_flow") or [],
            },
            "prices": results.get("prices") or [],
            "benchmark_prices": results.get("benchmark_prices") or [],
            "profile": profile,
            "news": results.get("news") or [],
            # "No source" and "no articles found" are different things to tell
            # a reader, and look the same in the list above.
            "news_enabled": bool(settings.NEWS_API_KEY),
            "revenue_segments": {
                "product": results.get("revenue_product") or [],
                "geographic": results.get("revenue_geographic") or [],
            },
            "dividend_history": results.get("dividend_history") or [],
            "ttm": results.get("ttm") or {},
            "earnings": results.get("earnings") or [],
            "peers": {
                "companies": [p for p in listed_peers if p["symbol"] in peer_ratios],
                "ratios": peer_ratios,
                "listed": len(listed_peers),
                "restricted": priced["restricted"],
                "unavailable": priced["unavailable"],
            },
            "sector_valuation": results.get("sector_valuation") or {},
        }
