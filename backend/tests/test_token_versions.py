"""
What each token may be used for, and what a password reset ends.

Every kind of token is signed with the same key, so each use has to check that
it was given the right kind.
"""

import pytest
from sqlalchemy.orm import Session

from app import crud, manage
from app.core import security
from tests.conftest import TestSessionLocal

NEW_PASSWORD = "Different456"
TIMED = ("password_reset", "email_verify")


def sign_in(client, email, password) -> dict:
    response = client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200
    return response.json()


def me(client, token) -> int:
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code


def refresh(client, token):
    return client.post("/api/v1/auth/refresh", json={"refresh_token": token})


def reset(client, token, password=NEW_PASSWORD) -> int:
    return client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": password}
    ).status_code


@pytest.fixture
def reset_link(db: Session, test_user):
    """Makes the token of a new reset link."""

    def make() -> str:
        user = crud.get_user_by_email(db, test_user["email"])
        db.refresh(user)
        return security.generate_timed_token(
            user.email, "password_reset", version=user.token_version
        )

    return make


class TestWhatATokenIsFor:
    def test_a_refresh_token_is_not_a_login(self, client, test_user):
        tokens = sign_in(client, **test_user)
        assert me(client, tokens["access_token"]) == 200
        assert me(client, tokens["refresh_token"]) == 401

    @pytest.mark.parametrize("purpose", TIMED)
    def test_an_emailed_links_token_is_not_a_login(self, client, test_user, purpose):
        token = security.generate_timed_token(test_user["email"], purpose)
        assert me(client, token) == 401
        assert refresh(client, token).status_code == 401

    def test_an_access_token_cannot_be_refreshed(self, client, test_user):
        assert refresh(client, sign_in(client, **test_user)["access_token"]).status_code == 401

    def test_a_login_or_verification_link_cannot_set_a_password(self, client, test_user):
        tokens = sign_in(client, **test_user)
        verify = security.generate_timed_token(test_user["email"], "email_verify")
        for token in (tokens["access_token"], tokens["refresh_token"], verify):
            assert reset(client, token) == 400
        sign_in(client, **test_user)


class TestAPasswordReset:
    def test_it_ends_every_session_and_the_link(self, client, test_user, reset_link):
        before = [sign_in(client, **test_user) for _ in range(2)]
        renewed = refresh(client, before[0]["refresh_token"]).json()
        link, other_link = reset_link(), reset_link()
        assert reset(client, link) == 200

        for tokens in (*before, renewed):
            assert me(client, tokens["access_token"]) == 401
            assert refresh(client, tokens["refresh_token"]).status_code == 401
        assert reset(client, link, "Another789") == 400
        assert reset(client, other_link, "Another789") == 400

        # The refused resets changed nothing, and new sessions work.
        after = sign_in(client, test_user["email"], NEW_PASSWORD)
        assert me(client, after["access_token"]) == 200
        renewed = refresh(client, after["refresh_token"]).json()
        assert me(client, renewed["access_token"]) == 200

    def test_a_later_link_works(self, client, test_user, reset_link):
        assert reset(client, reset_link()) == 200
        assert reset(client, reset_link(), "Another789") == 200
        sign_in(client, test_user["email"], "Another789")

    def test_the_emailed_and_operator_links_both_work_after_a_reset(
        self, client, test_user, reset_link, monkeypatch, capsys
    ):
        """Both have to carry the account's number, which is no longer 0."""
        assert reset(client, reset_link()) == 200
        sent = []
        email_service = "app.api.v1.endpoints_auth.email_service"
        monkeypatch.setattr(f"{email_service}.can_deliver", lambda: True)
        monkeypatch.setattr(
            f"{email_service}.send_password_reset_email", lambda to, token: sent.append(token)
        )
        client.post("/api/v1/auth/forgot-password", json={"email": test_user["email"]})
        assert [reset(client, token) for token in sent] == [200]

        monkeypatch.setattr(manage, "SessionLocal", TestSessionLocal)
        assert manage.main(["reset-link", test_user["email"]]) == 0
        assert reset(client, capsys.readouterr().out.strip().split("token=")[-1]) == 200

    def test_another_users_sessions_go_on(self, client, test_user, reset_link):
        other = {"email": "other@example.com", "password": "OtherPass123"}
        assert client.post("/api/v1/auth/register", json=other).status_code == 201
        theirs = sign_in(client, **other)
        assert reset(client, reset_link()) == 200
        assert me(client, theirs["access_token"]) == 200
        assert refresh(client, theirs["refresh_token"]).status_code == 200

    def test_two_requests_that_both_read_the_account_first(self, db, test_user):
        """Only one may win: each has seen a link that is still good."""
        with TestSessionLocal() as second:
            stale = crud.get_user_by_email(second, test_user["email"])
            assert stale.token_version == 0
            email = test_user["email"]
            assert crud.reset_user_password(db, email, "first", token_version=0)
            # It still holds the old account, as a request that came second would.
            assert stale.token_version == 0
            assert crud.reset_user_password(second, email, "second", token_version=0) is None
        db.expire_all()
        user = crud.get_user_by_email(db, test_user["email"])
        assert (user.hashed_password, user.token_version) == ("first", 1)


class TestTokensFromBeforeThereWasAVersion:
    """Nobody is signed out by the deploy, but a reset has to end these too."""

    def old(self, email, **claims) -> str:
        from datetime import datetime, timedelta, timezone

        from jose import jwt

        from app.core.config import settings

        expires = datetime.now(timezone.utc) + timedelta(minutes=5)
        return jwt.encode(
            {"sub": email, "exp": expires, **claims},
            settings.SECRET_KEY,
            algorithm=settings.ALGORITHM,
        )

    def test_they_work_until_a_reset(self, client, test_user):
        email = test_user["email"]
        access = self.old(email, type="access")
        renewable = self.old(email, type="refresh")
        link = self.old(email, purpose="password_reset")
        assert me(client, access) == 200
        assert refresh(client, renewable).status_code == 200

        assert reset(client, link) == 200
        assert me(client, access) == 401
        assert refresh(client, renewable).status_code == 401
        assert reset(client, link, "Another789") == 400

    def test_a_verification_link_works_after_a_reset(self, client, db, test_user, reset_link):
        link = self.old(test_user["email"], purpose="email_verify")
        assert reset(client, reset_link()) == 200
        assert client.post("/api/v1/auth/verify-email", json={"token": link}).status_code == 200
        assert crud.get_user_by_email(db, test_user["email"]).is_verified
