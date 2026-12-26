"""
Downloading everything stored about a user.

It must have all of that user's data, no one else's, and no secrets.
"""

import json
import logging
import tempfile
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import Boolean, Date, DateTime, Float, Integer, select

from app import crud, models
from app.db.base import Base
from app.models.alert import Alert
from app.models.holding import Holding
from app.models.report import Report
from app.models.sign_in_session import SignInSession
from app.services import export
from tests.test_token_versions import sign_in

OTHER = {"email": "other@example.com", "password": "OtherPass123"}


def belongs_to_a_user() -> set[str]:
    """Every table that points to a user, directly or through another one."""
    found = {"users"}
    while True:
        more = {
            table.name
            for table in Base.metadata.tables.values()
            if any(key.column.table.name in found for key in table.foreign_keys)
        }
        if more <= found:
            return found
        found |= more


def listed() -> list[export.Section]:
    return [export.ACCOUNT, *export.SECTIONS]


class TestNothingIsForgotten:
    def test_every_table_that_belongs_to_a_user_is_listed(self):
        tables = [s.model.__tablename__ for s in listed()]
        tables += [model.__tablename__ for model in export.LEFT_OUT]
        assert sorted(tables) == sorted(belongs_to_a_user())
        assert "reports" in tables  # it has no user of its own, so check it was found

    @pytest.mark.parametrize("section", listed(), ids=lambda s: s.name)
    def test_every_column_is_included_or_left_out(self, section):
        columns = [column.name for column in section.model.__table__.columns]
        assert sorted(section.included + section.left_out) == sorted(columns)

    def test_shared_tables_do_not_belong_to_a_user(self):
        """If they all did, or none, the check above would mean nothing."""
        assert {"providerusages", "workerheartbeats"}.isdisjoint(belongs_to_a_user())


def value_for(column, mark: str, number: int):
    if column.foreign_keys:
        raise AssertionError("set these by hand")
    if isinstance(column.type, Boolean):
        return True
    if isinstance(column.type, DateTime):
        return datetime(2026, 1, 2, 3, 4, number, tzinfo=timezone.utc)
    if isinstance(column.type, Date):
        return date(2026, 1, 1) + timedelta(days=number)
    if isinstance(column.type, Integer):
        return number
    if isinstance(column.type, Float):
        return number + 0.5
    return f"{mark}{column.name}"[: getattr(column.type, "length", None)]


def fill(db, user: models.User, mark: str, number: int) -> dict[str, dict]:
    """Gives a user one row in each section, with a value in every column."""
    saved: dict[str, dict] = {}
    job = None
    for section in export.SECTIONS:
        table = section.model.__table__
        values = {
            c.name: value_for(c, mark, number)
            for c in table.columns
            if c.name != "id" and not c.foreign_keys
        }
        if "user_id" in table.columns:
            values["user_id"] = user.id
        if "job_id" in table.columns:
            values["job_id"] = job.id
        if section.model is Report:
            values["chart_data"] = json.dumps({"mark": mark})
        row = section.model(**values)
        db.add(row)
        db.commit()
        if section.name == "analyses":
            job = row
        saved[section.name] = {name: getattr(row, name) for name in section.included}
    return saved


def download(client, tokens):
    return client.get(
        "/api/v1/auth/export", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )


@pytest.fixture
def users(client, db, test_user):
    """Two users, each with something in every section."""
    assert client.post("/api/v1/auth/register", json=OTHER).status_code == 201
    mine = crud.get_user_by_email(db, test_user["email"])
    theirs = crud.get_user_by_email(db, OTHER["email"])
    mine.stripe_customer_id, theirs.stripe_customer_id = "cus_mine", "cus_theirs"
    mine.stripe_subscription_id = "sub_mine"
    db.commit()
    # Theirs first, so that a query without a user would find it first.
    fill(db, theirs, "THEIRS", 41)
    return mine, fill(db, mine, "MINE", 7)


def test_it_has_every_value_of_mine_and_nothing_of_anyone_elses(client, test_user, users):
    user, saved = users
    response = download(client, sign_in(client, **test_user))
    assert response.status_code == 200
    assert "THEIRS" not in response.text
    assert OTHER["email"] not in response.text

    data = response.json()
    assert data["account"]["email"] == test_user["email"]
    assert set(data) == {"exported_at", "account", *saved}
    for name, values in saved.items():
        (row,) = data[name]
        expected = {key: export._plain(value) for key, value in values.items()}
        if name == "reports":
            expected["chart_data"] = {"mark": "MINE"}
        assert row == expected, name
    # Written out, because the values above come from the code being tested.
    assert data["alerts"][0]["read_at"] == "2026-01-02T03:04:07+00:00"
    assert data["holdings"][0]["priced_on"] == "2026-01-08"
    assert data["holdings"][0]["quantity"] == 7.5
    assert data["exported_at"].endswith("+00:00")
    # They connect a report to its analysis.
    assert data["reports"][0]["job_id"] == data["analyses"][0]["id"]
    assert data["snapshots"][0]["job_id"] == data["analyses"][0]["id"]


def test_it_has_no_secrets(client, db, test_user, users):
    user, _ = users
    tokens = sign_in(client, **test_user)
    text = download(client, tokens).text
    (session_id,) = db.execute(select(SignInSession.id)).scalars()
    secrets = [tokens["access_token"], tokens["refresh_token"], session_id]
    for secret in (
        user.hashed_password, user.account_key, "cus_mine", "sub_mine", *secrets
    ):  # fmt: skip
        assert secret not in text
    for name in ("hashed_password", "token_version", "stripe_customer_id", "locked_by"):
        assert name not in text


def test_it_is_a_private_download_and_nothing_private_is_logged(client, test_user, users, caplog):
    tokens = sign_in(client, **test_user)
    with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
        response = download(client, tokens)
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["content-type"].startswith("application/json")
    assert int(response.headers["content-length"]) == len(response.content)
    assert "Data exported by user" in caplog.text
    for private in (test_user["email"], "MINE"):
        assert private not in caplog.text


def test_an_account_with_nothing_saved_still_works(client, test_user):
    data = download(client, sign_in(client, **test_user)).json()
    assert all(data[section.name] == [] for section in export.SECTIONS)


def test_more_rows_than_are_read_at_a_time_all_arrive_in_order(client, db, test_user):
    user = crud.get_user_by_email(db, test_user["email"])
    tickers = [f"T{i:03}" for i in range(export.ROWS_AT_A_TIME * 2 + 3)]
    for ticker in tickers:
        db.add(Holding(user_id=user.id, ticker=ticker, quantity=1, cost_per_share=2))
    db.commit()
    data = download(client, sign_in(client, **test_user)).json()
    assert [row["ticker"] for row in data["holdings"]] == tickers


def strict(text: str):
    """Python accepts NaN and infinity, but browsers and other programs do not."""

    def refuse(constant):
        raise AssertionError(f"{constant} is not JSON")

    return json.loads(text, parse_constant=refuse)


def test_it_is_always_valid_json(client, db, test_user):
    user = crud.get_user_by_email(db, test_user["email"])
    jobs = []
    charts = ['{"a": NaN, "b": [Infinity, -Infinity, 1e999, 1.5]}', "not json", None]
    for chart in charts:
        job = models.AnalysisJob(user_id=user.id, ticker="KO", status="complete")
        db.add(job)
        db.commit()
        jobs.append(job)
        db.add(Report(job_id=job.id, content='"Quotes"\n  日本', chart_data=chart))
    db.add(
        Alert(
            user_id=user.id,
            ticker="KO",
            kind="x",
            message="</script>",
            triggered_value=float("inf"),
        )
    )
    db.commit()

    response = download(client, sign_in(client, **test_user))
    data = strict(response.content.decode("utf-8"))
    assert [row["chart_data"] for row in data["reports"]] == [
        {"a": None, "b": [None, None, None, 1.5]},
        "not json",
        None,
    ]
    assert data["reports"][0]["content"] == '"Quotes"\n  日本'
    assert data["alerts"][0]["message"] == "</script>"
    assert data["alerts"][0]["triggered_value"] is None


def test_an_error_part_of_the_way_through_is_not_a_download(client, test_user, users, monkeypatch):
    """Half a file would look like all of it."""
    files = []
    make = tempfile.TemporaryFile

    def remember(*args, **kwargs):
        files.append(make(*args, **kwargs))
        return files[-1]

    monkeypatch.setattr("app.api.v1.endpoints_auth.tempfile.TemporaryFile", remember)
    real = export._entry

    def fail_later(section, row):
        if section.name == "snapshots":
            raise RuntimeError("the database went away")
        return real(section, row)

    tokens = sign_in(client, **test_user)
    monkeypatch.setattr(export, "_entry", fail_later)
    with pytest.raises(RuntimeError):
        download(client, tokens)
    assert [f.closed for f in files] == [True]

    monkeypatch.setattr(export, "_entry", real)
    assert download(client, tokens).status_code == 200
    assert [f.closed for f in files] == [True, True]
