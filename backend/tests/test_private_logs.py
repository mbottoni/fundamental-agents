"""
An email address must not reach the live site's log.

In development, unsent emails are printed on purpose, so these tests run as
production.
"""

import logging

import pytest

from app import crud
from app.core import rate_limit, security
from app.core.config import settings

ADDRESS = "Private.Person@example.com"
PASSWORD = "TestPass123"


@pytest.fixture(autouse=True)
def production_log(monkeypatch, caplog):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setattr(settings, name, "")
    with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
        yield caplog


def register(client) -> int:
    response = client.post(
        "/api/v1/auth/register", json={"email": ADDRESS, "password": PASSWORD}
    )
    assert response.status_code == 201
    return response.json()["id"]


def messages(log) -> list[str]:
    """What this app logged. The test client logs its own requests."""
    return [r.getMessage() for r in log.records if r.name.startswith("stock_analyzer")]


def test_an_account_is_logged_by_its_id(client, db, production_log):
    user_id = register(client)
    for path, purpose, body in (
        ("verify-email", "email_verify", {}),
        ("reset-password", "password_reset", {"new_password": "BrandNew456"}),
    ):
        token = security.generate_timed_token(ADDRESS, purpose)
        response = client.post(f"/api/v1/auth/{path}", json={"token": token, **body})
        assert response.status_code == 200

    logged = messages(production_log)
    for action in ("Created new user", "Email verified for user", "Password reset for user"):
        assert f"{action} {user_id}" in logged
    assert crud.get_user_by_id(db, user_id).is_verified
    assert ADDRESS.lower() not in "\n".join(logged).lower()


def test_reaching_the_request_limit_does_not_log_who_did(client, monkeypatch, production_log):
    register(client)
    login = client.post(
        "/api/v1/auth/login", data={"username": ADDRESS, "password": PASSWORD}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    monkeypatch.setattr(rate_limit.limiter, "enabled", True)
    monkeypatch.setattr(rate_limit.limiter, "allow", lambda key: False)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 429
    assert client.get("/api/v1/auth/me").status_code == 429

    logged = messages(production_log)
    assert "Rate limit exceeded by a signed-in user on /api/v1/auth/me" in logged
    assert "Rate limit exceeded by an address on /api/v1/auth/me" in logged
    text = "\n".join(logged).lower()
    assert ADDRESS.lower() not in text
    assert "testclient" not in text  # the client address in these tests
