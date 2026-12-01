"""
After an older backup is restored, on PostgreSQL (#142).

It restores its counter for account numbers too, so a new account gets the
number of one made after the backup. SQLite does not do this in the same way,
so only PostgreSQL can show that a number is not taken as proof.

Skipped unless TEST_POSTGRES_URL points at a database this may create others
beside.
"""

import json
import os
import re
import uuid

import pytest
import stripe
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db import migrate
from app.models.stripe_checkout import StripeCheckout
from app.models.stripe_subscription import StripeSubscription
from app.models.user import User
from app.services import deletion, deletion_record, subscriptions

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")

LIVE, BACKUP = "restore_check_live", "restore_check_backup"


class Site:
    """A database built by the migrations, with a backup that can be restored."""

    def __init__(self) -> None:
        self.admin = create_engine(POSTGRES_URL, isolation_level="AUTOCOMMIT")
        self.engine = None
        self.run(f"DROP DATABASE IF EXISTS {LIVE}", f"DROP DATABASE IF EXISTS {BACKUP}")
        self.run(f"CREATE DATABASE {LIVE}")
        self.connect()
        assert migrate.upgrade_to_head(self.engine) == "current"

    def run(self, *statements: str) -> None:
        with self.admin.connect() as connection:
            for statement in statements:
                connection.execute(text(statement))

    def connect(self) -> None:
        self.engine = create_engine(make_url(POSTGRES_URL).set(database=LIVE))
        self.new = sessionmaker(bind=self.engine, autoflush=False)

    def back_up(self) -> None:
        """A copy made by PostgreSQL has its counters, as a dump does."""
        self.engine.dispose()
        self.run(f"CREATE DATABASE {BACKUP} TEMPLATE {LIVE}")
        self.connect()

    def restore(self) -> None:
        self.engine.dispose()
        self.run(f"DROP DATABASE {LIVE}", f"CREATE DATABASE {LIVE} TEMPLATE {BACKUP}")
        self.connect()

    def add(self, email: str) -> tuple[int, str]:
        with self.new() as db:
            user = User(email=email, hashed_password="x")
            db.add(user)
            db.commit()
            return user.id, user.account_key


@pytest.fixture
def site():
    made = Site()
    yield made
    made.engine.dispose()
    made.run(f"DROP DATABASE IF EXISTS {LIVE}", f"DROP DATABASE IF EXISTS {BACKUP}")
    made.admin.dispose()


@pytest.mark.parametrize("metadata_from", ["now", "#141", "before #141"])
@pytest.mark.parametrize(
    "event_type", ["checkout.session.completed", "customer.subscription.updated", "invoice.paid"]
)
def test_a_new_account_with_a_used_number_gets_nothing_of_the_missing_one(
    site, monkeypatch, caplog, metadata_from, event_type
):
    site.add("from-before@example.com")
    site.back_up()
    lost_id, lost_key = site.add("lost@example.com")
    site.restore()
    new_id, new_key = site.add("new@example.com")
    assert new_id == lost_id, "the number was not used again, so this proves nothing"
    assert new_key != lost_key

    metadata, named = {
        "now": ({"account": lost_key, "checkout": "lost-reference"}, lost_key),
        "#141": ({"user_id": str(lost_id), "checkout": "lost-reference"}, str(lost_id)),
        "before #141": ({"user_id": str(lost_id)}, str(lost_id)),
    }[metadata_from]
    cancelled = []
    monkeypatch.setattr(
        stripe.Subscription, "retrieve",
        lambda id: {
            "id": id, "status": "active", "customer": "cus_lost", "created": 1,
            "metadata": metadata,
        },
    )  # fmt: skip
    monkeypatch.setattr(stripe.Subscription, "cancel", cancelled.append)
    thing = {
        "id": "sub_lost", "customer": "cus_lost", "subscription": "sub_lost",
        "client_reference_id": named,
    }  # fmt: skip
    with site.new() as db, caplog.at_level("ERROR", logger="stock_analyzer"):
        # An account that was deleted here must not make this one look deleted.
        db.add(StripeCheckout(reference="of-a-deleted-account", user_id=None))
        # Nor does having a checkout of its own make the lost one's its own.
        db.add(StripeCheckout(reference="the-new-ones-own", session_id="cs_2", user_id=new_id))
        db.commit()
        result = subscriptions.handle_event(db, {
            "id": "evt_1", "type": event_type, "created": 1_700_000_000,
            "data": {"object": thing},
        })  # fmt: skip
    assert result == "ignored"
    assert "no account we can be sure of" in caplog.text
    assert cancelled == []  # its owner may well be paying

    with site.new() as db:
        new = db.get(User, new_id)
        assert new.email == "new@example.com"
        assert (new.subscription_status, new.stripe_customer_id) == ("free", None)
        assert db.query(StripeSubscription).count() == 0
        assert subscriptions.billing_pages(db, new) == []
        assert subscriptions.customer_for(db, new, None) is None
        assert subscriptions.unfinished(db, new) == []


def test_an_account_in_the_backup_is_still_found_by_its_key(site, monkeypatch):
    user_id, key = site.add("from-before@example.com")
    site.back_up()
    site.restore()
    monkeypatch.setattr(
        stripe.Subscription, "retrieve",
        lambda id: {
            "id": id, "status": "active", "customer": "cus_1", "created": 1,
            "metadata": {"account": key},
        },
    )  # fmt: skip
    with site.new() as db:
        result = subscriptions.handle_event(db, {
            "id": "evt_1", "type": "invoice.paid", "created": 1_700_000_000,
            "data": {"object": {"id": "in_1", "customer": "cus_1", "subscription": "sub_1"}},
        })  # fmt: skip
        assert result == "success"
        db.expire_all()
        assert db.get(User, user_id).subscription_status == "active"


def test_every_account_gets_its_own_key_even_from_older_code(site):
    """In the migration, and when older code adds one during a rollback."""
    from alembic import command

    url = site.engine.url.render_as_string(hide_password=False)
    command.downgrade(migrate.alembic_config(url), "0015")
    assert migrate.current_revision(site.engine) == "0015"
    older = text(
        "INSERT INTO users (email, hashed_password, subscription_status) "
        "SELECT 'user' || n || '@example.com', 'x', 'free' FROM generate_series(:a, :b) n"
    )
    with site.engine.begin() as connection:
        connection.execute(older, {"a": 1, "b": 50})
    assert migrate.upgrade_to_head(site.engine) == "current"
    with site.engine.begin() as connection:
        connection.execute(older, {"a": 51, "b": 100})
        keys = list(connection.execute(text("SELECT account_key FROM users")).scalars())
    assert len(keys) == len(set(keys)) == 100
    assert all(re.fullmatch(r"[0-9a-f]{32}", key) for key in keys)
    # Random ones, so that none can be guessed or come again.
    assert {uuid.UUID(key).version for key in keys} == {4}


def delete(site, user_id: int) -> None:
    with site.new() as db:
        deletion.delete_account(db, user_id, "x", 0)


def check(site) -> tuple[str, bool]:
    with site.new() as db:
        lines, fine = deletion_record.report(db)
    return "\n".join(lines), fine


def test_a_deleted_account_that_came_back_is_listed_and_never_one_with_its_number(
    site, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "DELETION_RECORD_DIR", str(tmp_path))
    deletion_record.prepare()
    in_backup_id, in_backup = site.add("from-before@example.com")
    _, kept = site.add("kept@example.com")
    site.back_up()
    lost_id, lost = site.add("made-then-deleted@example.com")
    delete(site, in_backup_id)
    delete(site, lost_id)
    text, fine = check(site)
    assert fine, text

    site.restore()
    new_id, new = site.add("new@example.com")
    assert new_id == lost_id, "the number was not used again, so this proves nothing"
    text, fine = check(site)
    assert not fine
    assert "WARNING" not in text
    assert re.findall(r"[0-9a-f]{32}", text) == [in_backup]
    assert "DELETED ACCOUNTS THAT ARE BACK" in text
    assert not {kept, lost, new} & set(re.findall(r"[0-9a-f]{32}", text))


def test_it_warns_after_a_backup_from_before_there_were_keys(site, tmp_path, monkeypatch):
    """They all get new keys, so the one that came back cannot be found."""
    from alembic import command

    monkeypatch.setattr(settings, "DELETION_RECORD_DIR", str(tmp_path))
    deletion_record.prepare()
    url = site.engine.url.render_as_string(hide_password=False)
    command.downgrade(migrate.alembic_config(url), "0015")
    with site.engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO users (email, hashed_password, subscription_status) "
            "VALUES ('from-before@example.com', 'x', 'free')"
        ))  # fmt: skip
    site.back_up()
    assert migrate.upgrade_to_head(site.engine) == "current"
    with site.new() as db:
        user = db.query(User).one()
        user_id, old_key = user.id, user.account_key
    delete(site, user_id)
    report, fine = check(site)
    assert fine, report

    site.restore()
    assert migrate.upgrade_to_head(site.engine) == "current"
    with site.new() as db:
        assert db.query(User).one().account_key != old_key
    report, fine = check(site)
    assert not fine
    assert "WARNING: 1 account(s) in the record may have had other keys" in report
    assert "could be back and NOT be listed" in report
    states = [
        json.loads(line)["state"]
        for line in (tmp_path / deletion_record.FILE).read_text().splitlines()
    ]
    assert states == ["opened", "started", "done"]
