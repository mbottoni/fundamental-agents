"""
An email address is one account, however it is capitalised.

SQLite and PostgreSQL both compare text case-sensitively with `=`, so the
application tests mean something on either. The migration is also run on
PostgreSQL, which is what production uses.
"""

import os

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import crud, models
from app.core import security
from app.db import migrate

MIXED, LOWER, UPPER = "Some.Name@Example.com", "some.name@example.com", "SOME.NAME@EXAMPLE.COM"
PASSWORD = "TestPass123"


@pytest.fixture
def registered(client: TestClient):
    response = client.post("/api/v1/auth/register", json={"email": MIXED, "password": PASSWORD})
    assert response.status_code == 201
    assert response.json()["email"] == LOWER


def login(client: TestClient, email: str, password: str = PASSWORD):
    return client.post("/api/v1/auth/login", data={"username": email, "password": password})


class TestOneAccountPerAddress:
    @pytest.mark.parametrize("typed", [LOWER, MIXED, UPPER, f"  {MIXED} "])
    def test_sign_in_however_it_is_typed(self, client, registered, typed):
        assert login(client, typed).status_code == 200

    @pytest.mark.parametrize("typed", [LOWER, UPPER])
    def test_it_cannot_be_registered_twice(self, client, registered, typed):
        response = client.post(
            "/api/v1/auth/register", json={"email": typed, "password": PASSWORD}
        )
        assert response.status_code == 409

    def test_password_reset(self, client, registered, monkeypatch):
        sent = []
        monkeypatch.setattr(
            "app.core.email.send_password_reset_email", lambda to, token: sent.append((to, token))
        )
        client.post("/api/v1/auth/forgot-password", json={"email": UPPER})
        assert [to for to, _ in sent] == [LOWER]

        response = client.post(
            "/api/v1/auth/reset-password",
            json={"token": sent[0][1], "new_password": "Different456"},
        )
        assert response.status_code == 200
        assert login(client, LOWER, "Different456").status_code == 200

    def test_tokens_from_before_the_change_still_work(self, client, db: Session, registered):
        """They carry the address as it was typed at registration."""
        access = security.create_access_token(data={"sub": MIXED})
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
        assert me.status_code == 200

        refresh = security.create_refresh_token(data={"sub": MIXED})
        response = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
        assert response.status_code == 200

        verify = security.generate_timed_token(MIXED, "email_verify", expires_minutes=5)
        assert client.post("/api/v1/auth/verify-email", json={"token": verify}).status_code == 200
        assert crud.get_user_by_email(db, LOWER).is_verified

    def test_changing_an_address_normalises_it_too(self, db: Session, registered):
        user = crud.get_user_by_email(db, LOWER)
        user.email = " New.Name@Example.com"
        db.commit()
        assert user.email == "new.name@example.com"

    def test_the_database_refuses_a_second_one_by_any_route(self, db: Session, registered):
        """Straight to the table, as older code during a rollback would."""
        with pytest.raises(IntegrityError):
            db.execute(
                models.User.__table__.insert().values(email=UPPER, hashed_password="x")
            )
        db.rollback()


# ── The migration ─────────────────────────────────────────────

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")


@pytest.fixture(
    params=[
        "sqlite",
        pytest.param(
            "postgresql",
            marks=pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set"),
        ),
    ]
)
def before(request, tmp_path):
    """A database on the revision just before this one."""
    admin = None
    if request.param == "sqlite":
        url = make_url(f"sqlite:///{tmp_path / 'emails.db'}")
    else:
        admin = create_engine(POSTGRES_URL, isolation_level="AUTOCOMMIT")
        with admin.connect() as connection:
            connection.execute(text("DROP DATABASE IF EXISTS email_case_check"))
            connection.execute(text("CREATE DATABASE email_case_check"))
        url = make_url(POSTGRES_URL).set(database="email_case_check")

    engine = create_engine(url)
    command.upgrade(
        migrate.alembic_config(url.render_as_string(hide_password=False)), "0007"
    )
    yield engine
    engine.dispose()
    if admin is not None:
        with admin.connect() as connection:
            connection.execute(text("DROP DATABASE IF EXISTS email_case_check"))
        admin.dispose()


def add_users(engine, *emails: str) -> None:
    with engine.begin() as connection:
        for email in emails:
            connection.execute(
                text(
                    "INSERT INTO users (email, hashed_password, is_verified, "
                    "subscription_status) VALUES (:email, 'x', false, 'free')"
                ),
                {"email": email},
            )


def emails(engine) -> list[str]:
    with engine.connect() as connection:
        return [r[0] for r in connection.execute(text("SELECT email FROM users ORDER BY id"))]


def test_existing_addresses_are_converted(before):
    add_users(before, MIXED, "already@example.com", " Padded@Example.com ")
    assert migrate.upgrade_to_head(before) == "current"
    assert emails(before) == [LOWER, "already@example.com", "padded@example.com"]
    with pytest.raises(IntegrityError):
        add_users(before, UPPER)


def test_clashing_accounts_stop_it_and_nothing_changes(before):
    add_users(before, "Other@Example.com", MIXED, LOWER)

    with pytest.raises(RuntimeError) as stopped:
        migrate.upgrade_to_head(before)

    assert "2 and 3" in str(stopped.value)
    assert "example.com" not in str(stopped.value).lower()  # no addresses in logs
    assert emails(before) == ["Other@Example.com", MIXED, LOWER]
    assert migrate.current_revision(before) == "0007"
