"""
Tests for counting provider requests.

The count guards a shared daily quota, so the mistakes that matter are the ones
that make it too low: a request that is not counted, or counts that are lost on
their way to the database.
"""

import threading
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy.orm import Session

from app.agents.data_gathering_agent import DataGatheringAgent
from app.core import market_data
from app.core.config import settings
from app.core.market_data import MarketDataClient, identify
from app.core.usage import FIELDS, USAGE, UsageCounter
from app.models.provider_usage import ProviderUsage
from app.services import provider_usage
from app.services.provider_usage import UsageFlusher
from tests.conftest import TestSessionLocal

NOW = datetime(2026, 11, 28, 15, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    market_data.CACHE.clear()
    USAGE.drain()
    monkeypatch.setattr(market_data, "BACKOFF_BASE_SECONDS", 0)
    yield
    market_data.CACHE.clear()
    USAGE.drain()


def row(**counts) -> dict:
    return {**dict.fromkeys(FIELDS, 0), **counts}


def answer(monkeypatch, *responses):
    """Reply with each (status, body) in turn, repeating the last; or raise it."""
    queue = list(responses)

    def get(url, params=None, timeout=None):
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        request = httpx.Request("GET", url)
        if isinstance(item, Exception):
            raise item
        status, body = item
        if isinstance(body, str):
            return httpx.Response(status, text=body, request=request)
        return httpx.Response(status, json=body, request=request)

    monkeypatch.setattr(market_data.httpx, "get", get)


class TestWhatIsCounted:
    def quote(self):
        MarketDataClient().get("quote", {"symbol": "AAPL"})

    def counted(self) -> dict:
        return USAGE.drain()[("fmp", "quote")]

    def test_a_request_and_then_a_cache_hit(self, monkeypatch):
        answer(monkeypatch, (200, [{"price": 1}]))
        self.quote()
        self.quote()
        assert self.counted() == row(requests=1, cache_hits=1)

    def test_every_retry_spends_quota(self, monkeypatch):
        answer(monkeypatch, (429, {}), (503, {}), (200, [{"price": 1}]))
        self.quote()
        assert self.counted() == row(requests=3, throttled=1, errors=1)

    def test_a_request_that_never_got_an_answer_still_counts(self, monkeypatch):
        """It may have reached the provider before the connection was lost."""
        answer(monkeypatch, httpx.ReadTimeout("slow"))
        self.quote()
        assert self.counted() == row(
            requests=market_data.MAX_RETRIES, errors=market_data.MAX_RETRIES
        )

    @pytest.mark.parametrize("status", [200, 402])
    def test_a_refusal_is_counted_apart_from_errors(self, monkeypatch, status):
        answer(monkeypatch, (status, "Premium Query Parameter: not available"))
        self.quote()
        assert self.counted() == row(requests=1, restricted=1)

    def test_a_body_that_is_not_json_is_an_error(self, monkeypatch):
        answer(monkeypatch, (200, "<html>"))
        self.quote()
        assert self.counted() == row(requests=1, errors=1)

    def test_news_does_not_use_the_fmp_quota(self, monkeypatch):
        answer(monkeypatch, (200, {"articles": [{"title": "x"}]}))
        agent = DataGatheringAgent()
        agent.get_news("AAPL", "Apple")
        agent.get_news("AAPL", "Apple")
        assert USAGE.drain() == {("newsapi", "v2/everything"): row(requests=1, cache_hits=1)}

    def test_endpoints_are_named_without_parameters(self):
        base = market_data.FMP_BASE_URL
        assert identify(f"{base}/historical-price-eod/full") == ("fmp", "historical-price-eod/full")
        assert identify("https://newsapi.org/v2/everything?apiKey=secret") == (
            "newsapi", "v2/everything",
        )


class TestCounter:
    def test_concurrent_counts_are_not_lost(self):
        counter = UsageCounter()

        def work():
            for _ in range(2000):
                counter.add("fmp", "quote", "requests")

        threads = [threading.Thread(target=work) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert counter.drain()[("fmp", "quote")]["requests"] == 16000

    def test_draining_empties_it(self):
        counter = UsageCounter()
        counter.add("fmp", "quote", "requests")
        counter.drain()
        assert counter.drain() == {}

    def test_restored_counts_join_newer_ones(self):
        counter = UsageCounter()
        counter.add("fmp", "quote", "requests", 3)
        taken = counter.drain()
        counter.add("fmp", "quote", "requests", 2)
        counter.restore(taken)
        assert counter.drain()[("fmp", "quote")]["requests"] == 5

    def test_a_mistyped_field_is_refused(self):
        with pytest.raises(ValueError):
            UsageCounter().add("fmp", "quote", "request")


class TestStorage:
    def test_counts_are_added_not_replaced(self, db: Session):
        counts = {("fmp", "quote"): row(requests=3, cache_hits=2)}
        provider_usage.store(db, counts, now=NOW)
        provider_usage.store(db, counts, now=NOW + timedelta(minutes=10))
        assert db.query(ProviderUsage).count() == 1
        assert provider_usage.by_endpoint(db, now=NOW) == [
            {"provider": "fmp", "endpoint": "quote", **row(requests=6, cache_hits=4)}
        ]

    def test_the_total_is_one_providers_requests(self, db: Session):
        provider_usage.store(
            db,
            {
                ("fmp", "quote"): row(requests=3, cache_hits=50),
                ("fmp", "profile"): row(requests=4),
                ("newsapi", "v2/everything"): row(requests=9),
            },
            now=NOW,
        )
        assert provider_usage.requests_in_window(db, now=NOW) == 7
        assert provider_usage.requests_in_window(db, "newsapi", now=NOW) == 9

    def test_nothing_recorded_is_zero(self, db: Session):
        assert provider_usage.requests_in_window(db, now=NOW) == 0

    def test_midnight_does_not_reset_the_total(self, db: Session):
        """When the provider's own day ends is not known, so no hour is special."""
        late = datetime(2026, 11, 27, 23, 50, tzinfo=timezone.utc)
        provider_usage.store(db, {("fmp", "quote"): row(requests=5)}, now=late)
        assert provider_usage.requests_in_window(db, now=late + timedelta(minutes=20)) == 5

    def test_the_window_never_leaves_out_the_last_24_hours(self, db: Session):
        """A request made 23h59m ago, early or late in its hour, is still in."""
        for minute in (0, 29, 31, 59):
            made = (NOW - timedelta(hours=24)).replace(minute=minute) + timedelta(minutes=1)
            if made < NOW - timedelta(hours=24):
                continue
            provider_usage.store(db, {("fmp", f"e{minute}"): row(requests=1)}, now=made)
            assert any(
                r["endpoint"] == f"e{minute}" for r in provider_usage.by_endpoint(db, now=NOW)
            )

    def test_older_requests_fall_out(self, db: Session):
        provider_usage.store(
            db, {("fmp", "quote"): row(requests=5)}, now=NOW - timedelta(hours=25)
        )
        assert provider_usage.requests_in_window(db, now=NOW) == 0

    def test_old_rows_are_deleted(self, db: Session):
        counts = {("fmp", "quote"): row(requests=1)}
        provider_usage.store(db, counts, now=NOW - timedelta(days=31))
        provider_usage.store(db, counts, now=NOW)
        assert db.query(ProviderUsage).count() == 1


class TestFlusher:
    @staticmethod
    def counted(amount: int) -> UsageCounter:
        counter = UsageCounter()
        counter.add("fmp", "quote", "requests", amount)
        return counter

    def test_a_failed_write_is_kept_for_the_next_one(self, db: Session):
        counter = self.counted(4)

        def down():
            raise RuntimeError("database is down")

        UsageFlusher(down, counter).flush()  # does not raise
        counter.add("fmp", "quote", "requests")
        UsageFlusher(TestSessionLocal, counter).flush()
        assert provider_usage.requests_in_window(db) == 5

    def test_the_thread_stores_without_being_asked(self, db: Session):
        counter = self.counted(2)
        flusher = UsageFlusher(TestSessionLocal, counter, interval=0.01)
        flusher.start()
        try:
            for _ in range(200):
                if provider_usage.requests_in_window(db) == 2:
                    break
                db.rollback()
                threading.Event().wait(0.01)
            assert provider_usage.requests_in_window(db) == 2
        finally:
            flusher.stop()

    def test_stopping_stores_what_is_left(self, db: Session):
        flusher = UsageFlusher(TestSessionLocal, self.counted(3), interval=3600)
        flusher.start()
        flusher.stop()
        assert provider_usage.requests_in_window(db) == 3

    def test_it_warns_once_when_the_threshold_is_passed(self, db, monkeypatch, caplog):
        monkeypatch.setattr(settings, "PROVIDER_DAILY_QUOTA", 10)
        monkeypatch.setattr(settings, "PROVIDER_USAGE_WARN_PERCENT", 80)
        counter = self.counted(7)
        flusher = UsageFlusher(TestSessionLocal, counter)

        def warnings() -> int:
            return sum("Provider quota" in r.getMessage() for r in caplog.records)

        with caplog.at_level("WARNING", logger="stock_analyzer"):
            flusher.flush()
            assert warnings() == 0
            for _ in range(3):
                counter.add("fmp", "quote", "requests")
                flusher.flush()
        assert warnings() == 1

    def test_no_quota_means_no_warning(self, db, monkeypatch, caplog):
        monkeypatch.setattr(settings, "PROVIDER_DAILY_QUOTA", 0)
        with caplog.at_level("WARNING", logger="stock_analyzer"):
            UsageFlusher(TestSessionLocal, self.counted(999)).flush()
        assert "Provider quota" not in caplog.text


def test_the_usage_command_reports_the_total_and_each_endpoint(db, monkeypatch, capsys):
    from app import manage

    monkeypatch.setattr(manage, "SessionLocal", TestSessionLocal)
    assert manage.main(["usage"]) == 0
    assert "Nothing recorded" in capsys.readouterr().out

    provider_usage.store(db, {("fmp", "quote"): row(requests=1, cache_hits=3)})
    assert manage.main(["usage"]) == 0
    out = capsys.readouterr().out
    assert f"FMP: 1 of {settings.PROVIDER_DAILY_QUOTA}" in out
    assert "quote" in out and "75%" in out
