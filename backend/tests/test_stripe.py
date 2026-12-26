"""
Stripe's signature check on events, and the requests users make to Stripe.

What is done with a signed event is in test_stripe_events.py.
"""

import logging
from datetime import datetime, timezone

import pytest
import stripe
from fastapi.testclient import TestClient

from app import crud
from app.api.v1 import endpoints_stripe
from app.core.config import settings
from app.models.stripe_subscription import StripeSubscription


class TestWebhookSecurity:
    def test_missing_signature_is_rejected(self, client: TestClient):
        assert client.post("/api/v1/stripe/webhook", json={}).status_code == 400

    def test_invalid_signature_is_rejected(self, client: TestClient, monkeypatch):
        def raise_signature_error(payload, sig_header, secret):
            raise stripe.error.SignatureVerificationError("bad", sig_header)

        monkeypatch.setattr(
            endpoints_stripe.stripe.Webhook, "construct_event", raise_signature_error
        )
        response = client.post(
            "/api/v1/stripe/webhook", json={}, headers={"stripe-signature": "forged"}
        )
        assert response.status_code == 400

    def test_malformed_payload_is_rejected(self, client: TestClient, monkeypatch):
        def raise_value_error(payload, sig_header, secret):
            raise ValueError("not json")

        monkeypatch.setattr(endpoints_stripe.stripe.Webhook, "construct_event", raise_value_error)
        response = client.post(
            "/api/v1/stripe/webhook", json={}, headers={"stripe-signature": "sig"}
        )
        assert response.status_code == 400


class TestCheckoutSession:
    def test_requires_authentication(self, client: TestClient):
        assert client.post("/api/v1/stripe/create-checkout-session").status_code == 401

    def test_unconfigured_price_id_is_reported(self, client: TestClient, auth_headers, monkeypatch):
        monkeypatch.setattr(endpoints_stripe.settings, "STRIPE_PREMIUM_PRICE_ID", "")
        response = client.post("/api/v1/stripe/create-checkout-session", headers=auth_headers)
        assert response.status_code == 503

    def test_the_hosted_checkout_url_is_returned(
        self, client: TestClient, auth_headers, monkeypatch
    ):
        monkeypatch.setattr(endpoints_stripe.settings, "STRIPE_PREMIUM_PRICE_ID", "price_123")
        monkeypatch.setattr(
            endpoints_stripe.stripe.checkout.Session,
            "create",
            classmethod(
                lambda cls, **kwargs: type(
                    "S",
                    (),
                    {"id": "cs_test_123", "url": "https://checkout.stripe.com/c/pay/cs_test_123"},
                )()
            ),
        )
        response = client.post("/api/v1/stripe/create-checkout-session", headers=auth_headers)
        assert response.status_code == 200
        assert response.json() == {
            "sessionId": "cs_test_123",
            # The frontend navigates here; it has no Stripe key of its own.
            "url": "https://checkout.stripe.com/c/pay/cs_test_123",
        }

    def test_provider_errors_are_not_leaked(self, client: TestClient, auth_headers, monkeypatch):
        monkeypatch.setattr(endpoints_stripe.settings, "STRIPE_PREMIUM_PRICE_ID", "price_123")

        def explode(cls, **kwargs):
            raise stripe.error.StripeError("card declined: internal detail")

        monkeypatch.setattr(
            endpoints_stripe.stripe.checkout.Session, "create", classmethod(explode)
        )
        response = client.post("/api/v1/stripe/create-checkout-session", headers=auth_headers)
        assert response.status_code == 502
        assert "internal detail" not in response.json()["detail"]


class TestCancelSubscription:
    def test_requires_authentication(self, client: TestClient):
        assert client.post("/api/v1/stripe/cancel-subscription").status_code == 401

    def test_without_a_customer_id_it_reports_no_subscription(
        self, client: TestClient, auth_headers
    ):
        response = client.post("/api/v1/stripe/cancel-subscription", headers=auth_headers)
        assert response.status_code == 400


class TestASecondSubscription:
    @pytest.fixture
    def checkout(self, client, auth_headers, db, monkeypatch):
        monkeypatch.setattr(endpoints_stripe.settings, "STRIPE_PREMIUM_PRICE_ID", "price_123")
        session = type("S", (), {"id": "cs_1", "url": "https://checkout.stripe.com/1"})()
        user = crud.get_user_by_email(db, "test@example.com")

        def create(**kwargs):
            # Not something the request can choose: see the body sent below.
            metadata = kwargs["subscription_data"]["metadata"]
            # Never the account's number, which someone else can get later.
            assert set(metadata) == {"account", "checkout"}
            assert metadata["account"] == user.account_key
            assert kwargs["client_reference_id"] == user.account_key
            assert len(user.account_key) == 32
            return session

        monkeypatch.setattr(endpoints_stripe.stripe.checkout.Session, "create", create)

        def start(subscription_id, status) -> int:
            user.stripe_subscription_id, user.subscription_status = subscription_id, status
            db.commit()
            return client.post(
                "/api/v1/stripe/create-checkout-session",
                headers=auth_headers,
                json={"account": "someone", "metadata": {"account": "someone"}},
            ).status_code

        return start

    @pytest.mark.parametrize("status", ["active", "past_due", "unpaid", "paused", "incomplete"])
    def test_it_is_refused_while_the_first_has_not_ended(self, checkout, status):
        assert checkout("sub_1", status) == 409

    def test_it_is_allowed_after_the_first_has_ended(self, checkout):
        assert checkout("sub_1", "cancelled") == 200

    def test_premium_by_address_is_not_a_subscription(self, checkout):
        assert checkout(None, "active") == 200

    @pytest.mark.parametrize(
        "statuses, expected",
        [
            (["canceled"], 200), (["canceled", "incomplete_expired", "missing"], 200),
            (["canceled", "past_due"], 409), (["one added later"], 409),
        ],
    )  # fmt: skip
    def test_stripes_own_words_decide_not_the_accounts_status(
        self, checkout, db, statuses, expected
    ):
        """An account that is premium by its address always says "active"."""
        user = crud.get_user_by_email(db, "test@example.com")
        for number, status in enumerate(statuses):
            db.add(
                StripeSubscription(
                    stripe_id=f"sub_{number}", customer_id="cus_1", user_id=user.id, status=status
                )
            )
        db.commit()
        assert checkout("sub_0", "active") == expected


@pytest.fixture
def owner(db, auth_headers):
    return crud.get_user_by_email(db, "test@example.com")


@pytest.fixture
def stranger(client, db):
    other = {"email": "other@example.com", "password": "OtherPass123"}
    assert client.post("/api/v1/auth/register", json=other).status_code == 201
    return crud.get_user_by_email(db, other["email"])


def add(db, user, stripe_id, customer, status="active", **more) -> int:
    row = StripeSubscription(
        stripe_id=stripe_id, customer_id=customer, user_id=user.id, status=status, **more
    )
    db.add(row)
    db.commit()
    return row.id


class TestWhatTheAccountPageShows:
    @pytest.fixture(autouse=True)
    def without_stripe(self, monkeypatch):
        """The page must still work when Stripe does not."""

        def fail(*args, **kwargs):
            raise AssertionError("Stripe was asked")

        monkeypatch.setattr(stripe.Subscription, "retrieve", fail)
        monkeypatch.setattr(stripe.Subscription, "list", fail)
        monkeypatch.setattr(stripe.Customer, "retrieve", fail)

    @pytest.fixture
    def look(self, client, auth_headers):
        def get():
            response = client.get("/api/v1/stripe/subscription", headers=auth_headers)
            assert response.status_code == 200
            # Stripe's ids stay on the server.
            assert "sub_" not in response.text and "cus_" not in response.text
            return response.json()

        return get

    def test_requires_authentication(self, client):
        assert client.get("/api/v1/stripe/subscription").status_code == 401

    def test_a_free_account(self, look, owner):
        assert look() == {"plan": "free", "by_address": False, "pages": []}

    def test_it_never_shows_anyone_elses(self, look, db, owner, stranger):
        add(db, stranger, "sub_9", "cus_9")
        stranger.stripe_customer_id, stranger.stripe_subscription_id = "cus_9", "sub_9"
        db.commit()
        assert look()["pages"] == []
        mine = add(db, owner, "sub_1", "cus_1", "past_due")
        (page,) = look()["pages"]
        assert page["subscription"] == mine
        assert [s["status"] for s in page["subscriptions"]] == ["past_due"]

    def test_one_page_for_each_customer(self, look, db, owner):
        end = datetime(2027, 1, 5, 12, tzinfo=timezone.utc)
        first = add(db, owner, "sub_1", "cus_1", "active", period_end=end)
        second = add(db, owner, "sub_2", "cus_2", "trialing")
        add(db, owner, "sub_3", "cus_1", "paused")
        for number, status in enumerate(("canceled", "incomplete_expired", "missing")):
            add(db, owner, f"sub_old{number}", f"cus_old{number}", status)
        pages = look()["pages"]
        assert [page["subscription"] for page in pages] == [first, second]
        assert [[s["status"] for s in page["subscriptions"]] for page in pages] == [
            ["active", "paused"], ["trialing"],
        ]  # fmt: skip
        assert pages[0]["subscriptions"][0]["period_end"].startswith("2027-01-05T12:00:00")

    def test_past_payments_after_the_last_one_ends(self, look, db, owner):
        add(db, owner, "sub_1", "cus_1", "canceled")
        owner.stripe_customer_id, owner.stripe_subscription_id = "cus_1", "sub_1"
        owner.subscription_status = "cancelled"
        db.commit()
        assert look() == {
            "plan": "free",
            "by_address": False,
            "pages": [{"subscription": None, "subscriptions": []}],
        }

    @pytest.mark.parametrize("has_a_row_too", [False, True])
    def test_one_from_before_they_were_all_kept(self, look, db, owner, has_a_row_too):
        """With the same customer as another, it is on that one's page."""
        owner.stripe_customer_id, owner.stripe_subscription_id = "cus_1", "sub_1"
        owner.subscription_status = "active"
        db.commit()
        row = add(db, owner, "sub_2", "cus_1", "past_due") if has_a_row_too else None
        (page,) = look()["pages"]
        assert page["subscription"] == row
        expected = ["past_due", "unknown"] if has_a_row_too else ["unknown"]
        assert [s["status"] for s in page["subscriptions"]] == expected

    @pytest.mark.parametrize("verified", [True, False])
    def test_premium_by_address_is_said_only_if_verified(
        self, look, db, owner, monkeypatch, verified
    ):
        monkeypatch.setattr(settings, "PREMIUM_EMAILS", " TEST@example.com")
        owner.is_verified = verified
        db.commit()
        seen = look()
        assert seen["by_address"] is verified
        assert seen["plan"] == ("premium" if verified else "free")
        assert seen["pages"] == []

    def test_someone_who_pays_is_never_told_it_was_given(self, look, db, owner, monkeypatch):
        """They would go on paying for what the page says is free."""
        monkeypatch.setattr(settings, "PREMIUM_EMAILS", "someone.else@example.com")
        owner.is_verified, owner.subscription_status = True, "active"
        add(db, owner, "sub_1", "cus_1")
        seen = look()
        assert (seen["plan"], seen["by_address"]) == ("premium", False)


class TestPortal:
    def test_requires_authentication(self, client: TestClient):
        assert client.post("/api/v1/stripe/portal-session", json={}).status_code == 401

    @pytest.fixture
    def opened(self, client, auth_headers, monkeypatch):
        """Opens a page. Returns the answer, and the customers Stripe was given."""
        customers: list[str] = []

        def create(*, customer, return_url):
            assert return_url.endswith("/account")
            customers.append(customer)
            return type("S", (), {"url": "https://billing.stripe.com/p/1"})()

        monkeypatch.setattr(endpoints_stripe.stripe.billing_portal.Session, "create", create)

        def send(**body):
            response = client.post("/api/v1/stripe/portal-session", headers=auth_headers, json=body)
            return response, customers

        return send

    def test_it_opens_the_accounts_own_page(self, opened, db, owner):
        owner.stripe_customer_id = "cus_mine"
        db.commit()
        response, customers = opened()
        assert response.json() == {"url": "https://billing.stripe.com/p/1"}
        assert customers == ["cus_mine"]

    def test_each_customer_has_its_own(self, opened, db, owner):
        owner.stripe_customer_id = "cus_1"
        db.commit()
        rows = [add(db, owner, f"sub_{n}", f"cus_{n}") for n in (1, 2)]
        for row in rows:
            assert opened(subscription=row)[0].status_code == 200
        assert opened()[1] == ["cus_1", "cus_2", "cus_1"]

    def test_nobody_can_open_anyone_elses(self, opened, db, owner, stranger):
        """Nor find out whether it exists."""
        owner.stripe_customer_id, stranger.stripe_customer_id = "cus_mine", "cus_theirs"
        db.commit()
        theirs = add(db, stranger, "sub_9", "cus_theirs")
        refused, customers = opened(subscription=theirs)
        missing, _ = opened(subscription=999999)
        assert refused.status_code == missing.status_code == 404
        assert refused.json() == missing.json()
        assert opened(subscription=0)[0].status_code == 404
        # Nor by naming a customer, which is not something a request can do.
        opened(customer="cus_theirs", customer_id="cus_theirs", stripe_customer_id="cus_theirs")
        assert customers == ["cus_mine"]

    def test_there_has_to_be_one(self, opened, owner):
        response, customers = opened()
        assert (response.status_code, customers) == (404, [])


@pytest.mark.parametrize(
    "path", ["create-checkout-session", "cancel-subscription", "portal-session"]
)
def test_stripes_message_is_neither_logged_nor_shown(
    client, auth_headers, db, monkeypatch, caplog, path
):
    """It can hold an email address, such as "Invalid email address: ..."."""
    monkeypatch.setattr(endpoints_stripe.settings, "STRIPE_PREMIUM_PRICE_ID", "price_123")
    crud.get_user_by_email(db, "test@example.com").stripe_customer_id = "cus_mine"
    db.commit()

    def fail(*args, **kwargs):
        raise stripe.InvalidRequestError(
            "Invalid email address: private@example.com", param="x", code="email_invalid"
        )

    for resource, method in (
        (stripe.checkout.Session, "create"),
        (stripe.Subscription, "list"),
        (stripe.billing_portal.Session, "create"),
    ):
        monkeypatch.setattr(resource, method, fail)
    with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
        response = client.post(f"/api/v1/stripe/{path}", headers=auth_headers, json={})
    assert response.status_code == 502
    assert "email_invalid" in caplog.text
    assert "private@example.com" not in caplog.text + response.text
