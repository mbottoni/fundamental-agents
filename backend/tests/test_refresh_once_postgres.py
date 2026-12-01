"""
The same refresh token, sent by several requests at once, on PostgreSQL.

Each time, one of them must move the session on by one turn. The rest must wait
for it and then be repeats, with no errors and nobody signed out. SQLite
serialises writers, so it cannot show this. A slow request that must not move
the session back is in test_refresh_once.py.

Skipped unless TEST_POSTGRES_URL points at a database this may create tables in.
"""

import os
import threading

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.crud.crud_session import renew_session, start_session
from app.models.sign_in_session import SignInSession
from app.models.user import User

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")


@pytest.fixture
def pg_sessions():
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS refresh_test CASCADE"))
        conn.execute(text("CREATE SCHEMA refresh_test"))
    scoped = create_engine(
        POSTGRES_URL,
        connect_args={"options": "-csearch_path=refresh_test"},
        pool_size=10,
    )
    User.__table__.create(bind=scoped)
    SignInSession.__table__.create(bind=scoped)
    yield sessionmaker(bind=scoped)
    scoped.dispose()
    with admin.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS refresh_test CASCADE"))
    admin.dispose()


def test_only_one_moves_it_on_and_the_rest_are_repeats(pg_sessions):
    requests, rounds = 8, 25
    with pg_sessions() as db:
        # Not as an object: reading one back would load tables that are not here.
        someone = {"email": "someone@example.com", "hashed_password": "x"}
        user_id = db.execute(
            User.__table__.insert()
            .values(**someone, subscription_status="free")
            .returning(User.__table__.c.id)
        ).scalar_one()
        db.commit()
        session_id = start_session(db, user_id).id

    start = threading.Barrier(requests)
    answers: list[tuple[int, object]] = []

    def use() -> None:
        for turn in range(1, rounds + 1):
            start.wait(timeout=30)
            with pg_sessions() as db:
                try:
                    answers.append((turn, renew_session(db, session_id, user_id, turn)))
                except Exception as e:  # noqa: BLE001 - reported below
                    answers.append((turn, e))

    threads = [threading.Thread(target=use) for _ in range(requests)]
    [t.start() for t in threads]
    [t.join(timeout=60) for t in threads]

    assert len(answers) == requests * rounds
    assert [a for a in answers if a[1] != a[0] + 1] == []
    with pg_sessions() as db:
        assert db.query(SignInSession.turn).scalar() == rounds + 1
