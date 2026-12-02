"""
Deleting an account, with made-up accounts and a made-up Stripe.

It cannot be undone, so most of this is about when nothing may be deleted, and
about what must never be touched.
"""

import logging
from datetime import datetime, timedelta, timezone

import pytest
import stripe
from sqlalchemy import event, select

from app import crud, worker
from app.agents.orchestrator import Orchestrator
from app.api.v1 import endpoints_stripe
from app.db.base import Base
from app.models.analysis_job import AnalysisJob
from app.models.report import Report
from app.models.sign_in_session import SignInSession
from app.models.stripe_checkout import StripeCheckout
from app.models.stripe_event import StripeEvent
from app.models.stripe_subscription import StripeSubscription
from app.models.user import User
from app.services import deletion, subscriptions
from tests.conftest import TEST_ENGINE, TestSessionLocal
from tests.test_export import belongs_to_a_user, fill
from tests.test_stripe_events import MadeUpStripe, change, checkout, deliver, invoice
from tests.test_token_versions import me, refresh, sign_in

__all__ = ["deliver"]  # a fixture

OTHER = {"email": "other@example.com", "password": "OtherPass123"}


class MadeUpStripeToo(MadeUpStripe):
    """With checkout pages, and things that can be ended."""

    def __init__(self) -> None:
        super().__init__()
        self.pages: dict[str, dict] = {}
        self.cancelled: list[str] = []
        self.closed: list[str] = []
        # What cancelling or closing leaves it as. "active" does not work.
        self.after_cancel = "canceled"
        self.after_close = "expired"
        self.fail_on: dict[str, Exception] = {}
        self.before_cancel = lambda: None

    def cancel(self, id: str) -> dict:
        self.before_cancel()
        if f"cancel {id}" in self.fail_on:
            raise self.fail_on[f"cancel {id}"]
        self.cancelled.append(id)
        self.subscriptions[id]["status"] = self.after_cancel
        return dict(self.subscriptions[id])

    def has_page(self, id: str, status: str, bought=None) -> None:
        self.pages[id] = {"id": id, "status": status, "subscription": bought}

    def see_page(self, id: str) -> dict:
        if f"see {id}" in self.fail_on:
            raise self.fail_on[f"see {id}"]
        if id not in self.pages:
            raise stripe.InvalidRequestError("No such", param="id", code="resource_missing")
        return dict(self.pages[id])

    def close_page(self, id: str) -> dict:
        if f"close {id}" in self.fail_on:
            raise self.fail_on[f"close {id}"]
        self.closed.append(id)
        self.pages[id]["status"] = self.after_close
        return dict(self.pages[id])


@pytest.fixture
def made_up(monkeypatch) -> MadeUpStripeToo:
    fake = MadeUpStripeToo()
    monkeypatch.setattr(stripe.Subscription, "retrieve", fake.retrieve)
    monkeypatch.setattr(stripe.Subscription, "cancel", fake.cancel)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", fake.see_page)
    monkeypatch.setattr(stripe.checkout.Session, "expire", fake.close_page)
    return fake


@pytest.fixture
def user(db, test_user):
    return crud.get_user_by_email(db, test_user["email"])


@pytest.fixture
def other(client, db):
    assert client.post("/api/v1/auth/register", json=OTHER).status_code == 201
    return crud.get_user_by_email(db, OTHER["email"])


@pytest.fixture
def ask(client, test_user, made_up):
    """Asks to delete the account, as its owner would."""

    def send(password=None, tokens=None):
        tokens = tokens or sign_in(client, **test_user)
        return client.post(
            "/api/v1/auth/delete-account",
            json={"password": password or test_user["password"]},
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )

    return send


def everything(only=None) -> dict[str, list]:
    """Every row of every table, or only those with this in one of their values."""
    with TestSessionLocal() as db:
        return {
            table.name: [
                tuple(row)
                for row in db.execute(table.select())
                if only is None or any(only in str(value) for value in row)
            ]
            for table in Base.metadata.sorted_tables
        }


def has_bought(db, user, stripe_id="sub_1", customer="cus_1", status="active") -> None:
    db.add(
        StripeSubscription(
            stripe_id=stripe_id, customer_id=customer, user_id=user.id, status=status
        )
    )
    user.stripe_customer_id, user.stripe_subscription_id = customer, stripe_id
    user.subscription_status = "active"
    db.commit()


def has_opened(db, user, session_id="cs_1", reference="r1", ago=timedelta(hours=1)) -> None:
    db.add(
        StripeCheckout(
            reference=reference, session_id=session_id, user_id=user.id,
            created_at=datetime.now(timezone.utc) - ago,
        )
    )  # fmt: skip
    db.commit()


class TestWhatIsDeleted:
    def test_every_table_that_belongs_to_a_user_is_listed(self):
        tables = [m.__tablename__ for m in (*deletion.DELETED, *deletion.KEPT_WITHOUT_A_USER)]
        assert sorted([*tables, "users"]) == sorted(belongs_to_a_user())

    def test_the_order_is_one_the_database_allows(self):
        """SQLite does not check it here. PostgreSQL does: see the other file."""
        order = [m.__tablename__ for m in deletion.DELETED]
        for table in Base.metadata.sorted_tables:
            for key in table.foreign_keys:
                target = key.column.table.name
                if table.name in order and target in order:
                    assert order.index(table.name) < order.index(target)

    def test_all_of_mine_goes_and_nothing_of_anyone_elses_changes(
        self, client, db, ask, made_up, user, other
    ):
        for person, mark in ((user, "MINE"), (other, "THEIRS")):
            fill(db, person, mark, 7 if person is user else 41)
            made_up.has(f"{mark}stripe_id", "active", customer=f"{mark}customer_id")
            db.add(StripeEvent(
                event_id=f"evt_early_{mark}", type="x", sent_at=datetime.now(timezone.utc),
                customer_id=f"{mark}customer_id",  # from before it was known whose it was
            ))  # fmt: skip
        has_opened(db, other, "cs_theirs", "theirs")
        theirs = sign_in(client, **OTHER)
        before, other_id = everything(), other.id
        assert all(before[name] for name in belongs_to_a_user())

        assert ask().status_code == 204
        after = everything()
        # Everything left is something that was there before, unchanged, and
        # only this user's rows have gone.
        for name, rows in after.items():
            assert set(map(str, rows)) <= set(map(str, before[name])), name
        assert not any(everything("MINE").values())
        assert not any(everything("test@example.com").values())
        for model in (*deletion.DELETED, StripeCheckout, User):
            table = model.__table__
            column = {"users": "id", "reports": "job_id"}.get(table.name, "user_id")
            owners = set(db.execute(select(table.c[column])).scalars())
            if table.name == "reports":
                owners = set(
                    db.execute(
                        select(AnalysisJob.user_id).where(AnalysisJob.id.in_(owners))
                    ).scalars()
                )
            if table.name == "stripeevents":
                owners.remove(None)  # the other user's, from before it was known
            assert owners == {other_id}, table.name
        assert made_up.cancelled == ["MINEstripe_id"]
        assert made_up.closed == []
        assert me(client, theirs["access_token"]) == 200
        assert refresh(client, theirs["refresh_token"]).status_code == 200

    def test_a_copy_of_my_report_that_someone_else_has_stays(self, db, ask, user, other):
        fill(db, user, "MINE", 7)
        db.query(StripeSubscription).delete()
        job = AnalysisJob(user_id=other.id, ticker="KO", status="complete")
        db.add(job)
        db.commit()
        source = db.query(Report).one()
        copy = crud.copy_report(db, source, job.id)
        copy_id, content = copy.id, copy.content
        assert ask().status_code == 204
        db.expire_all()
        (left,) = db.query(Report).all()
        assert (left.id, left.content, left.job_id) == (copy_id, content, job.id)

    def test_it_ends_every_session_and_the_address_can_be_used_again(
        self, client, db, ask, user, test_user
    ):
        sessions = [sign_in(client, **test_user) for _ in range(2)]
        assert ask(tokens=sessions[0]).status_code == 204
        for tokens in sessions:
            assert me(client, tokens["access_token"]) == 401
            assert refresh(client, tokens["refresh_token"]).status_code == 401
        login = {"username": test_user["email"], "password": test_user["password"]}
        assert client.post("/api/v1/auth/login", data=login).status_code == 401

        again = {"email": test_user["email"], "password": "BrandNew123"}
        assert client.post("/api/v1/auth/register", json=again).status_code == 201
        for tokens in sessions:
            assert me(client, tokens["access_token"]) == 401

    def test_a_second_request_that_comes_too_late_is_not_an_error(self, db, user):
        hashed = user.hashed_password
        user_id = user.id
        deletion.delete_account(db, user_id, hashed, 0)
        deletion.delete_account(db, user_id, hashed, 0)


class TestWhoMayAsk:
    def test_it_needs_a_sign_in(self, client):
        body = {"password": "x"}
        assert client.post("/api/v1/auth/delete-account", json=body).status_code == 401

    def test_a_wrong_password_changes_nothing_and_signs_nobody_out(
        self, client, db, ask, made_up, user, test_user
    ):
        has_bought(db, user)
        made_up.has("sub_1", "active")
        tokens = sign_in(client, **test_user)
        before = everything()
        response = ask("WrongPass123", tokens)
        assert response.status_code == 400
        assert everything() == before
        assert (made_up.asked, made_up.cancelled) == ([], [])
        assert me(client, tokens["access_token"]) == 200

    @pytest.mark.parametrize("what", ["password", "sessions"])
    def test_a_change_after_the_password_was_checked_stops_it(
        self, db, made_up, user, what
    ):
        """Such as a reset by the owner, while someone else is deleting it."""
        has_bought(db, user)
        made_up.has("sub_1", "active")
        user_id, hashed, version = user.id, user.hashed_password, user.token_version
        with TestSessionLocal() as elsewhere:
            theirs = elsewhere.get(User, user_id)
            if what == "password":
                theirs.hashed_password = "a new one"
            else:
                theirs.token_version += 1
            elsewhere.commit()
        before = everything()
        with pytest.raises(deletion.AccountChanged):
            deletion.delete_account(db, user_id, hashed, version)
        db.rollback()
        assert everything() == before
        assert (made_up.asked, made_up.cancelled) == ([], [])

    def test_that_is_a_401(self, ask, monkeypatch, user):
        def changed(*args):
            raise deletion.AccountChanged()

        monkeypatch.setattr(deletion, "delete_account", changed)
        assert ask().status_code == 401

    def test_nothing_private_is_logged(self, db, ask, made_up, user, test_user, caplog):
        has_bought(db, user)
        made_up.has("sub_1", "active")
        with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
            assert ask("WrongPass123").status_code == 400
            assert ask().status_code == 204
        assert f"Account deleted: user {user_id_in(caplog.text)}" in caplog.text
        for private in (test_user["email"], test_user["password"], "WrongPass123"):
            assert private not in caplog.text


def user_id_in(text: str) -> str:
    return text.split("Account deleted: user ")[1].split()[0]


class TestNothingMoreCanBeCharged:
    def test_every_subscription_that_has_not_ended_is_cancelled_first(
        self, db, ask, made_up, user, other
    ):
        for number, status in enumerate(("active", "past_due", "paused", "one added later")):
            has_bought(db, user, f"sub_{number}", f"cus_{number}", status)
            made_up.has(f"sub_{number}", status)
        has_bought(db, user, "sub_ended", "cus_1", "canceled")
        has_bought(db, other, "sub_theirs", "cus_theirs")
        made_up.has("sub_theirs", "active")
        user_id = user.id

        def still_there():
            with TestSessionLocal() as elsewhere:
                assert elsewhere.get(User, user_id) is not None

        made_up.before_cancel = still_there
        assert ask().status_code == 204
        assert made_up.cancelled == ["sub_0", "sub_1", "sub_2", "sub_3"]
        assert made_up.subscriptions["sub_theirs"]["status"] == "active"

    def test_one_from_before_they_were_all_kept_is_cancelled(self, db, ask, made_up, user):
        user.stripe_customer_id, user.stripe_subscription_id = "cus_1", "sub_old"
        user.subscription_status = "active"
        db.commit()
        made_up.has("sub_old", "active")
        assert ask().status_code == 204
        assert made_up.cancelled == ["sub_old"]

    def test_one_that_has_ended_since_is_not_a_problem(self, db, ask, made_up, user):
        has_bought(db, user)
        made_up.has("sub_1", "canceled")
        assert ask().status_code == 204
        assert made_up.cancelled == []

    def test_an_open_page_is_closed_and_one_just_paid_on_is_cancelled(
        self, db, ask, made_up, user, other
    ):
        """The event about the payment may not have arrived yet."""
        has_opened(db, user, "cs_open", "r1")
        has_opened(db, user, "cs_paid", "r2")
        has_opened(db, user, "cs_expired", "r3", timedelta(hours=24, minutes=30))
        has_opened(db, user, "cs_old", "r4", timedelta(hours=26))  # Stripe closed it long ago
        has_opened(db, user, None, "r5")  # never made, so nobody has its address
        has_opened(db, other, "cs_theirs", "r6")
        made_up.has_page("cs_open", "open")
        made_up.has_page("cs_paid", "complete", bought="sub_new")
        made_up.has_page("cs_expired", "expired")
        made_up.has_page("cs_theirs", "open")
        made_up.has("sub_new", "active")
        assert ask().status_code == 204
        assert made_up.closed == ["cs_open"]
        assert made_up.cancelled == ["sub_new"]
        assert made_up.pages["cs_theirs"]["status"] == "open"


PRIVATE = "a message about private@example.com"


class TestNothingIsDeletedUnlessStripeConfirms:
    @pytest.fixture
    def paying(self, db, made_up, user, test_user):
        fill(db, user, "MINE", 7)
        db.query(StripeSubscription).delete()
        for name in ("sub_1", "sub_2"):
            has_bought(db, user, name, f"cus_{name}")
            made_up.has(name, "active", customer=f"cus_{name}")
        has_opened(db, user, "cs_1", "r1")
        made_up.has_page("cs_1", "open")
        return user

    def refused(self, client, db, ask, test_user, made_up, caplog):
        """Nothing is deleted, then it works once Stripe does."""
        tokens = sign_in(client, **test_user)
        before = everything()
        with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
            response = ask(tokens=tokens)
        assert response.status_code == 502
        assert "your account was not deleted" in response.json()["detail"]
        assert "not deleted" in caplog.text
        assert "private@example.com" not in caplog.text + response.text
        assert everything() == before
        assert me(client, tokens["access_token"]) == 200

        cancelled = list(made_up.cancelled)
        made_up.errors.clear()
        made_up.fail_on.clear()
        made_up.after_cancel, made_up.after_close = "canceled", "expired"
        for name in ("sub_1", "sub_2"):
            if name not in made_up.subscriptions:
                made_up.has(name, "active")
            elif name in cancelled and made_up.subscriptions[name]["status"] != "canceled":
                made_up.subscriptions[name]["status"] = "active"
        if made_up.pages.get("cs_1", {}).get("status") != "expired":
            made_up.has_page("cs_1", "open")
        assert ask(tokens=tokens).status_code == 204
        assert {s["status"] for s in made_up.subscriptions.values()} == {"canceled"}
        assert made_up.pages["cs_1"]["status"] == "expired"
        assert db.query(User.id).count() == 0

    @pytest.mark.parametrize(
        "where", ["cancel sub_1", "cancel sub_2", "see cs_1", "close cs_1"]
    )
    @pytest.mark.parametrize(
        "error",
        [
            stripe.APIConnectionError(PRIVATE),
            stripe.InvalidRequestError(PRIVATE, param="id", code="resource_missing"),
            stripe.AuthenticationError(PRIVATE),
        ],
        ids=["no connection", "missing", "wrong key"],
    )
    def test_if_a_request_fails(
        self, client, db, ask, test_user, made_up, caplog, paying, where, error
    ):
        made_up.fail_on[where] = error
        self.refused(client, db, ask, test_user, made_up, caplog)

    @pytest.mark.parametrize("name", ["sub_1", "sub_2"])
    def test_if_stripe_says_it_does_not_have_one(
        self, client, db, ask, test_user, made_up, caplog, paying, name
    ):
        """With the wrong key, it would say that about all of them."""
        del made_up.subscriptions[name]
        self.refused(client, db, ask, test_user, made_up, caplog)

    @pytest.mark.parametrize("status", ["active", "past_due", "one added later"])
    def test_if_it_answers_but_the_subscription_has_not_ended(
        self, client, db, ask, test_user, made_up, caplog, paying, status
    ):
        made_up.after_cancel = status
        self.refused(client, db, ask, test_user, made_up, caplog)

    @pytest.mark.parametrize("status", ["open", "one added later"])
    def test_if_it_answers_but_the_page_is_not_closed(
        self, client, db, ask, test_user, made_up, caplog, paying, status
    ):
        made_up.after_close = status
        self.refused(client, db, ask, test_user, made_up, caplog)

    def test_if_a_page_was_paid_on_but_not_for_what(
        self, client, db, ask, test_user, made_up, caplog, paying
    ):
        made_up.has_page("cs_1", "complete", bought=None)
        self.refused(client, db, ask, test_user, made_up, caplog)

    def test_if_the_page_was_paid_on_while_being_closed(
        self, client, db, ask, test_user, made_up, caplog, paying
    ):
        """Stripe refuses to close it then. The next try cancels what was bought."""
        made_up.fail_on["close cs_1"] = stripe.InvalidRequestError(PRIVATE, param="id")
        assert ask().status_code == 502
        made_up.fail_on.clear()
        made_up.has_page("cs_1", "complete", bought="sub_3")
        made_up.has("sub_3", "active")
        assert ask().status_code == 204
        assert sorted(made_up.cancelled) == ["sub_1", "sub_2", "sub_3"]

    def test_if_the_database_fails_after_the_cancellations(
        self, client, ask, made_up, paying, test_user, monkeypatch
    ):
        """All together or not at all. They stay cancelled."""
        tokens = sign_in(client, **test_user)
        before = everything()
        statements: list[str] = []

        def note(_conn, _cursor, statement, *_):
            statements.append(statement)

        def fail(*args):
            raise RuntimeError("the database went away")

        # Reached after every delete except the account's own. Nothing here may
        # use another session meanwhile: the tests share one connection, so
        # closing it would undo the deletes, which is what is being tested.
        event.listen(TEST_ENGINE, "before_cursor_execute", note)
        try:
            with monkeypatch.context() as broken:
                broken.setattr(deletion, "update", fail)
                with pytest.raises(RuntimeError, match="the database went away"):
                    ask(tokens=tokens)
        finally:
            event.remove(TEST_ENGINE, "before_cursor_execute", note)
        for model in deletion.DELETED:
            assert any(x.startswith(f"DELETE FROM {model.__tablename__}") for x in statements)
        assert everything() == before
        assert made_up.cancelled == ["sub_1", "sub_2"]
        assert ask(tokens=tokens).status_code == 204
        assert made_up.cancelled == ["sub_1", "sub_2"]


class TestAPaymentAfterTheAccountIsDeleted:
    """Only our own reference, as Stripe has it, is proof that it was deleted."""

    @pytest.fixture
    def gone(self, db, ask, made_up, user):
        has_opened(db, user, "cs_1", "a-reference")
        made_up.has_page("cs_1", "expired")
        user_id, key = user.id, user.account_key
        assert ask().status_code == 204
        db.expire_all()
        (kept,) = db.query(StripeCheckout).all()
        assert (kept.reference, kept.user_id) == ("a-reference", None)

        class Gone:
            id = user_id
            account_key = key

        return Gone

    @pytest.mark.parametrize("kind", ["checkout", "invoice", "subscription"])
    def test_it_is_cancelled_and_reported(self, deliver, db, made_up, gone, caplog, kind):
        made_up.has(
            "sub_1", "active", metadata={"account": gone.account_key, "checkout": "a-reference"}
        )
        what = {
            "checkout": checkout(gone), "invoice": invoice("paid"),
            "subscription": change("created"),
        }[kind]  # fmt: skip
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            assert deliver(*what).status_code == 200
        assert made_up.cancelled == ["sub_1"]
        assert "Check in Stripe whether to refund it" in caplog.text
        row = db.query(StripeEvent).order_by(StripeEvent.id.desc()).first()
        assert (row.result, row.user_id) == ("deleted account", None)

        deliver(*change("deleted"))
        assert made_up.cancelled == ["sub_1"]

    @pytest.mark.parametrize(
        "metadata",
        [
            {}, None, {"checkout": "another-reference"}, {"checkout": ""}, {"checkout": None},
            {"account": "SAME"}, {"account": "SAME", "checkout": "another-reference"},
            {"account": "no-such-key"}, {"user_id": "1"},
        ],
    )  # fmt: skip
    def test_an_account_we_cannot_find_is_not_proof(
        self, deliver, db, made_up, gone, metadata
    ):
        """
        After a restored backup, newer accounts are missing, and their owners
        may be paying. Other copies of the app can use the same numbers.
        """
        metadata = {
            k: gone.account_key if v == "SAME" else v for k, v in (metadata or {}).items()
        } or metadata
        made_up.has("sub_1", "active", metadata=metadata)
        for each in (checkout(gone), invoice("paid"), change("created")):
            assert deliver(*each).json() == {"status": "ignored"}
        assert made_up.cancelled == []

    def test_a_reference_only_in_the_event_is_not_proof(self, deliver, made_up, gone):
        made_up.has("sub_1", "active", metadata={})
        event_type, thing = change("created")
        deliver(event_type, {**thing, "metadata": {"checkout": "a-reference"}})
        assert made_up.cancelled == []

    def test_someone_elses_checkout_is_never_cancelled(
        self, deliver, db, made_up, gone, other
    ):
        """Its reference is known too, but its account has not been deleted."""
        has_opened(db, other, "cs_9", "their-reference")
        made_up.has(
            "sub_9", "active", customer="cus_9",
            metadata={"account": other.account_key, "checkout": "their-reference"},
        )  # fmt: skip
        deliver(*checkout(other, "sub_9", "cus_9"))
        # Nor an event that cannot be matched to them.
        event_type, thing = checkout(other, "sub_9", "cus_other")
        deliver(event_type, {**thing, "client_reference_id": "no-such-key"})
        assert made_up.cancelled == []
        db.refresh(other)
        assert other.subscription_status == "active"

    @pytest.mark.parametrize("how", ["error", "not ended"])
    def test_if_it_cannot_be_cancelled_the_event_comes_again(
        self, deliver, db, made_up, gone, how
    ):
        made_up.has("sub_1", "active", metadata={"checkout": "a-reference"})
        if how == "error":
            made_up.fail_on["cancel sub_1"] = stripe.APIConnectionError("slow")
        else:
            made_up.after_cancel = "active"
        assert deliver(*invoice("paid"), event_id="evt_x").status_code == 503
        made_up.fail_on.clear()
        made_up.after_cancel = "canceled"
        assert deliver(*invoice("paid"), event_id="evt_x").status_code == 200
        assert made_up.subscriptions["sub_1"]["status"] == "canceled"

    def test_an_event_that_waited_for_the_deletion_is_not_an_error(
        self, db, deliver, made_up, user, monkeypatch
    ):
        has_bought(db, user)
        made_up.has("sub_1", "canceled")
        real = subscriptions._update

        def delete_first(session, user_id, subscription_id):
            with TestSessionLocal() as elsewhere:
                owner = elsewhere.get(User, user_id)
                deletion.delete_account(elsewhere, user_id, owner.hashed_password, 0)
            return real(session, user_id, subscription_id)

        monkeypatch.setattr(subscriptions, "_update", delete_first)
        assert deliver(*change("deleted")).json() == {"status": "ignored"}
        assert db.query(User.id).count() == 0


class TestStartingACheckout:
    @pytest.fixture
    def start(self, client, auth_headers, made_up, monkeypatch):
        monkeypatch.setattr(endpoints_stripe.settings, "STRIPE_PREMIUM_PRICE_ID", "price_123")
        seen: list[dict] = []

        def send(during=lambda: None):
            def create(**kwargs):
                with TestSessionLocal() as db:
                    saved = [(c.reference, c.session_id) for c in db.query(StripeCheckout)]
                seen.append({"metadata": kwargs["subscription_data"]["metadata"], "saved": saved})
                made_up.has_page("cs_new", "open")
                during()
                return type("S", (), {"id": "cs_new", "url": "https://checkout.example/1"})()

            monkeypatch.setattr(stripe.checkout.Session, "create", create)
            response = client.post("/api/v1/stripe/create-checkout-session", headers=auth_headers)
            return response, seen

        return send

    def test_it_is_recorded_before_stripe_makes_the_page(self, start, db, user):
        response, (first,) = start()
        assert response.status_code == 200
        reference = first["metadata"]["checkout"]
        assert first["metadata"] == {"account": user.account_key, "checkout": reference}
        assert first["saved"] == [(reference, None)]
        assert len(reference) == 32
        (row,) = db.query(StripeCheckout).all()
        assert (row.session_id, row.user_id) == ("cs_new", user.id)

        assert start()[1][1]["metadata"]["checkout"] != reference

    @pytest.mark.parametrize("closing_fails", [False, True])
    def test_nobody_gets_the_page_if_the_account_is_deleted_meanwhile(
        self, start, db, user, made_up, closing_fails
    ):
        user_id = user.id
        if closing_fails:
            made_up.fail_on["close cs_new"] = stripe.APIConnectionError("slow")

        def delete_it():
            with TestSessionLocal() as elsewhere:
                owner = elsewhere.get(User, user_id)
                deletion.delete_account(elsewhere, user_id, owner.hashed_password, 0)

        response, _ = start(during=delete_it)
        assert response.status_code == 401
        assert "checkout.example" not in response.text
        assert made_up.closed == ([] if closing_fails else ["cs_new"])

    def test_old_ones_are_cleared_out(self, start, db, user, other):
        has_opened(db, other, "cs_a", "old", timedelta(days=31))
        has_opened(db, other, "cs_b", "kept", timedelta(days=29))
        start()
        db.expire_all()
        references = {c.reference for c in db.query(StripeCheckout)}
        assert "kept" in references and "old" not in references

    def test_they_are_kept_for_longer_than_a_page_can_be_paid_on(self):
        assert timedelta(hours=24) < subscriptions.CHECKOUT_LIFETIME
        assert subscriptions.CHECKOUT_LIFETIME < subscriptions.CHECKOUT_KEPT


def test_the_session_rows_are_gone_too(db, ask, user):
    assert ask().status_code == 204
    assert db.query(SignInSession).count() == 0


def test_the_worker_is_quiet_about_a_job_that_was_deleted(db, user, monkeypatch, caplog):
    job = AnalysisJob(user_id=user.id, ticker="KO")
    db.add(job)
    db.commit()
    job_id, user_id, hashed = job.id, user.id, user.hashed_password

    def delete_meanwhile(self, db, job):
        with TestSessionLocal() as elsewhere:
            deletion.delete_account(elsewhere, user_id, hashed, 0)
        return None

    monkeypatch.setattr(worker, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(Orchestrator, "run_analysis", delete_meanwhile)
    with caplog.at_level(logging.INFO, logger="stock_analyzer"):
        worker._run_one(job_id, "KO")
    assert f"Account deleted: user {user_id}" in caplog.text
    assert [r.message for r in caplog.records if r.levelno >= logging.WARNING] == []
