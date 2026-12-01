"""
What a signed Stripe event changes, however late, often or out of order.

Stripe is made up here: a set of subscriptions with a status each, which the
app asks for. Checking the signature is Stripe's own code, so it is replaced.
"""

import asyncio
import itertools
import logging
import threading
import uuid
from datetime import datetime, timezone

import pytest
import stripe

from app import crud
from app.api.v1 import endpoints_stripe
from app.models.stripe_checkout import StripeCheckout
from app.models.stripe_event import StripeEvent
from app.models.stripe_subscription import StripeSubscription
from app.services import subscriptions

END = 1_800_000_000


class MadeUpStripe:
    def __init__(self) -> None:
        self.subscriptions: dict[str, dict] = {}
        self.errors: dict[str, Exception] = {}
        self.asked: list[str] = []
        self.on_the_event_loop: list[bool] = []

    def has(self, id: str, status: str, customer="cus_1", created=100, **more) -> None:
        self.subscriptions[id] = {
            "id": id, "status": status, "customer": customer, "created": created,
            "current_period_end": END, **more,
        }  # fmt: skip

    def retrieve(self, id: str) -> dict:
        self.asked.append(id)
        try:
            asyncio.get_running_loop()
            self.on_the_event_loop.append(True)
        except RuntimeError:
            self.on_the_event_loop.append(False)
        if id in self.errors:
            raise self.errors[id]
        if id not in self.subscriptions:
            raise stripe.InvalidRequestError("No such", param="id", code="resource_missing")
        return dict(self.subscriptions[id])


@pytest.fixture
def made_up(monkeypatch) -> MadeUpStripe:
    fake = MadeUpStripe()
    monkeypatch.setattr(stripe.Subscription, "retrieve", fake.retrieve)
    return fake


@pytest.fixture
def user(db, test_user):
    return crud.get_user_by_email(db, test_user["email"])


@pytest.fixture
def deliver(client, monkeypatch, made_up):
    numbers = itertools.count(1)

    def send(event_type: str, thing: dict, event_id=None):
        event = {
            "id": event_id or f"evt_{next(numbers)}",
            "type": event_type,
            "created": 1_700_000_000,
            "data": {"object": thing},
        }
        monkeypatch.setattr(
            endpoints_stripe.stripe.Webhook, "construct_event", lambda **kwargs: event
        )
        return client.post(
            "/api/v1/stripe/webhook", json={}, headers={"stripe-signature": "signed"}
        )

    return send


def checkout(user, subscription="sub_1", customer="cus_1") -> tuple[str, dict]:
    return "checkout.session.completed", {
        "id": "cs_1",
        "client_reference_id": user.account_key,
        "customer": customer,
        "subscription": subscription,
        "customer_details": {"email": "private@example.com", "name": "Private Name"},
    }


def change(kind: str, subscription="sub_1", customer="cus_1") -> tuple[str, dict]:
    return f"customer.subscription.{kind}", {"id": subscription, "customer": customer}


def invoice(kind: str, subscription="sub_1", customer="cus_1") -> tuple[str, dict]:
    return f"invoice.{kind}", {
        "id": "in_1", "customer": customer, "subscription": subscription,
        "customer_email": "private@example.com",
    }  # fmt: skip


@pytest.fixture
def subscribed(deliver, made_up, db, user):
    made_up.has("sub_1", "active")
    assert deliver(*checkout(user)).json() == {"status": "success"}
    db.refresh(user)
    made_up.asked.clear()
    return user


class TestWhatStripeSaysNow:
    def test_a_checkout_gives_premium(self, subscribed):
        assert subscribed.subscription_status == "active"
        assert subscribed.stripe_customer_id == "cus_1"
        assert subscribed.stripe_subscription_id == "sub_1"
        end = subscribed.subscription_period_end.replace(tzinfo=timezone.utc)
        assert end == datetime.fromtimestamp(END, timezone.utc)

    def test_a_late_paid_invoice_does_not_bring_back_a_cancelled_one(
        self, deliver, made_up, db, subscribed
    ):
        """The event that gave premium back, for nothing."""
        made_up.has("sub_1", "canceled")
        deliver(*change("deleted"))
        assert deliver(*invoice("paid")).status_code == 200
        db.refresh(subscribed)
        assert subscribed.subscription_status == "cancelled"

    @pytest.mark.parametrize("status", ["active", "canceled", "past_due"])
    def test_the_order_never_matters(self, deliver, made_up, db, subscribed, status):
        made_up.has("sub_1", status)
        events = [change("updated"), change("deleted"), invoice("payment_failed"), invoice("paid")]
        for order in itertools.permutations(events):
            subscribed.subscription_status = "something else"
            db.commit()
            for event in order:
                deliver(*event)
                db.refresh(subscribed)
                expected = {"canceled": "cancelled"}.get(status, status)
                assert subscribed.subscription_status == expected

    @pytest.mark.parametrize("event_type", sorted(subscriptions.HANDLED - {subscriptions.CHECKOUT}))
    def test_every_kind_of_event_is_acted_on(self, deliver, made_up, db, subscribed, event_type):
        made_up.has("sub_1", "unpaid")
        group, kind = event_type.rsplit(".", 1)
        deliver(*(invoice(kind) if group == "invoice" else change(kind)))
        db.refresh(subscribed)
        assert subscribed.subscription_status == "unpaid"

    @pytest.mark.parametrize(
        "stripes, saved",
        [
            ("active", "active"), ("trialing", "active"), ("past_due", "past_due"),
            ("unpaid", "unpaid"), ("paused", "paused"), ("incomplete", "incomplete"),
            ("canceled", "cancelled"), ("incomplete_expired", "cancelled"),
            ("one added later", "one added later"),
        ],
    )  # fmt: skip
    def test_only_a_paid_or_trial_one_gives_premium(
        self, deliver, made_up, db, subscribed, stripes, saved
    ):
        made_up.has("sub_1", stripes)
        deliver(*change("updated"))
        db.refresh(subscribed)
        assert subscribed.subscription_status == saved

    def test_a_checkout_that_is_not_paid_yet_gives_nothing(self, deliver, made_up, db, user):
        made_up.has("sub_1", "incomplete")
        deliver(*checkout(user))
        db.refresh(user)
        assert user.subscription_status == "incomplete"

    def test_newer_versions_of_stripes_api(self, deliver, made_up, db, subscribed):
        later = END + 86400
        made_up.has(
            "sub_1", "past_due", current_period_end=None,
            items={"data": [{"current_period_end": later}]},
        )  # fmt: skip
        event_type, thing = invoice("payment_failed")
        del thing["subscription"]
        thing["parent"] = {"subscription_details": {"subscription": "sub_1"}}
        deliver(event_type, thing)
        db.refresh(subscribed)
        assert subscribed.subscription_status == "past_due"
        end = subscribed.subscription_period_end.replace(tzinfo=timezone.utc)
        assert end == datetime.fromtimestamp(later, timezone.utc)


class TestTwoSubscriptions:
    @pytest.mark.parametrize("customer", ["cus_1", "cus_2"])
    def test_a_late_event_about_the_old_one_does_not_end_the_new_one(
        self, deliver, made_up, db, subscribed, customer
    ):
        made_up.has("sub_1", "canceled")
        made_up.has("sub_2", "active", customer=customer, created=200)
        deliver(*checkout(subscribed, "sub_2", customer))
        for event in (checkout(subscribed), change("deleted"), invoice("paid")):
            deliver(*event)
            db.refresh(subscribed)
            assert subscribed.subscription_status == "active"
            assert subscribed.stripe_subscription_id == "sub_2"
            assert subscribed.stripe_customer_id == customer

    @pytest.mark.parametrize(
        "old, new, kept",
        [
            ("active", "incomplete", "sub_1"), ("past_due", "active", "sub_2"),
            ("canceled", "canceled", "sub_2"), ("active", "trialing", "sub_2"),
            ("past_due", "unpaid", "sub_1"), ("unpaid", "canceled", "sub_1"),
            ("canceled", "one added later", "sub_1"),
        ],
    )  # fmt: skip
    @pytest.mark.parametrize("late", [False, True])
    def test_the_better_one_is_kept_then_the_newer(
        self, deliver, made_up, db, user, old, new, kept, late
    ):
        made_up.has("sub_1", old, created=100)
        made_up.has("sub_2", new, created=200)
        for name in ("sub_2", "sub_1") if late else ("sub_1", "sub_2"):
            deliver(*checkout(user, name))
        db.refresh(user)
        assert user.stripe_subscription_id == kept

    def test_two_that_have_not_ended_are_reported(self, deliver, made_up, subscribed, caplog):
        """Both can be charged, so someone has to look."""
        made_up.has("sub_2", "past_due", created=200)
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            deliver(*checkout(subscribed, "sub_2"))
        assert f"User {subscribed.id} has more than one subscription" in caplog.text

    def test_an_old_one_stripe_no_longer_has_is_replaced(self, deliver, made_up, db, subscribed):
        """Such as one made with test keys."""
        del made_up.subscriptions["sub_1"]
        made_up.has("sub_2", "active", customer="cus_2")
        assert deliver(*checkout(subscribed, "sub_2", "cus_2")).json() == {"status": "success"}
        db.refresh(subscribed)
        assert subscribed.stripe_subscription_id == "sub_2"


class TestWhoseItIs:
    """With two subscriptions, each can have its own customer (#138)."""

    @pytest.fixture
    def two(self, deliver, made_up, db, subscribed):
        made_up.has(
            "sub_2", "active", customer="cus_2", created=200,
            metadata={"account": subscribed.account_key},
        )  # fmt: skip
        deliver(*checkout(subscribed, "sub_2", "cus_2"))
        db.refresh(subscribed)
        assert subscribed.stripe_subscription_id == "sub_2"
        made_up.asked.clear()
        return subscribed

    @pytest.mark.parametrize("first, left", [("sub_2", "sub_1"), ("sub_1", "sub_2")])
    def test_when_one_ends_the_other_still_gives_premium(
        self, deliver, made_up, db, two, first, left
    ):
        """It used to be lost while the other was still paid for."""
        made_up.subscriptions[first]["status"] = "canceled"
        deliver(*change("deleted", first, made_up.subscriptions[first]["customer"]))
        db.refresh(two)
        assert (two.subscription_status, two.stripe_subscription_id) == ("active", left)
        assert two.stripe_customer_id == made_up.subscriptions[left]["customer"]
        assert subscriptions.unfinished(db, two) == [left]

        made_up.subscriptions[left]["status"] = "canceled"
        deliver(*change("deleted", left, made_up.subscriptions[left]["customer"]))
        db.refresh(two)
        assert two.subscription_status == "cancelled"
        assert subscriptions.unfinished(db, two) == []

    def test_every_unfinished_one_is_listed(self, deliver, made_up, db, two):
        assert subscriptions.unfinished(db, two) == ["sub_1", "sub_2"]

    def test_ones_that_have_ended_are_not_asked_about_again(self, deliver, made_up, db, two):
        """The account is locked for as long as this takes."""
        for number, status in enumerate(("canceled", "incomplete_expired"), start=3):
            made_up.has(f"sub_{number}", status, customer="cus_1")
            deliver(*change("updated", f"sub_{number}"))
        made_up.asked.clear()
        deliver(*change("updated", "sub_1"))
        assert made_up.asked == ["sub_1", "sub_2"]

    def test_one_stripe_no_longer_has_is_asked_about_once(self, deliver, made_up, db, two):
        del made_up.subscriptions["sub_2"]
        deliver(*change("updated", "sub_1"))
        db.refresh(two)
        assert (two.subscription_status, two.stripe_subscription_id) == ("active", "sub_1")
        assert subscriptions.unfinished(db, two) == ["sub_1"]
        made_up.asked.clear()
        deliver(*change("updated", "sub_1"))
        assert made_up.asked == ["sub_1"]

    def test_the_wrong_key_does_not_end_any(self, deliver, made_up, db, two):
        """Then Stripe has none of them, not even the one the event is about."""
        made_up.subscriptions.clear()
        assert deliver(*change("updated", "sub_1")).status_code == 503
        db.refresh(two)
        assert two.subscription_status == "active"
        assert subscriptions.unfinished(db, two) == ["sub_1", "sub_2"]

    @pytest.mark.parametrize("event", [invoice, change], ids=["invoice", "subscription"])
    def test_an_event_before_its_checkout_finds_the_account(
        self, deliver, made_up, db, user, event
    ):
        made_up.has("sub_7", "active", customer="cus_7", metadata={"account": user.account_key})
        deliver(*event("paid" if event is invoice else "created", "sub_7", "cus_7"))
        db.refresh(user)
        assert (user.subscription_status, user.stripe_customer_id) == ("active", "cus_7")

    @pytest.mark.parametrize("event_is_checkout", [True, False])
    @pytest.mark.parametrize(
        "extra", [{}, {"checkout": "no-such-reference"}, {"account": "no-such-key"}]
    )
    def test_an_accounts_number_is_never_proof(
        self, deliver, made_up, db, user, caplog, event_is_checkout, extra
    ):
        """After a restored backup, it can be someone else's number (#142)."""
        made_up.has(
            "sub_7", "active", customer="cus_7", metadata={"user_id": str(user.id), **extra}
        )
        event_type, thing = (
            checkout(user, "sub_7", "cus_7")
            if event_is_checkout
            else change("created", "sub_7", "cus_7")
        )
        if event_is_checkout:
            thing["client_reference_id"] = str(user.id)
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            assert deliver(event_type, thing).json() == {"status": "ignored"}
        assert "no account we can be sure of" in caplog.text
        db.refresh(user)
        assert (user.subscription_status, user.stripe_customer_id) == ("free", None)
        assert db.query(StripeSubscription).count() == 0

    @pytest.mark.parametrize("event_is_checkout", [True, False])
    def test_a_checkout_from_before_there_were_keys_is_found_by_its_reference(
        self, deliver, made_up, db, user, event_is_checkout
    ):
        """Even if its number has become someone else's."""
        db.add(StripeCheckout(reference="a-reference", session_id="cs_1", user_id=user.id))
        db.commit()
        made_up.has(
            "sub_7", "active", customer="cus_7",
            metadata={"user_id": "999999", "checkout": "a-reference"},
        )  # fmt: skip
        event_type, thing = (
            checkout(user, "sub_7", "cus_7")
            if event_is_checkout
            else change("created", "sub_7", "cus_7")
        )
        if event_is_checkout:
            thing["client_reference_id"] = "999999"
        deliver(event_type, thing)
        db.refresh(user)
        assert (user.subscription_status, user.stripe_customer_id) == ("active", "cus_7")

    @pytest.mark.parametrize("reference", ["no-such-reference", "", None, "their", "THEIRS", "%"])
    def test_only_the_same_reference_is_proof(self, deliver, made_up, db, user, reference):
        """Not just any, when an account has a checkout of its own."""
        db.add(StripeCheckout(reference="theirs", session_id="cs_1", user_id=user.id))
        db.commit()
        made_up.has("sub_7", "active", customer="cus_7", metadata={"checkout": reference})
        assert deliver(*change("created", "sub_7", "cus_7")).json() == {"status": "ignored"}
        db.refresh(user)
        assert (user.subscription_status, user.stripe_customer_id) == ("free", None)
        assert db.query(StripeSubscription).count() == 0

    def test_a_deleted_accounts_reference_gives_it_to_nobody(
        self, deliver, made_up, db, user, monkeypatch
    ):
        """It is cancelled instead: see test_deletion.py."""
        db.add(StripeCheckout(reference="deleted", session_id="cs_1", user_id=None))
        db.commit()
        cancelled = []

        def cancel(id):
            cancelled.append(id)
            made_up.subscriptions[id]["status"] = "canceled"
            return made_up.subscriptions[id]

        monkeypatch.setattr(stripe.Subscription, "cancel", cancel)
        made_up.has("sub_7", "active", customer="cus_7", metadata={"checkout": "deleted"})
        assert deliver(*change("created", "sub_7", "cus_7")).status_code == 200
        assert cancelled == ["sub_7"]
        db.refresh(user)
        assert user.subscription_status == "free"
        assert db.query(StripeSubscription).count() == 0

    def test_keys_are_random(self, db):
        """So that none can be guessed, or come again."""
        from app.models.user import User

        people = [User(email=f"{n}@example.com", hashed_password="x") for n in range(20)]
        db.add_all(people)
        db.commit()
        keys = {person.account_key for person in people}
        assert len(keys) == 20
        assert {uuid.UUID(key).version for key in keys} == {4}

    def test_a_key_and_a_reference_for_different_accounts_change_nothing(
        self, client, deliver, made_up, db, user, caplog
    ):
        other = {"email": "other@example.com", "password": "OtherPass123"}
        assert client.post("/api/v1/auth/register", json=other).status_code == 201
        them = crud.get_user_by_email(db, other["email"])
        assert them.account_key != user.account_key
        db.add(StripeCheckout(reference="theirs", session_id="cs_1", user_id=them.id))
        db.commit()
        made_up.has(
            "sub_7", "active", customer="cus_7",
            metadata={"account": user.account_key, "checkout": "theirs"},
        )  # fmt: skip
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            deliver(*change("created", "sub_7", "cus_7"))
        assert "more than one account" in caplog.text
        assert db.query(StripeSubscription).count() == 0

    def test_an_account_named_only_in_the_event_is_not_used(self, deliver, made_up, db, user):
        made_up.has("sub_7", "active", customer="cus_7", metadata={})
        event_type, thing = change("created", "sub_7", "cus_7")
        response = deliver(event_type, {**thing, "metadata": {"account": user.account_key}})
        assert response.json() == {"status": "ignored"}
        db.refresh(user)
        assert user.subscription_status == "free"

    @pytest.mark.parametrize(
        "subscription, customer", [("sub_1", "cus_9"), ("sub_9", "cus_1"), ("sub_9", "cus_2")]
    )
    def test_one_account_cannot_take_anothers(
        self, client, deliver, made_up, db, two, caplog, subscription, customer
    ):
        """By its subscription, or by either of its customers."""
        other = {"email": "other@example.com", "password": "OtherPass123"}
        assert client.post("/api/v1/auth/register", json=other).status_code == 201
        them = crud.get_user_by_email(db, other["email"])
        made_up.has(subscription, "active", customer=customer)
        made_up.asked.clear()
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            response = deliver(*checkout(them, subscription, customer))
        assert response.json() == {"status": "ignored"}
        assert "more than one account" in caplog.text
        assert made_up.asked == []
        db.refresh(them)
        assert them.subscription_status == "free"
        assert subscriptions.unfinished(db, them) == []
        assert subscriptions.unfinished(db, two) == ["sub_1", "sub_2"]

    def test_nobody_gets_premium_from_someone_elses(
        self, client, deliver, made_up, db, subscribed
    ):
        """One that is better and newer, but belongs to another account."""
        other = {"email": "other@example.com", "password": "OtherPass123"}
        assert client.post("/api/v1/auth/register", json=other).status_code == 201
        them = crud.get_user_by_email(db, other["email"])
        made_up.has("sub_9", "past_due", customer="cus_9", created=50)
        deliver(*checkout(them, "sub_9", "cus_9"))
        db.refresh(them)
        assert (them.subscription_status, them.stripe_subscription_id) == ("past_due", "sub_9")

        made_up.has("sub_9", "active", customer="cus_9", created=900)
        deliver(*change("updated", "sub_9", "cus_9"))
        made_up.has("sub_1", "canceled")
        made_up.asked.clear()
        deliver(*change("deleted"))
        db.refresh(subscribed)
        db.refresh(them)
        assert made_up.asked == ["sub_1"]
        assert subscribed.subscription_status == "cancelled"
        assert subscribed.stripe_subscription_id == "sub_1"
        assert (them.subscription_status, them.stripe_subscription_id) == ("active", "sub_9")

    def test_an_account_from_before_they_were_all_kept(self, deliver, made_up, db, user):
        """Or one that older code changed during a rollback."""
        user.stripe_customer_id, user.stripe_subscription_id = "cus_1", "sub_1"
        user.subscription_status = "active"
        db.commit()
        assert subscriptions.unfinished(db, user) == ["sub_1"]
        made_up.has("sub_1", "active")
        made_up.has("sub_2", "canceled", created=200)
        deliver(*change("deleted", "sub_2"))
        db.refresh(user)
        assert (user.subscription_status, user.stripe_subscription_id) == ("active", "sub_1")
        assert db.query(StripeSubscription).count() == 2


class TestEachEventOnce:
    def test_a_repeat_does_nothing(self, deliver, made_up, db, subscribed):
        made_up.has("sub_1", "past_due")
        assert deliver(*change("updated"), event_id="evt_x").json() == {"status": "success"}
        assert deliver(*change("updated"), event_id="evt_x").json() == {"status": "duplicate"}
        assert made_up.asked == ["sub_1"]
        assert db.query(StripeEvent).filter(StripeEvent.event_id == "evt_x").count() == 1

    @pytest.mark.parametrize("missing", [False, True])
    def test_one_that_failed_changes_nothing_and_is_tried_again(
        self, deliver, made_up, db, subscribed, missing, caplog
    ):
        """Stripe sends it again after an error. It must not count as a repeat."""
        private = "a message about private@example.com"
        made_up.errors["sub_1"] = (
            stripe.InvalidRequestError(private, param="id", code="resource_missing")
            if missing
            else stripe.APIConnectionError(private)
        )
        with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
            response = deliver(*change("deleted"), event_id="evt_x")
        assert response.status_code == 503
        assert "private@example.com" not in caplog.text + response.text
        db.refresh(subscribed)
        assert subscribed.subscription_status == "active"
        row = db.query(StripeEvent).filter(StripeEvent.event_id == "evt_x").one()
        assert (row.processed_at, row.result) == (None, None)

        made_up.errors.clear()
        made_up.has("sub_1", "canceled")
        assert deliver(*change("deleted"), event_id="evt_x").json() == {"status": "success"}
        db.refresh(subscribed)
        db.refresh(row)
        assert subscribed.subscription_status == "cancelled"
        assert row.result == "cancelled"
        assert row.processed_at is not None

    @pytest.mark.parametrize(
        "error",
        [
            stripe.APIConnectionError("slow"),
            stripe.InvalidRequestError("refused", param="id", code="not_about_it_missing"),
        ],
    )
    def test_nothing_is_saved_if_only_the_other_one_cannot_be_checked(
        self, deliver, made_up, db, subscribed, error
    ):
        """Otherwise the worse one could be kept. Only a missing one is left out."""
        made_up.errors["sub_1"] = error
        made_up.has("sub_2", "incomplete", created=200)
        assert deliver(*checkout(subscribed, "sub_2")).status_code == 503
        db.refresh(subscribed)
        assert subscribed.stripe_subscription_id == "sub_1"
        assert subscribed.subscription_status == "active"


class TestTheRecord:
    def test_it_says_what_happened_and_holds_nothing_private(
        self, deliver, made_up, db, user, caplog
    ):
        made_up.has("sub_1", "active")
        with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
            deliver(*checkout(user), event_id="evt_x")
            deliver(*invoice("paid"), event_id="evt_y")
        first, second = db.query(StripeEvent).order_by(StripeEvent.id)
        assert (first.event_id, first.type) == ("evt_x", "checkout.session.completed")
        assert (first.user_id, first.customer_id) == (user.id, "cus_1")
        assert (first.subscription_id, first.result) == ("sub_1", "active")
        sent = first.sent_at.replace(tzinfo=timezone.utc)
        assert sent == datetime.fromtimestamp(1_700_000_000, timezone.utc)

        saved = [
            str(getattr(row, column.name))
            for row in (first, second)
            for column in StripeEvent.__table__.columns
        ]
        for private in ("private@example.com", "Private Name", user.email):
            assert private not in " ".join(saved) + caplog.text

    def test_other_kinds_of_event_are_not_kept(self, deliver, db, made_up):
        response = deliver("customer.updated", {"id": "cus_1"})
        assert (response.status_code, response.json()) == (200, {"status": "ignored"})
        assert db.query(StripeEvent).count() == 0


class TestIgnored:
    """Answered with a 200, because sending them again would change nothing."""

    def check(self, response, db, made_up):
        assert (response.status_code, response.json()) == (200, {"status": "ignored"})
        row = db.query(StripeEvent).order_by(StripeEvent.id.desc()).first()
        assert row.result == "ignored" and row.processed_at and row.user_id is None
        assert made_up.asked == []

    @pytest.mark.parametrize("reference", ["not-a-key", "999999", None, "", 1, "NUMBER"])
    def test_a_checkout_for_no_account(self, deliver, db, made_up, user, reference):
        if reference == "NUMBER":
            reference = str(user.id)  # from before there were keys
        made_up.has("sub_1", "active", metadata={})
        event_type, thing = checkout(user)
        response = deliver(event_type, {**thing, "client_reference_id": reference})
        assert made_up.asked == ["sub_1"]  # to see whose it is
        made_up.asked.clear()
        self.check(response, db, made_up)
        db.refresh(user)
        assert user.subscription_status == "free"

    @pytest.mark.parametrize("field", ["customer", "subscription"])
    def test_a_checkout_without_what_it_needs(self, deliver, db, made_up, user, field):
        event_type, thing = checkout(user)
        self.check(deliver(event_type, {**thing, field: None}), db, made_up)
        db.refresh(user)
        assert user.subscription_status == "free"

    def test_an_invoice_that_is_not_for_a_subscription(self, deliver, db, made_up, subscribed):
        self.check(deliver(*invoice("paid", subscription=None)), db, made_up)

    @pytest.mark.parametrize(
        "metadata",
        [{}, None, {"account": "no-such-key"}, {"account": ""}, {"account": "1"}, {"user_id": "1"}],
    )
    def test_one_that_is_nobodys(self, deliver, db, made_up, subscribed, metadata):
        """Such as one for something else sold with the same Stripe account."""
        made_up.has("sub_9", "active", customer="cus_9", metadata=metadata)
        response = deliver(*change("updated", "sub_9", "cus_9"))
        assert made_up.asked == ["sub_9"]  # to see whose it is
        made_up.asked.clear()
        self.check(response, db, made_up)
        db.refresh(subscribed)
        assert subscribed.stripe_subscription_id == "sub_1"

    def test_a_customer_who_belongs_to_someone_else(
        self, client, deliver, db, made_up, subscribed
    ):
        other = {"email": "other@example.com", "password": "OtherPass123"}
        assert client.post("/api/v1/auth/register", json=other).status_code == 201
        them = crud.get_user_by_email(db, other["email"])
        self.check(deliver(*checkout(them)), db, made_up)
        for account, status in ((them, "free"), (subscribed, "active")):
            db.refresh(account)
            assert account.subscription_status == status


class TestWaitingForStripe:
    def test_it_is_not_on_the_event_loop(self, made_up, subscribed, deliver):
        """There is one API process, so everyone else's requests would wait."""
        deliver(*change("updated"))
        assert made_up.on_the_event_loop == [False, False]

    def test_it_is_short(self):
        """Stripe's library would wait for 80 seconds, with the account locked."""
        assert stripe.default_http_client._timeout == 10
        assert stripe.max_network_retries == 0

    def test_the_made_up_stripe_would_notice_the_event_loop(self, made_up):
        made_up.has("sub_1", "active")

        async def ask():
            made_up.retrieve("sub_1")

        thread = threading.Thread(target=lambda: asyncio.run(ask()))
        thread.start()
        thread.join()
        assert made_up.on_the_event_loop == [True]
