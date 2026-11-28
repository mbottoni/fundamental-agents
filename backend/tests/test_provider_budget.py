"""
Tests for the shared provider budget.

The promise: however much free accounts do, a premium account's analysis can
still run. The usual ways to break it are a path to the provider that nobody
limited, a premium request mistaken for a free one, and the reverse.
"""

import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from app import crud, models
from app.agents.data_gathering_agent import DataGatheringAgent
from app.api.deps import note_premium
from app.core import budget, market_data
from app.core.budget import BUDGET, PREMIUM, BudgetExhausted
from app.core.config import settings
from app.core.market_data import MarketDataClient
from app.core.usage import FIELDS, USAGE, UsageCounter
from app.models.alert import Alert
from app.schemas.analysis_job import AnalysisJobCreate
from app.services import job_queue, provider_budget, provider_usage
from app.services.alerts import evaluate_alerts
from app.services.provider_usage import UsageFlusher
from app.worker import Worker
from tests.conftest import TestSessionLocal

QUOTA, RESERVE, COST = 100, 40, 10
FREE = QUOTA - RESERVE


@pytest.fixture(autouse=True)
def small_quota(monkeypatch):
    monkeypatch.setattr(settings, "PROVIDER_DAILY_QUOTA", QUOTA)
    monkeypatch.setattr(settings, "PROVIDER_PREMIUM_RESERVE", RESERVE)
    monkeypatch.setattr(settings, "PROVIDER_ANALYSIS_COST", COST)
    market_data.CACHE.clear()
    USAGE.drain()
    BUDGET.refresh(0)
    yield
    market_data.CACHE.clear()
    USAGE.drain()
    BUDGET.refresh(0)


@pytest.fixture(autouse=True)
def provider(monkeypatch) -> list[str]:
    """Answers every request with a quote; returns the symbols asked for."""
    asked: list[str] = []

    def get(url, params=None, timeout=None):
        symbol = (params or {}).get("symbol")
        asked.append(symbol)
        return httpx.Response(
            200, json=[{"symbol": symbol, "price": 10.0}], request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(market_data.httpx, "get", get)
    return asked


def spend(db: Session, requests: int) -> None:
    """Record requests as spent, the way another process would have."""
    provider_usage.store(
        db, {("fmp", "quote"): {**dict.fromkeys(FIELDS, 0), "requests": requests}}
    )
    BUDGET.refresh(provider_usage.requests_in_window(db))


def make_user(db: Session, email: str, premium: bool = False) -> models.User:
    user = models.User(
        email=email,
        hashed_password="x",
        is_verified=True,
        subscription_status="active" if premium else "free",
    )
    db.add(user)
    db.commit()
    return user


def queue(db: Session, user: models.User, ticker: str = "AAPL") -> models.AnalysisJob:
    return crud.create_analysis_job(db, job=AnalysisJobCreate(ticker=ticker), user_id=user.id)


@pytest.fixture
def go_premium(db: Session, auth_headers):
    def change(premium: bool) -> None:
        user = crud.get_user_by_email(db, "test@example.com")
        user.subscription_status = "active" if premium else "free"
        db.commit()

    return change


class TestSendingARequest:
    def test_free_requests_stop_at_the_reserve(self, provider):
        BUDGET.refresh(FREE - 1)
        MarketDataClient().get("quote", {"symbol": "A"})  # the last one
        with pytest.raises(BudgetExhausted):
            MarketDataClient().get("quote", {"symbol": "B"})
        assert provider == ["A"]

    def test_cached_data_is_still_served(self, provider):
        client = MarketDataClient()
        client.get("quote", {"symbol": "A"})
        BUDGET.refresh(QUOTA)
        assert client.get("quote", {"symbol": "A"})[0]["symbol"] == "A"
        assert provider == ["A"]

    def test_a_running_analysis_is_never_stopped(self, provider):
        BUDGET.refresh(QUOTA * 10)
        agent = DataGatheringAgent()
        assert agent.get_company_profile("A") is not None
        assert len(agent.price_peers(["P1", "P2", "P3"])["ratios"]) == 3

    def test_no_quota_means_no_limit(self, monkeypatch):
        monkeypatch.setattr(settings, "PROVIDER_DAILY_QUOTA", 0)
        BUDGET.refresh(10_000)
        assert MarketDataClient().get("quote", {"symbol": "A"})

    def test_a_reserve_larger_than_the_quota_leaves_nothing_free(self, monkeypatch):
        monkeypatch.setattr(settings, "PROVIDER_PREMIUM_RESERVE", QUOTA * 2)
        assert budget.free_share() == 0

    def test_premium_carries_into_the_thread_pool(self, provider):
        """Batch quotes run on pool threads, which start with an empty context."""
        BUDGET.refresh(FREE)
        client = MarketDataClient()
        calls = {s: (lambda sym=s: client.get("quote", {"symbol": sym})) for s in "ABCDEF"}
        token = PREMIUM.set(True)
        try:
            results = client.get_many(calls)
        finally:
            PREMIUM.reset(token)
        assert all(results.values())
        assert sorted(provider) == list("ABCDEF")

    def test_a_batch_returns_what_the_cache_has(self, provider):
        client = MarketDataClient()
        client.get("quote", {"symbol": "A"})
        BUDGET.refresh(FREE)
        results = client.get_many(
            {s: (lambda sym=s: client.get("quote", {"symbol": sym})) for s in "AB"}
        )
        assert results["A"] and results["B"] is None


class TestInteractiveEndpoints:
    def test_free_is_refused_and_premium_is_not(self, client, auth_headers, go_premium, provider):
        BUDGET.refresh(FREE)

        refused = client.get("/api/v1/dashboard/quote/AAA", headers=auth_headers)
        assert refused.status_code == 503
        assert "free accounts" in refused.json()["detail"]
        assert provider == []

        go_premium(True)
        assert client.get("/api/v1/dashboard/quote/AAA", headers=auth_headers).status_code == 200
        batch = client.get("/api/v1/dashboard/quote-batch?symbols=BBB,CCC", headers=auth_headers)
        assert len(batch.json()) == 2

        # And nothing is carried over from the premium requests.
        go_premium(False)
        assert client.get("/api/v1/dashboard/quote/DDD", headers=auth_headers).status_code == 503
        assert "DDD" not in provider

    def test_every_route_that_can_reach_the_provider_knows_who_is_asking(self):
        """
        A router added without `note_premium` would treat premium accounts as
        free. This reads the modules, so a new one is noticed.
        """
        import importlib
        import inspect
        import pkgutil

        import app.api.v1 as v1
        from app import main

        source = inspect.getsource(main)
        spending = []
        for module_info in pkgutil.iter_modules(v1.__path__):
            module = importlib.import_module(f"app.api.v1.{module_info.name}")
            text = inspect.getsource(module)
            if "fmp_get" in text or "evaluate_alerts" in text:
                spending.append(module_info.name)
                include = next(
                    line for line in source.splitlines()
                    if f"include_router({module_info.name}.router" in line
                )
                assert "spends_quota" in include, f"{module_info.name} lacks note_premium"
        assert len(spending) >= 6
        assert main.spends_quota[0].dependency is note_premium
        assert APIRoute  # routes are included lazily here, so the source is what is read


class TestAlertSweep:
    def test_the_sweep_cannot_spend_the_reserve(self, db: Session, provider):
        """Otherwise targets on many tickers would spend it every hour."""
        user = make_user(db, "watcher@example.com")
        for ticker in ("AAA", "BBB"):
            db.add(
                models.WatchlistItem(
                    user_id=user.id, ticker=ticker, target_price=5.0, target_direction="above"
                )
            )
        db.commit()
        BUDGET.refresh(FREE)

        assert evaluate_alerts(db) == []
        assert provider == []

        BUDGET.refresh(0)
        evaluate_alerts(db)
        assert sorted(provider) == ["AAA", "BBB"]
        assert db.query(Alert).count() == 2


class TestQueuingAnAnalysis:
    def start(self, client, headers, ticker="AAPL"):
        return client.post("/api/v1/analysis/", json={"ticker": ticker}, headers=headers)

    def test_one_that_just_fits_is_accepted_and_one_more_request_refuses_it(
        self, client, auth_headers, db
    ):
        spend(db, FREE - COST)
        assert self.start(client, auth_headers).status_code == 202
        db.query(models.AnalysisJob).delete()
        db.commit()
        spend(db, 1)
        response = self.start(client, auth_headers)
        assert response.status_code == 503
        assert "shared allowance" in response.json()["detail"]
        assert db.query(models.AnalysisJob).count() == 0

    def test_unfinished_jobs_count_before_they_have_spent_anything(
        self, client, auth_headers, db
    ):
        other = make_user(db, "other@example.com")
        for i in range(FREE // COST):
            queue(db, other, f"T{i}")
        assert self.start(client, auth_headers).status_code == 503

    def test_finished_jobs_do_not(self, client, auth_headers, db):
        other = make_user(db, "other@example.com")
        for i in range(FREE // COST):
            job = queue(db, other, f"T{i}")
            crud.update_job_status(db, job_id=job.id, status="complete")
        assert self.start(client, auth_headers).status_code == 202

    def test_premium_is_accepted_whatever_has_been_spent(
        self, client, auth_headers, db, go_premium
    ):
        spend(db, QUOTA * 2)
        go_premium(True)
        assert self.start(client, auth_headers).status_code == 202


class TestRunningAnAnalysis:
    @pytest.fixture
    def ran(self, monkeypatch) -> list[str]:
        """Run the worker on the test database with an analysis that only costs."""
        tickers: list[str] = []

        class CostlyOrchestrator:
            def __init__(self, ticker):
                self.ticker = ticker

            def run_analysis(self, db, job):
                tickers.append(self.ticker)
                spend(db, COST)
                crud.update_job_status(db, job_id=job.id, status="complete")
                return False

        monkeypatch.setattr("app.worker.SessionLocal", TestSessionLocal)
        monkeypatch.setattr("app.worker.Orchestrator", CostlyOrchestrator)
        return tickers

    @staticmethod
    def work(db: Session) -> None:
        worker = Worker(concurrency=1)
        with ThreadPoolExecutor(max_workers=1) as executor:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                db.rollback()
                if not db.query(models.AnalysisJob).filter(
                    models.AnalysisJob.status.in_(("pending", "gathering_data"))
                ).count():
                    return
                worker.run_once(executor)
                time.sleep(0.02)
        raise AssertionError("the queue did not drain")

    def test_many_free_accounts_cannot_stop_a_premium_analysis(self, db: Session, ran):
        """
        The point of all this. Every job is queued directly, as if all the
        requests had been accepted at the same moment, with premium last.
        """
        for i in range(20):
            queue(db, make_user(db, f"free{i}@example.com"), f"F{i}")
        premium = queue(db, make_user(db, "paying@example.com", premium=True), "PAID")

        self.work(db)

        db.refresh(premium)
        assert premium.status == "complete"
        assert ran[-1] == "PAID"
        assert len(ran) - 1 == FREE // COST
        assert provider_usage.requests_in_window(db) <= FREE + COST

    def test_a_refused_job_fails_once_with_the_reason_and_is_not_charged(
        self, db: Session, ran
    ):
        user = make_user(db, "free@example.com")
        job = queue(db, user)
        spend(db, FREE)

        self.work(db)

        db.refresh(job)
        assert ran == []
        assert job.status == "failed" and job.attempts == 1
        assert job.error_message == provider_budget.ANALYSIS_REFUSED
        assert crud.count_user_analyses_today(db, user.id) == 0

    def test_a_retry_has_to_fit_too(self, db: Session):
        job = queue(db, make_user(db, "free@example.com"))
        job_queue.claim_next_job(db, worker_id="w")
        assert provider_budget.can_run(db, job)
        spend(db, FREE - COST + 1)
        assert not provider_budget.can_run(db, job)

    def test_other_running_jobs_count_but_waiting_ones_do_not(self, db: Session):
        user = make_user(db, "free@example.com")
        spend(db, FREE - COST)
        job = queue(db, user, "MINE")
        job_queue.claim_next_job(db, worker_id="w")
        queue(db, user, "NEXT")
        assert provider_budget.can_run(db, job)  # only itself, and it just fits
        job_queue.claim_next_job(db, worker_id="w")
        assert not provider_budget.can_run(db, job)

    def test_requests_not_stored_yet_count(self, db: Session):
        """The analysis that has only just finished, in this same worker."""
        job = queue(db, make_user(db, "free@example.com"))
        USAGE.add("fmp", "quote", "requests", FREE - COST)
        assert provider_budget.can_run(db, job)
        USAGE.add("fmp", "quote", "requests")
        assert not provider_budget.can_run(db, job)


class TestKeepingTheTotalFresh:
    def test_a_restarted_process_knows_at_once(self, db: Session):
        spend(db, FREE)
        BUDGET.refresh(0)  # what a new process starts with
        flusher = UsageFlusher(TestSessionLocal, UsageCounter(), interval=3600)
        flusher.start()
        try:
            assert BUDGET.used() == FREE
        finally:
            flusher.stop()

    def test_another_processs_requests_are_seen_with_none_of_our_own(self, db: Session):
        flusher = UsageFlusher(TestSessionLocal, UsageCounter())
        flusher.flush()
        assert BUDGET.used() == 0
        provider_usage.store(
            db, {("fmp", "quote"): {**dict.fromkeys(FIELDS, 0), "requests": 7}}
        )
        flusher.flush()
        assert BUDGET.used() == 7

    def test_only_fmp_requests_count(self):
        USAGE.add("newsapi", "v2/everything", "requests", 50)
        USAGE.add("fmp", "quote", "requests", 2)
        USAGE.add("fmp", "quote", "cache_hits", 30)
        assert BUDGET.used() == 2
