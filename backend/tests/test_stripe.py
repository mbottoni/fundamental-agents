"""
Stripe's signature check on events, and the requests users make to Stripe.

What is done with a signed event is in test_stripe_events.py.
"""

import logging

import pytest
import stripe
from fastapi.testclient import TestClient

from app import crud
from app.api.v1 import endpoints_stripe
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

        monkeypatch.setattr(
            endpoints_stripe.stripe.Webhook, "construct_event", raise_value_error
        )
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

    def test_the_hosted_checkout_url_is_returned(self, client: TestClient, auth_headers, monkeypatch):
        monkeypatch.setattr(endpoints_stripe.settings, "STRIPE_PREMIUM_PRICE_ID", "price_123")
        monkeypatch.setattr(
            endpoints_stripe.stripe.checkout.Session,
            "create",
            classmethod(
                lambda cls, **kwargs: type(
                    "S", (), {"id": "cs_test_123", "url": "https://checkout.stripe.com/c/pay/cs_test_123"}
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

    def test_without_a_customer_id_it_reports_no_subscription(self, client: TestClient, auth_headers):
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
            assert kwargs["subscription_data"] == {"metadata": {"user_id": str(user.id)}}
            assert kwargs["client_reference_id"] == str(user.id)
            return session

        monkeypatch.setattr(endpoints_stripe.stripe.checkout.Session, "create", create)

        def start(subscription_id, status) -> int:
            user.stripe_subscription_id, user.subscription_status = subscription_id, status
            db.commit()
            return client.post(
                "/api/v1/stripe/create-checkout-session",
                headers=auth_headers,
                json={"user_id": 999, "metadata": {"user_id": "999"}},
            ).status_code

        return start

    @pytest.mark.parametrize(
        "status", ["active", "past_due", "unpaid", "paused", "incomplete"]
    )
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


class TestPortal:
    def test_requires_authentication(self, client: TestClient):
        assert client.post("/api/v1/stripe/portal-session").status_code == 401

    def test_it_needs_a_customer(self, client, auth_headers):
        response = client.post("/api/v1/stripe/portal-session", headers=auth_headers)
        assert response.status_code == 400

    @pytest.fixture
    def customer(self, db, auth_headers):
        user = crud.get_user_by_email(db, "test@example.com")
        user.stripe_customer_id = "cus_mine"
        db.commit()

    def test_it_opens_the_users_own_page(self, client, auth_headers, customer, monkeypatch):
        asked = {}

        def create(**kwargs):
            asked.update(kwargs)
            return type("S", (), {"url": "https://billing.stripe.com/p/1"})()

        monkeypatch.setattr(endpoints_stripe.stripe.billing_portal.Session, "create", create)
        response = client.post("/api/v1/stripe/portal-session", headers=auth_headers)
        assert response.json() == {"url": "https://billing.stripe.com/p/1"}
        assert asked["customer"] == "cus_mine"
        assert asked["return_url"].endswith("/account")


@pytest.mark.parametrize("path", ["create-checkout-session", "cancel-subscription", "portal-session"])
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
        response = client.post(f"/api/v1/stripe/{path}", headers=auth_headers)
    assert response.status_code == 502
    assert "email_invalid" in caplog.text
    assert "private@example.com" not in caplog.text + response.text
