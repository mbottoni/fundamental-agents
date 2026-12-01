"""Refresh tokens that work once, and what happens when one comes back."""

import logging
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event

from app import crud
from app.core import security
from app.crud.crud_session import REPEAT_ALLOWED, renew_session, start_session
from app.models.sign_in_session import SignInSession
from tests.conftest import TEST_ENGINE, TestSessionLocal
from tests.test_token_versions import NEW_PASSWORD, me, refresh, sign_in


def renew(client, tokens) -> dict:
    response = refresh(client, tokens["refresh_token"])
    assert response.status_code == 200
    return response.json()


def ended(client, tokens) -> bool:
    answers = {
        me(client, tokens["access_token"]),
        refresh(client, tokens["refresh_token"]).status_code,
    }
    assert len(answers) == 1, "a session is half ended"
    return answers == {401}


@pytest.fixture
def later(db):
    """Makes every session look as if it was last renewed this long ago."""

    def change(ago: timedelta) -> None:
        db.query(SignInSession).update(
            {SignInSession.renewed_at: datetime.now(timezone.utc) - ago}
        )
        db.commit()

    return change


def test_each_new_one_works(client, test_user, later):
    tokens = sign_in(client, **test_user)
    for _ in range(4):
        tokens = renew(client, tokens)
        assert me(client, tokens["access_token"]) == 200
        later(timedelta(days=1))


def test_a_repeat_soon_after_works_and_changes_nothing(client, db, test_user, later):
    """The browser did not get the answer, or a second tab sent it too."""
    first = sign_in(client, **test_user)
    answers = [renew(client, first)]
    later(REPEAT_ALLOWED - timedelta(seconds=20))
    before = db.query(SignInSession.turn, SignInSession.renewed_at).one()
    answers += [renew(client, first) for _ in range(2)]
    # A repeat must not extend the time allowed for the next one.
    assert db.query(SignInSession.turn, SignInSession.renewed_at).one() == before

    for tokens in answers:
        assert me(client, tokens["access_token"]) == 200
    renew(client, answers[-1])


def test_the_time_allowed_is_from_the_last_refresh_not_the_one_before(
    client, test_user, later
):
    tokens = sign_in(client, **test_user)
    later(timedelta(days=1))
    renew(client, tokens)
    renew(client, tokens)


def test_one_used_again_later_ends_that_session_only(
    client, db, test_user, later, caplog
):
    stolen = sign_in(client, **test_user)
    elsewhere = sign_in(client, **test_user)
    newest = renew(client, stolen)
    later(REPEAT_ALLOWED + timedelta(seconds=20))

    with caplog.at_level(logging.WARNING, logger="stock_analyzer"):
        assert refresh(client, stolen["refresh_token"]).status_code == 401
    assert "A used refresh token came back for user" in caplog.text
    assert test_user["email"] not in caplog.text

    # Including the access tokens, which would otherwise last up to 30 minutes.
    assert ended(client, newest)
    assert me(client, stolen["access_token"]) == 401
    assert not ended(client, elsewhere)


def test_one_from_two_turns_ago_ends_it_even_if_it_is_soon(client, test_user):
    first = sign_in(client, **test_user)
    newest = renew(client, renew(client, first))
    assert refresh(client, first["refresh_token"]).status_code == 401
    assert ended(client, newest)


def test_a_slow_request_never_moves_a_session_back(client, db, test_user):
    """
    Two refreshes happen just before its update. If it had read the turn and
    then wrote its own, an old token would be new again.
    """
    user_id = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {sign_in(client, **test_user)['access_token']}"},
    ).json()["id"]
    session_id = start_session(db, user_id).id
    overtaken = []

    def overtake(conn, _cursor, statement, *_):
        if statement.startswith("UPDATE signinsessions") and not overtaken:
            overtaken.append(True)
            conn.connection.cursor().execute(
                "UPDATE signinsessions SET turn = 3 WHERE id = ?", (session_id,)
            )

    event.listen(TEST_ENGINE, "before_cursor_execute", overtake)
    try:
        assert renew_session(db, session_id, user_id, 1) is None
    finally:
        event.remove(TEST_ENGINE, "before_cursor_execute", overtake)
    assert overtaken


def test_whoever_is_second_is_noticed_when_both_have_a_copy(client, test_user, later):
    """A thief who repeats the token in time gets one too, but not for long."""
    first = sign_in(client, **test_user)
    owner, thief = renew(client, first), renew(client, first)
    later(timedelta(minutes=30))
    thief = renew(client, thief)
    later(timedelta(minutes=30))
    assert refresh(client, owner["refresh_token"]).status_code == 401
    assert ended(client, thief)


def test_a_session_cannot_be_used_for_another_account(client, db, test_user):
    other = {"email": "other@example.com", "password": "OtherPass123"}
    assert client.post("/api/v1/auth/register", json=other).status_code == 201
    theirs = sign_in(client, **other)
    session = db.query(SignInSession).one()
    data = {"sub": test_user["email"], "sid": session.id}
    assert me(client, security.create_access_token(data)) == 401
    mixed = security.create_refresh_token({**data, "turn": session.turn})
    assert refresh(client, mixed).status_code == 401
    assert not ended(client, theirs)


def test_one_from_before_there_were_sessions_starts_one(client, db, test_user):
    """So the deploy signs nobody out. What it gives is the new kind."""
    old = {
        "access_token": security.create_access_token({"sub": test_user["email"]}),
        "refresh_token": security.create_refresh_token({"sub": test_user["email"]}),
    }
    assert me(client, old["access_token"]) == 200
    tokens = renew(client, old)
    assert db.query(SignInSession).count() == 1
    newest = renew(client, renew(client, tokens))
    assert refresh(client, tokens["refresh_token"]).status_code == 401
    assert ended(client, newest)


@pytest.mark.parametrize("how", ["change-password", "sign-out-everywhere"])
def test_ending_every_session_leaves_no_rows_behind(client, db, test_user, how):
    tokens = [sign_in(client, **test_user) for _ in range(3)][0]
    body = {"current_password": test_user["password"], "new_password": NEW_PASSWORD}
    response = client.post(
        f"/api/v1/auth/{how}",
        json=body,
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert response.status_code in (200, 204)
    assert db.query(SignInSession).count() == (1 if how == "change-password" else 0)


def test_signing_in_clears_out_only_this_users_sessions_that_ran_out(client, db, test_user):
    other = {"email": "other@example.com", "password": "OtherPass123"}
    assert client.post("/api/v1/auth/register", json=other).status_code == 201
    for account in (test_user, other):
        sign_in(client, **account)
    db.query(SignInSession).update(
        {SignInSession.expires_at: datetime.now(timezone.utc) - timedelta(minutes=1)}
    )
    db.commit()
    current = sign_in(client, **test_user)
    assert db.query(SignInSession).count() == 2  # the new one, and the other user's
    assert not ended(client, current)


def test_a_renewed_session_is_kept_for_as_long_as_its_newest_token(client, db, test_user):
    tokens = sign_in(client, **test_user)
    db.query(SignInSession).update(
        {SignInSession.expires_at: datetime.now(timezone.utc) + timedelta(minutes=1)}
    )
    db.commit()
    renew(client, tokens)
    far = datetime.now(timezone.utc) + timedelta(days=6)
    assert db.query(SignInSession).filter(SignInSession.expires_at > far).count() == 1


class TestAResetJustAsASessionStarts:
    """
    Starting one saves a row, and the account is then read again. Its tokens
    must have the version that was checked, not one from a reset since then:
    that would keep someone signed in through the reset meant to lock them out.
    """

    @pytest.fixture
    def reset_first(self, test_user, monkeypatch):
        def reset_then_start(db, user_id):
            with TestSessionLocal() as other:
                crud.end_user_sessions(other, crud.get_user_by_email(other, test_user["email"]))
            return start_session(db, user_id)

        return lambda: monkeypatch.setattr(crud, "start_session", reset_then_start)

    def test_signing_in(self, client, test_user, reset_first):
        reset_first()
        assert ended(client, sign_in(client, **test_user))

    def test_a_token_from_before_there_were_sessions(self, client, test_user, reset_first):
        old = {"refresh_token": security.create_refresh_token({"sub": test_user["email"]})}
        reset_first()
        assert ended(client, renew(client, old))

    def test_changing_a_password(self, client, test_user, reset_first):
        tokens = sign_in(client, **test_user)
        reset_first()
        response = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": test_user["password"], "new_password": NEW_PASSWORD},
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert ended(client, response.json())

    def test_refreshing(self, client, test_user, monkeypatch):
        tokens = sign_in(client, **test_user)

        def renew_then_reset(*args):
            turn = renew_session(*args)
            with TestSessionLocal() as other:
                crud.end_user_sessions(other, crud.get_user_by_email(other, test_user["email"]))
            return turn

        monkeypatch.setattr(crud, "renew_session", renew_then_reset)
        answer = renew(client, tokens)
        monkeypatch.undo()
        assert ended(client, answer)


class TestLoggingOut:
    def log_out(self, client, token) -> int:
        # With no access token, which may have run out.
        response = client.post("/api/v1/auth/log-out", json={"refresh_token": token})
        assert response.content == b""
        return response.status_code

    def test_it_ends_this_session_only(self, client, test_user):
        here, elsewhere = sign_in(client, **test_user), sign_in(client, **test_user)
        assert self.log_out(client, here["refresh_token"]) == 204
        assert ended(client, here)
        assert not ended(client, elsewhere)
        assert self.log_out(client, here["refresh_token"]) == 204  # again is fine

    def test_an_older_turn_ends_it_too(self, client, test_user):
        """The browser may have missed the answer with the newest one."""
        first = sign_in(client, **test_user)
        newest = renew(client, renew(client, first))
        assert self.log_out(client, first["refresh_token"]) == 204
        assert ended(client, newest)

    def test_other_tokens_end_nothing_and_get_the_same_answer(self, client, db, test_user):
        email = test_user["email"]
        tokens = sign_in(client, **test_user)
        session_id = db.query(SignInSession.id).scalar()
        # Signed correctly, and naming the real session.
        link = security.generate_timed_token(email, "password_reset")
        access = security.create_access_token({"sub": email, "sid": session_id})
        stranger = {"sub": "nobody@example.com", "sid": session_id}
        for token in (
            "not a token",
            link,
            access,
            tokens["access_token"],
            security.create_refresh_token({"sub": email}),  # from before sessions
            security.create_refresh_token({"sid": session_id}),
            security.create_refresh_token(stranger),
        ):
            assert self.log_out(client, token) == 204
        assert not ended(client, tokens)

    def test_it_cannot_end_another_accounts_session(self, client, db, test_user):
        other = {"email": "other@example.com", "password": "OtherPass123"}
        assert client.post("/api/v1/auth/register", json=other).status_code == 201
        theirs = sign_in(client, **other)
        data = {"sub": test_user["email"], "sid": db.query(SignInSession.id).scalar()}
        assert self.log_out(client, security.create_refresh_token(data)) == 204
        assert not ended(client, theirs)
