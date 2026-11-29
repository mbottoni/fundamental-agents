"""
What happens when the site cannot send email. It must say so, whether or not
the account exists, and an operator must still be able to reset a password.
"""

import logging
from urllib.parse import parse_qs, urlparse

import pytest

from app import manage
from app.core import email as email_service
from app.core.config import settings
from tests.conftest import TestSessionLocal

ADDRESS = "test@example.com"
NEW_PASSWORD = "BrandNew456"


@pytest.fixture
def production(monkeypatch):
    """Production with no email settings, as on the live site."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setattr(settings, name, "")


@pytest.fixture
def smtp(production, monkeypatch):
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setattr(settings, name, "set")


def forgot(client, address):
    return client.post("/api/v1/auth/forgot-password", json={"email": address})


def test_a_reset_that_cannot_be_sent_says_so_for_any_address(client, test_user, production):
    known, unknown = forgot(client, ADDRESS), forgot(client, "nobody@example.com")
    assert known.status_code == unknown.status_code == 503
    assert known.json() == unknown.json()
    assert "nothing was sent" in known.json()["detail"]


def test_resending_verification_says_so_too(client, auth_headers, production):
    response = client.post("/api/v1/auth/resend-verification", headers=auth_headers)
    assert response.status_code == 503


def test_with_email_set_up_the_answer_is_the_same_for_any_address(
    client, test_user, smtp, monkeypatch
):
    sent = []
    monkeypatch.setattr(email_service, "_send_email", lambda to, *rest: sent.append(to))
    known, unknown = forgot(client, ADDRESS), forgot(client, "nobody@example.com")
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert sent == [ADDRESS]


def test_a_reset_request_does_not_log_the_address(client, test_user, smtp, monkeypatch, caplog):
    class Broken:
        def __init__(self, *args):
            raise OSError(f"could not deliver to {ADDRESS}")

    monkeypatch.setattr(email_service.smtplib, "SMTP", Broken)
    with caplog.at_level(logging.INFO, logger="stock_analyzer"):
        forgot(client, ADDRESS)
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "Password reset requested for user" in text
    assert "Failed to send email" in text
    assert ADDRESS not in text


def test_an_operators_link_sets_a_new_password(
    client, test_user, production, monkeypatch, capsys, caplog
):
    monkeypatch.setattr(manage, "SessionLocal", TestSessionLocal)
    with caplog.at_level(logging.DEBUG):
        assert manage.main(["reset-link", ADDRESS.upper()]) == 0
    link = capsys.readouterr().out.strip().splitlines()[-1]
    assert link.startswith(f"{settings.FRONTEND_URL}/reset-password?")
    token = parse_qs(urlparse(link).query)["token"][0]
    assert token not in caplog.text

    response = client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 200

    def login(password):
        return client.post(
            "/api/v1/auth/login", data={"username": ADDRESS, "password": password}
        ).status_code

    assert login(NEW_PASSWORD) == 200
    assert login(test_user["password"]) == 401


def test_no_link_for_an_unknown_address(client, monkeypatch, capsys):
    monkeypatch.setattr(manage, "SessionLocal", TestSessionLocal)
    assert manage.main(["reset-link", "nobody@example.com"]) == 1
    assert "token" not in capsys.readouterr().out
