"""
What happens when the site cannot send email. It must say so, whether or not
the account exists, and an operator must still be able to reset a password.
"""

import io
import logging
import re
import smtplib
import ssl
from email import message_from_string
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
        def __init__(self, *args, **kwargs):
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


class FakeSmtp:
    """Records what is sent. `refuse` makes the sign-in fail."""

    refuse = False
    used: dict = {}

    def __init__(self, host, port, timeout=None):
        FakeSmtp.used = {"server": (host, port), "timeout": timeout}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        FakeSmtp.used["checked"] = (
            context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        )

    def login(self, user, password):
        # A password must never go over a connection that was not checked.
        assert FakeSmtp.used["checked"]
        if FakeSmtp.refuse:
            raise smtplib.SMTPAuthenticationError(535, f"bad login for {user}".encode())
        FakeSmtp.used["login"] = (user, password)

    def sendmail(self, sender, to, message):
        FakeSmtp.used.update(sender=sender, to=to, message=message_from_string(message))


@pytest.fixture
def fake_smtp(monkeypatch):
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(FakeSmtp, "refuse", False)
    # try_gmail changes these. Setting them here puts them back afterwards.
    for name in (
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "EMAILS_FROM_ADDRESS",
    ):
        monkeypatch.setattr(settings, name, getattr(settings, name))
    return FakeSmtp


def test_the_emailed_link_sets_a_new_password(client, test_user, smtp, fake_smtp):
    assert forgot(client, ADDRESS).status_code == 200
    used = fake_smtp.used
    assert (used["to"], used["timeout"]) == (ADDRESS, email_service.TIMEOUT_SECONDS)

    body = used["message"].get_payload()[0].get_payload(decode=True).decode()
    link = re.search(r'href="([^"]+)"', body).group(1)
    assert link.startswith(f"{settings.FRONTEND_URL}/reset-password?")
    token = parse_qs(urlparse(link).query)["token"][0]
    response = client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 200
    login = client.post("/api/v1/auth/login", data={"username": ADDRESS, "password": NEW_PASSWORD})
    assert login.status_code == 200


def test_the_answer_does_not_wait_for_the_email(monkeypatch, smtp, db, client, test_user):
    """Otherwise how long it takes would show whether the account exists."""
    from fastapi import BackgroundTasks

    from app import schemas
    from app.api.v1.endpoints_auth import forgot_password

    sent = []
    monkeypatch.setattr(email_service, "_send_email", lambda to, *rest: sent.append(to))
    background = BackgroundTasks()
    forgot_password(schemas.PasswordResetRequest(email=ADDRESS), background, db)
    assert (sent, len(background.tasks)) == ([], 1)


class TestTryGmail:
    PASSWORD = "abcdefghijklmnop"

    def run(self, monkeypatch):
        monkeypatch.setattr("sys.stdin", io.StringIO(f"{ADDRESS}\n{self.PASSWORD}\n"))
        return manage.main(["try-gmail"])

    def test_it_sends_to_itself_with_what_it_was_given(self, monkeypatch, fake_smtp, capsys):
        assert self.run(monkeypatch) == 0
        used = fake_smtp.used
        assert used["server"] == ("smtp.gmail.com", 587)
        assert used["login"] == (ADDRESS, self.PASSWORD)
        assert used["sender"] == used["to"] == ADDRESS
        assert self.PASSWORD not in capsys.readouterr().out

    def test_a_refusal_fails_and_shows_neither(self, monkeypatch, fake_smtp, capsys):
        monkeypatch.setattr(fake_smtp, "refuse", True)
        assert self.run(monkeypatch) == 1
        shown = "".join(capsys.readouterr())
        assert "refused" in shown
        assert ADDRESS not in shown and self.PASSWORD not in shown

    def test_so_does_any_other_failure(self, monkeypatch, fake_smtp, capsys):
        def broken(*args, **kwargs):
            raise OSError(f"cannot connect as {ADDRESS}")

        monkeypatch.setattr(email_service.smtplib, "SMTP", broken)
        assert self.run(monkeypatch) == 1
        assert ADDRESS not in "".join(capsys.readouterr())
