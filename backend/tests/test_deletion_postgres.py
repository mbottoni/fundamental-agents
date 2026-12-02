"""
Deleting an account while something else is using it, on PostgreSQL.

SQLite has no such locks, does not check which rows point to which here, and
its tests share one connection, so it can show none of this. Everything is made
up, in a schema of its own.

Skipped unless TEST_POSTGRES_URL points at a database this may create tables in.
"""

import os
import threading

import pytest
import stripe
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import crud
from app.agents import orchestrator
from app.agents.orchestrator import Orchestrator
from app.db.base import Base
from app.models.analysis_job import AnalysisJob
from app.models.holding import Holding
from app.models.report import Report
from app.models.stripe_checkout import StripeCheckout
from app.models.stripe_subscription import StripeSubscription
from app.models.user import User
from app.services import deletion, subscriptions
from tests.sec_samples import reportable
from tests.test_export import belongs_to_a_user, fill

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")


@pytest.fixture
def new():
    """Makes sessions, each with a connection of its own."""
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS deletion_test CASCADE"))
        conn.execute(text("CREATE SCHEMA deletion_test"))
    scoped = create_engine(
        POSTGRES_URL,
        # A wait that never ends has to fail, not hang.
        connect_args={"options": "-csearch_path=deletion_test -clock_timeout=20s"},
        pool_size=10,
    )
    Base.metadata.create_all(scoped)
    yield sessionmaker(bind=scoped, autoflush=False)
    scoped.dispose()
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS deletion_test CASCADE"))
    admin.dispose()


def make_user(new, email: str) -> int:
    with new() as db:
        user = User(email=email, hashed_password="x")
        db.add(user)
        db.commit()
        return user.id


@pytest.fixture
def user_id(new) -> int:
    return make_user(new, "mine@example.com")


def counts(new) -> dict[str, int]:
    with new() as db:
        return {
            name: db.execute(text(f"SELECT count(*) FROM {name}")).scalar_one()
            for name in belongs_to_a_user()
        }


class Running:
    """Something in a thread. `waits()` says whether it is still going."""

    def __init__(self, work) -> None:
        self.result = None
        self.error: Exception | None = None

        def run() -> None:
            try:
                self.result = work()
            except Exception as e:  # noqa: BLE001 - checked by the test
                self.error = e

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def waits(self) -> bool:
        self.thread.join(timeout=1)
        return self.thread.is_alive()

    def finish(self):
        self.thread.join(timeout=30)
        assert not self.thread.is_alive(), "it never finished"
        return self.result


def delete(new, user_id: int) -> None:
    with new() as db:
        deletion.delete_account(db, user_id, "x", 0)


@pytest.fixture
def slow_stripe(new, user_id, monkeypatch):
    """One subscription, whose cancellation waits. The account is locked meanwhile."""
    with new() as db:
        db.add(StripeSubscription(
            stripe_id="sub_1", customer_id="cus_1", user_id=user_id, status="active"
        ))  # fmt: skip
        db.get(User, user_id).stripe_customer_id = "cus_1"
        db.commit()
    status = ["active"]
    cancelling, go_on = threading.Event(), threading.Event()

    def answer(_id):
        return {"id": "sub_1", "status": status[0], "customer": "cus_1", "created": 1}

    def cancel(_id):
        cancelling.set()
        assert go_on.wait(timeout=30)
        status[0] = "canceled"
        return answer(_id)

    monkeypatch.setattr(stripe.Subscription, "retrieve", answer)
    monkeypatch.setattr(stripe.Subscription, "cancel", cancel)
    yield cancelling, go_on
    go_on.set()


def test_everything_goes_in_an_order_the_database_allows(new, user_id, monkeypatch):
    other_id = make_user(new, "theirs@example.com")
    with new() as db:
        for person, mark, number in ((user_id, "MINE", 7), (other_id, "THEIRS", 41)):
            fill(db, db.get(User, person), mark, number)
            db.add(StripeCheckout(reference=mark, user_id=person))
            db.commit()
            crud.start_session(db, person)
    before = counts(new)
    assert set(before.values()) == {2}, before

    def ended(id):
        assert id == "MINEstripe_id"
        return {"id": id, "status": "canceled"}

    monkeypatch.setattr(stripe.Subscription, "retrieve", ended)
    delete(new, user_id)
    after = counts(new)
    assert after.pop("stripecheckouts") == 2  # kept, without a user
    assert set(after.values()) == {1}, after
    with new() as db:
        assert [user.id for user in db.query(User)] == [other_id]
        kept = {c.reference: c.user_id for c in db.query(StripeCheckout)}
        assert kept == {"MINE": None, "THEIRS": other_id}


def test_a_failure_at_the_end_deletes_nothing(new, user_id, monkeypatch):
    with new() as db:
        fill(db, db.get(User, user_id), "MINE", 7)
        db.add(StripeCheckout(reference="MINE", user_id=user_id))
        db.commit()
    monkeypatch.setattr(stripe.Subscription, "retrieve", lambda id: {"status": "canceled"})
    before = counts(new)
    during = []

    def fail(*args):
        during.append(counts(new))  # from another connection
        raise RuntimeError("the database went away")

    monkeypatch.setattr(deletion, "update", fail)
    with pytest.raises(RuntimeError):
        delete(new, user_id)
    assert during == [before]
    assert counts(new) == before


def test_nothing_can_be_added_while_stripe_is_asked(new, user_id, slow_stripe):
    """Such as an analysis, or a holding, from another tab."""
    cancelling, go_on = slow_stripe
    deleting = Running(lambda: delete(new, user_id))
    assert cancelling.wait(timeout=10)

    def add(row):
        with new() as db:
            db.add(row)
            db.commit()

    adding = [
        Running(lambda: add(AnalysisJob(user_id=user_id, ticker="KO"))),
        Running(lambda: add(
            Holding(user_id=user_id, ticker="KO", quantity=1, cost_per_share=1)
        )),
    ]  # fmt: skip
    assert all(each.waits() for each in adding)
    go_on.set()
    deleting.finish()
    assert deleting.error is None
    for each in adding:
        each.finish()
        assert isinstance(each.error, IntegrityError)
    assert set(counts(new).values()) == {0}


def test_it_waits_for_a_row_that_is_being_added_and_deletes_it_too(new, user_id):
    with new() as adding:
        adding.add(AnalysisJob(user_id=user_id, ticker="KO"))
        adding.flush()  # added, but not saved yet
        deleting = Running(lambda: delete(new, user_id))
        assert deleting.waits()
        adding.commit()
        deleting.finish()
    assert deleting.error is None
    assert set(counts(new).values()) == {0}


def test_it_waits_for_a_report_that_is_being_saved_and_deletes_it_too(new, user_id):
    """It points to the analysis, so locking the account is not enough."""
    with new() as db:
        db.add(AnalysisJob(user_id=user_id, ticker="KO"))
        db.commit()
        job_id = db.query(AnalysisJob.id).scalar()
    with new() as saving:
        saving.add(Report(job_id=job_id, content="private"))
        saving.flush()
        deleting = Running(lambda: delete(new, user_id))
        assert deleting.waits()
        saving.commit()
        deleting.finish()
    assert deleting.error is None
    assert set(counts(new).values()) == {0}


@pytest.mark.parametrize("when", ["before it starts", "while it is made", "before it is saved"])
def test_a_running_analysis_stops_and_leaves_nothing(
    new, user_id, monkeypatch, caplog, when
):
    with new() as db:
        job = AnalysisJob(user_id=user_id, ticker="KO")
        db.add(job)
        db.commit()
        job_id = job.id
    monkeypatch.setattr(orchestrator.sec.client, "statements", lambda ticker: reportable())
    create = crud.create_report
    build = orchestrator.sec_report.build

    def delete_then(work):
        def run(*args, **kwargs):
            delete(new, user_id)
            return work(*args, **kwargs)

        return run

    with new() as db:
        job = db.get(AnalysisJob, job_id)
        if when == "before it starts":
            delete(new, user_id)
        elif when == "while it is made":
            monkeypatch.setattr(orchestrator.sec_report, "build", delete_then(build))
        else:
            monkeypatch.setattr(orchestrator.crud, "create_report", delete_then(create))
        with caplog.at_level("DEBUG", logger="stock_analyzer"):
            # None means that there is nothing to try again.
            assert Orchestrator("KO").run_analysis(db=db, job=job) is None
    assert f"Job {job_id} was deleted with its account" in caplog.text
    assert "pipeline failed" not in caplog.text
    assert set(counts(new).values()) == {0}


def test_a_stripe_event_waits_then_finds_the_account_gone(new, user_id, slow_stripe):
    cancelling, go_on = slow_stripe
    deleting = Running(lambda: delete(new, user_id))
    assert cancelling.wait(timeout=10)
    event = {
        "id": "evt_1", "type": "customer.subscription.updated", "created": 1_700_000_000,
        "data": {"object": {"id": "sub_1", "customer": "cus_1"}},
    }  # fmt: skip

    def handle():
        with new() as db:
            return subscriptions.handle_event(db, event)

    handling = Running(handle)
    assert handling.waits()
    go_on.set()
    deleting.finish()
    assert handling.finish() == "ignored"
    assert (deleting.error, handling.error) == (None, None)
    with new() as db:
        assert (db.query(User).count(), db.query(StripeSubscription).count()) == (0, 0)


def test_two_deletions_at_once_both_finish(new, user_id, slow_stripe):
    cancelling, go_on = slow_stripe
    first = Running(lambda: delete(new, user_id))
    assert cancelling.wait(timeout=10)
    second = Running(lambda: delete(new, user_id))
    assert second.waits()
    go_on.set()
    first.finish()
    second.finish()
    assert (first.error, second.error) == (None, None)
    assert set(counts(new).values()) == {0}
