"""
Fetching company financials from the SEC (EDGAR).

Free, with no key, and free to reuse with the SEC named as the source. In
return the SEC asks automated clients to say who they are, with a contact, and
to stay under 10 requests a second. So:

* without `SEC_CONTACT_EMAIL` nothing is sent;
* the contact goes only in the User-Agent of requests to the two SEC hosts, and
  redirects are not followed, so it cannot reach another one;
* requests are spaced out, and a refusal (403 or 429) is never retried: it
  usually means slow down, and more requests can lead to a block. Nothing more
  is sent for a while either, because the next user's request would be one.
"""

import logging
import threading
import time
from dataclasses import asdict
from typing import Any, Optional

import httpx

from .config import settings
from .market_data import _MISS, CACHE, CacheBackend
from .sec_statements import Statements, build_statements
from .usage import USAGE

logger = logging.getLogger("stock_analyzer.sec")

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

# Filings come a few times a year, and the SEC updates the ticker list only
# now and then.
TTL_STATEMENTS = 24 * 60 * 60
TTL_TICKERS = 24 * 60 * 60
# The limit is 10 a second for everything we run, and the API and the worker
# are separate processes. Four a second each stays under it.
MIN_INTERVAL_SECONDS = 0.25
MAX_ATTEMPTS = 3
# After a refusal, how long this process sends nothing.
PAUSE_SECONDS = 15 * 60
BACKOFF_BASE_SECONDS = 0.5
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# Part of the cache key: raise it when build_statements changes what it
# returns, so results of the old code are not used.
FORMAT = 6


class SecNotConfigured(Exception):
    """There is no contact address, so nothing may be requested."""


class SecUnavailable(Exception):
    """The SEC did not answer usefully. Says nothing about the company."""


class _Pace:
    """Spaces requests out, across all the threads of this process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next = 0.0
        self._paused_until = 0.0

    def pause(self) -> None:
        self._paused_until = time.monotonic() + PAUSE_SECONDS

    @property
    def paused(self) -> bool:
        return time.monotonic() < self._paused_until

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + MIN_INTERVAL_SECONDS
        if start > now:
            time.sleep(start - now)


_PACE = _Pace()


class SecClient:
    def __init__(self, cache: Optional[CacheBackend] = None) -> None:
        self._cache = cache if cache is not None else CACHE

    def _get(self, url: str, endpoint: str) -> Optional[Any]:
        """GET JSON. None for a 404; SecUnavailable for anything else."""
        contact = settings.SEC_CONTACT_EMAIL.strip()
        if not contact:
            raise SecNotConfigured("SEC_CONTACT_EMAIL is not set.")
        headers = {"User-Agent": f"StockAnalyzer {contact}", "Accept-Encoding": "gzip, deflate"}

        problem = ""
        for attempt in range(MAX_ATTEMPTS):
            if attempt:
                time.sleep(BACKOFF_BASE_SECONDS * 2 ** (attempt - 1))
            _PACE.wait()
            # After the wait: another thread may have been refused meanwhile.
            if _PACE.paused:
                raise SecUnavailable(f"{endpoint}: paused after a refusal")
            USAGE.add("sec", endpoint, "requests")
            try:
                response = httpx.get(
                    url, headers=headers, timeout=TIMEOUT, follow_redirects=False
                )
            except httpx.RequestError as e:
                USAGE.add("sec", endpoint, "errors")
                problem = type(e).__name__
                continue

            status = response.status_code
            if status == 404:
                return None
            if status == 200:
                try:
                    return response.json()
                except ValueError:
                    USAGE.add("sec", endpoint, "errors")
                    raise SecUnavailable(f"{endpoint}: the answer was not JSON") from None
            problem = f"HTTP {status}"
            if status in (403, 429):
                USAGE.add("sec", endpoint, "throttled")
                _PACE.pause()
                break
            USAGE.add("sec", endpoint, "errors")
            if status < 500:
                break

        # Never the request or its headers: they hold the contact address.
        logger.error("SEC %s failed: %s", endpoint, problem)
        raise SecUnavailable(f"{endpoint}: {problem}")

    def company_number(self, ticker: str) -> Optional[int]:
        """The SEC's number (CIK) for a ticker, or None if it lists no such one."""
        key = "sec:tickers"
        tickers = self._cache.get(key)
        if tickers is _MISS:
            rows = self._get(TICKERS_URL, "company_tickers")
            if not isinstance(rows, dict) or not rows:
                raise SecUnavailable("company_tickers: the list was empty")
            tickers = {row["ticker"].upper(): row["cik_str"] for row in rows.values()}
            self._cache.set(key, tickers, TTL_TICKERS)
        # Share classes: the SEC writes BRK-B where most write BRK.B.
        return tickers.get(ticker.strip().upper().replace(".", "-"))

    def statements(self, ticker: str) -> Optional[Statements]:
        """
        Annual statements, or None if the SEC has none for this ticker.

        None is a fact about the ticker (a fund, or not a company that files
        with the SEC). A failed request is SecUnavailable, never None.
        """
        number = self.company_number(ticker)
        if number is None:
            return None

        # What is kept is the result: the raw answer can be several megabytes.
        key = f"sec:statements:{FORMAT}:{number}"
        cached = self._cache.get(key)
        if cached is not _MISS:
            USAGE.add("sec", "companyfacts", "cache_hits")
            return Statements(**cached) if cached else None

        facts = self._get(FACTS_URL.format(cik=number), "companyfacts")
        found = build_statements(facts) if isinstance(facts, dict) else Statements()
        usable = bool(found.income_statement)
        self._cache.set(key, asdict(found) if usable else {}, TTL_STATEMENTS)
        return found if usable else None


client = SecClient()
