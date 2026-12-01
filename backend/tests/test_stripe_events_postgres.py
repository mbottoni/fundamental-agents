"""
Two Stripe events about one account at the same moment, on PostgreSQL.

Without the lock, an answer from before a change could be saved after one from
after it, and a cancelled subscription would be premium again. SQLite has no
such lock, so it cannot show this.

Skipped unless TEST_POSTGRES_URL points at a database this may create tables in.
"""

import os
import threading

import pytest
import stripe
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import app.db.base  # noqa: F401
from app.db.base_class import Base
from app.models.analysis_job import AnalysisJob
from app.models.user import User
from app.services import subscriptions

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")


@pytest.fixture
def pg_sessions():
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS stripe_test CASCADE"))
        conn.execute(text("CREATE SCHEMA stripe_test"))
    scoped = create_engine(
        POSTGRES_URL, connect_args={"options": "-csearch_path=stripe_test"}, pool_size=10
    )
    Base.metadata.create_all(scoped)
    yield sessionmaker(bind=scoped)
    scoped.dispose()
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS stripe_test CASCADE"))
    admin.dispose()


def event(event_id: str) -> dict:
    return {
        "id": event_id, "type": "customer.subscription.updated", "created": 1_700_000_000,
        "data": {"object": {"id": "sub_1", "customer": "cus_1"}},
    }  # fmt: skip


@pytest.mark.parametrize("second_event", ["evt_2", "evt_1"], ids=["another", "the same"])
def test_an_older_answer_is_never_saved_last(pg_sessions, monkeypatch, second_event):
    with pg_sessions() as db:
        user = User(
            email="someone@example.com", hashed_password="x",
            stripe_customer_id="cus_1", stripe_subscription_id="sub_1",
        )  # fmt: skip
        db.add(user)
        db.commit()
        user_id = user.id

    status = ["active"]
    asked = [threading.Event(), threading.Event()]
    go_on = threading.Event()
    calls: list[str] = []

    def retrieve(subscription_id: str) -> dict:
        answer = {
            "id": "sub_1", "status": status[0], "customer": "cus_1", "created": 1,
            "current_period_end": 1_800_000_000,
        }  # fmt: skip
        calls.append(answer["status"])
        number = len(calls)
        asked[number - 1].set()
        if number == 1:
            assert go_on.wait(timeout=30)  # its answer is on its way, but late
        return answer

    monkeypatch.setattr(stripe.Subscription, "retrieve", retrieve)
    failures: list[Exception] = []

    def handle(event_id: str) -> None:
        with pg_sessions() as db:
            try:
                subscriptions.handle_event(db, event(event_id))
            except Exception as e:  # noqa: BLE001 - reported below
                failures.append(e)

    first = threading.Thread(target=handle, args=("evt_1",))
    second = threading.Thread(target=handle, args=(second_event,))
    try:
        first.start()
        assert asked[0].wait(timeout=10)
        status[0] = "canceled"  # it is cancelled while the first answer is on its way
        second.start()
        assert not asked[1].wait(timeout=1), "the second did not wait for the first"

        # The account can still be used meanwhile, such as to start an analysis.
        with pg_sessions() as db:
            db.execute(text("SET lock_timeout = '2s'"))
            db.add(AnalysisJob(user_id=user_id, ticker="KO"))
            db.commit()
    finally:
        go_on.set()
        first.join(timeout=30)
        if second.ident:
            second.join(timeout=30)

    assert not failures, failures[0]
    assert calls == ["active", "canceled"]
    with pg_sessions() as db:
        assert db.get(User, user_id).subscription_status == "cancelled"
