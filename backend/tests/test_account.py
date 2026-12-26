"""Changing a password while signed in, and signing out everywhere."""

import logging

import pytest

from app import crud
from app.core import security
from tests.test_token_versions import NEW_PASSWORD, me, refresh, reset, reset_link, sign_in

__all__ = ["reset_link"]  # a fixture


def bearer(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def change(client, tokens, current, new=NEW_PASSWORD):
    return client.post(
        "/api/v1/auth/change-password",
        json={"current_password": current, "new_password": new},
        headers=bearer(tokens),
    )


def ended(client, tokens) -> bool:
    answers = {
        me(client, tokens["access_token"]),
        refresh(client, tokens["refresh_token"]).status_code,
    }
    assert len(answers) == 1, "a session is half ended"
    return answers == {401}


@pytest.fixture
def sessions(client, test_user):
    return [sign_in(client, **test_user) for _ in range(2)]


@pytest.fixture
def someone_else(client):
    other = {"email": "other@example.com", "password": "OtherPass123"}
    assert client.post("/api/v1/auth/register", json=other).status_code == 201
    return sign_in(client, **other)


class TestChangingAPassword:
    def test_it_ends_every_other_session_but_not_this_one(
        self, client, test_user, sessions, someone_else, reset_link
    ):
        link = reset_link()
        response = change(client, sessions[0], test_user["password"])
        assert response.status_code == 200
        assert not ended(client, response.json())

        assert all(ended(client, tokens) for tokens in sessions)
        assert reset(client, link, "Another789") == 400
        assert not ended(client, someone_else)
        sign_in(client, test_user["email"], NEW_PASSWORD)
        old = {"username": test_user["email"], "password": test_user["password"]}
        assert client.post("/api/v1/auth/login", data=old).status_code == 401

    def test_a_wrong_current_password_changes_nothing(self, client, test_user, sessions):
        """The website takes a 401 or 403 as being signed out, so it is neither."""
        response = change(client, sessions[0], "WrongPass123")
        assert response.status_code == 400
        assert response.json()["detail"] == "Your current password is not correct."
        assert not any(ended(client, tokens) for tokens in sessions)
        sign_in(client, **test_user)

    def test_a_weak_password_is_refused_and_not_repeated(self, client, test_user, sessions):
        response = change(client, sessions[0], test_user["password"], "weakpassword")
        assert response.status_code == 422
        assert "uppercase" in response.text
        assert "weakpassword" not in response.text
        assert test_user["password"] not in response.text
        assert not any(ended(client, tokens) for tokens in sessions)

    def test_a_session_that_ends_meanwhile_cannot_change_it(
        self, client, db, test_user, sessions, monkeypatch
    ):
        """Such as a reset by the owner while someone else is changing it."""
        check = security.verify_password

        def reset_first(*args):
            user = crud.get_user_by_email(db, test_user["email"])
            crud.end_user_sessions(db, user)
            return check(*args)

        monkeypatch.setattr(security, "verify_password", reset_first)
        assert change(client, sessions[0], test_user["password"]).status_code == 401
        monkeypatch.undo()
        sign_in(client, **test_user)


class TestSigningOutEverywhere:
    def test_it_ends_every_session_and_reset_link(
        self, client, test_user, sessions, someone_else, reset_link
    ):
        link = reset_link()
        response = client.post("/api/v1/auth/sign-out-everywhere", headers=bearer(sessions[0]))
        assert response.status_code == 204
        assert all(ended(client, tokens) for tokens in sessions)
        assert reset(client, link) == 400
        assert not ended(client, someone_else)
        assert not ended(client, sign_in(client, **test_user))


@pytest.mark.parametrize("path", ["change-password", "sign-out-everywhere"])
def test_both_need_a_sign_in(client, path):
    body = {"current_password": "x", "new_password": NEW_PASSWORD}
    assert client.post(f"/api/v1/auth/{path}", json=body).status_code == 401


def test_neither_logs_an_address_or_a_password(client, test_user, sessions, caplog):
    with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
        tokens = change(client, sessions[0], test_user["password"]).json()
        client.post("/api/v1/auth/sign-out-everywhere", headers=bearer(tokens))
    assert "Password changed by user" in caplog.text
    assert "Every session ended for user" in caplog.text
    for private in (test_user["email"], test_user["password"], NEW_PASSWORD):
        assert private not in caplog.text
