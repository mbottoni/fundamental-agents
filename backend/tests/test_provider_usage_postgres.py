"""
Adding to the usage counters from several processes at once, on PostgreSQL.

The API and the worker add to the same rows. Reading a total, adding to it and
writing it back would lose counts whenever the two overlap, and the quota would
look less spent than it is. SQLite serialises writers, so it cannot show this.

Skipped unless TEST_POSTGRES_URL points at a database this may create tables in.
"""

import os
import threading
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.usage import FIELDS
from app.models.provider_usage import ProviderUsage
from app.services import provider_usage

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")

NOW = datetime(2026, 11, 28, 15, 30, tzinfo=timezone.utc)


@pytest.fixture
def pg_sessions():
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS usage_test CASCADE"))
        conn.execute(text("CREATE SCHEMA usage_test"))
    scoped = create_engine(
        POSTGRES_URL,
        connect_args={"options": "-csearch_path=usage_test"},
        pool_size=10,
    )
    ProviderUsage.__table__.create(bind=scoped)
    yield sessionmaker(bind=scoped)
    scoped.dispose()
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS usage_test CASCADE"))
    admin.dispose()


def test_overlapping_writers_lose_nothing_and_do_not_deadlock(pg_sessions):
    writers, rounds = 8, 25
    endpoints = ["quote", "profile", "ratios-ttm", "earnings"]
    start = threading.Barrier(writers)
    failures: list[Exception] = []

    def write(index: int) -> None:
        # Each writer lists the rows in a different order, as two processes
        # would: taken in that order, they could each wait for the other.
        order = endpoints[index % 4 :] + endpoints[: index % 4]
        counts = {("fmp", e): {**dict.fromkeys(FIELDS, 0), "requests": 1} for e in order}
        start.wait()
        for _ in range(rounds):
            db = pg_sessions()
            try:
                provider_usage.store(db, counts, now=NOW)
            except Exception as e:  # noqa: BLE001 - reported below
                failures.append(e)
            finally:
                db.close()

    threads = [threading.Thread(target=write, args=(i,)) for i in range(writers)]
    [t.start() for t in threads]
    [t.join(timeout=60) for t in threads]

    assert not failures, failures[0]
    db = pg_sessions()
    try:
        total = provider_usage.requests_in_window(db, now=NOW)
    finally:
        db.close()
    assert total == writers * rounds * len(endpoints)
