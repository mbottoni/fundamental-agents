"""
The record of deleted accounts, which a database restore does not touch.

It must be on the disk before a deletion is saved, or nothing is deleted. And
its command must never look as if nothing came back when it cannot tell.
"""

import json
import logging
import os
import threading
import uuid

import pytest
from sqlalchemy import event

from app import crud, manage
from app.core.config import settings
from app.models.key_set import KeySet
from app.models.user import User
from app.services import deletion, deletion_record
from tests.conftest import TEST_ENGINE, TestSessionLocal
from tests.test_token_versions import sign_in

SET = "a" * 32
WHEN = "2026-12-01T10:00:00+00:00"
OPENED = {"state": "opened", "at": "2026-11-30T09:00:00+00:00"}


@pytest.fixture
def folder(tmp_path, monkeypatch, db):
    monkeypatch.setattr(settings, "DELETION_RECORD_DIR", str(tmp_path))
    db.add(KeySet(key_set=SET))
    db.commit()
    return tmp_path


@pytest.fixture
def file(folder):
    return folder / deletion_record.FILE


@pytest.fixture
def user(db, test_user):
    return crud.get_user_by_email(db, test_user["email"])


@pytest.fixture
def ask(client, test_user, user):
    """Asks to delete the account, as its owner would."""
    tokens = sign_in(client, **test_user)

    def send():
        return client.post(
            "/api/v1/auth/delete-account",
            json={"password": test_user["password"]},
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )

    return send


def entries(file) -> list[dict]:
    return [json.loads(line) for line in file.read_text().splitlines()]


def line(state: str, account: str, keys=SET, at=WHEN) -> dict:
    return {"state": state, "account": account, "keys": keys, "at": at}


def write(file, *lines) -> None:
    file.write_text("".join(json.dumps(each) + "\n" for each in lines))


def exists(user_id: int) -> bool:
    with TestSessionLocal() as db:
        return db.get(User, user_id) is not None


class TestWritingIt:
    def test_it_has_only_the_key_the_set_of_keys_and_times(self, file, ask, user, test_user):
        deletion_record.prepare()
        key = user.account_key
        assert ask().status_code == 204
        opened, started, done = entries(file)
        assert set(opened) == {"state", "at"}
        for entry, state in ((started, "started"), (done, "done")):
            assert set(entry) == {"state", "account", "keys", "at"}
            assert (entry["state"], entry["account"], entry["keys"]) == (state, key, SET)
            assert entry["at"].endswith("+00:00")
        assert test_user["email"] not in file.read_text()
        assert oct(file.stat().st_mode & 0o777) == "0o600"

    def test_it_is_on_the_disk_before_the_deletion_is_saved(
        self, file, ask, user, monkeypatch
    ):
        """After every delete, and just before the commit."""
        steps: list[str] = []
        real_sync = os.fsync

        def sync(descriptor):
            real_sync(descriptor)
            steps.append("synced " + (entries(file)[-1]["state"] if file.exists() else ""))

        def note(_conn, _cursor, statement, *_):
            if statement.startswith("DELETE FROM users"):
                steps.append("deleted")

        def commit(_conn):
            if "deleted" in steps:
                steps.append("saved")

        monkeypatch.setattr(os, "fsync", sync)
        event.listen(TEST_ENGINE, "before_cursor_execute", note)
        event.listen(TEST_ENGINE, "commit", commit)
        try:
            assert ask().status_code == 204
        finally:
            event.remove(TEST_ENGINE, "before_cursor_execute", note)
            event.remove(TEST_ENGINE, "commit", commit)
        steps = steps[: steps.index("synced done") + 1]
        # Twice: the file, then its folder.
        assert steps == ["deleted", "synced started", "synced started", "saved", "synced done"]

    @pytest.mark.parametrize("problem", ["no folder", "open", "write", "half a line", "fsync"])
    def test_if_it_cannot_be_written_nothing_is_deleted(
        self, folder, file, ask, user, monkeypatch, caplog, problem, test_user
    ):
        user_id = user.id

        def fail(*args, **kwargs):
            raise OSError("no space left")

        with monkeypatch.context() as broken:
            if problem == "no folder":
                broken.setattr(settings, "DELETION_RECORD_DIR", str(folder / "missing"))
            elif problem == "half a line":
                real = os.write
                broken.setattr(
                    deletion_record.os, "write", lambda d, data: real(d, data[: len(data) // 2])
                )
            else:
                broken.setattr(deletion_record.os, problem, fail)
            with caplog.at_level(logging.DEBUG, logger="stock_analyzer"):
                response = ask()
        assert response.status_code == 502
        assert "your account was not deleted" in response.json()["detail"]
        assert exists(user_id)
        assert f"user {user_id} not deleted: no record" in caplog.text
        assert test_user["email"] not in caplog.text

        assert ask().status_code == 204  # once it can be
        assert not exists(user_id)
        record = deletion_record.read(file)
        assert list(record.done) == list(record.started)
        assert record.unreadable == (1 if problem == "half a line" else 0)

    def test_without_a_place_for_it_nothing_is_deleted_in_production(
        self, db, user, monkeypatch, caplog
    ):
        monkeypatch.setattr(settings, "DELETION_RECORD_DIR", "")
        monkeypatch.setattr(settings, "ENVIRONMENT", "production")
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            deletion_record.prepare()
        assert "no account can be deleted" in caplog.text
        user_id = user.id
        with pytest.raises(deletion_record.RecordUnavailable):
            deletion.delete_account(db, user_id, user.hashed_password, 0)
        db.rollback()
        assert exists(user_id)

    def test_in_development_it_is_not_needed(self, ask, user):
        assert settings.DELETION_RECORD_DIR == ""
        user_id = user.id
        assert ask().status_code == 204
        assert not exists(user_id)

    def test_a_deletion_that_cannot_be_confirmed_is_still_done(
        self, db, file, ask, user, monkeypatch, caplog
    ):
        """It has been saved, so an error would say the opposite of what is true."""
        real, key, user_id = deletion_record._append, user.account_key, user.id

        def fail_second(path, entry):
            if entry["state"] == "done":
                raise OSError("no space left")
            real(path, entry)

        monkeypatch.setattr(deletion_record, "_append", fail_second)
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            assert ask().status_code == 204
        assert "could not confirm it" in caplog.text
        assert not exists(user_id)
        record = deletion_record.read(file)
        assert (list(record.started), list(record.done)) == ([key], [])

    def test_if_saving_fails_it_is_only_started(self, db, file, user, monkeypatch):
        """The account still exists, so the record must not say it was deleted."""
        key, user_id, hashed = user.account_key, user.id, user.hashed_password

        def fail():
            raise RuntimeError("the database went away")

        with monkeypatch.context() as broken:
            broken.setattr(db, "commit", fail)
            with pytest.raises(RuntimeError):
                deletion.delete_account(db, user_id, hashed, 0)
        db.rollback()
        assert exists(user_id)
        record = deletion_record.read(file)
        assert (list(record.started), list(record.done)) == ([key], [])
        lines, fine = deletion_record.report(db)
        text = "\n".join(lines)
        assert not fine
        assert "UNCONFIRMED" in text and key in text
        assert "DELETED ACCOUNTS THAT ARE BACK" not in text

    def test_nothing_is_written_when_the_deletion_is_refused(
        self, db, file, user
    ):
        with pytest.raises(deletion.AccountChanged):
            deletion.delete_account(db, user.id, "another", 0)
        db.rollback()
        assert not file.exists()

    def test_half_a_line_from_a_crash_does_not_take_the_next_with_it(self, db, file):
        key = uuid.uuid4().hex
        file.write_text(json.dumps(OPENED) + '\n{"state":"started","acc')
        deletion_record.start(db, key)
        record = deletion_record.read(file)
        assert (list(record.started), record.unreadable) == ([key], 1)
        assert file.read_bytes().endswith(b"\n")

    def test_lines_added_at_once_are_all_kept(self, db, file):
        keys = [uuid.uuid4().hex for _ in range(40)]
        threads = [
            threading.Thread(
                target=deletion_record._append, args=(file, line("done", key))
            )
            for key in keys
        ]
        [t.start() for t in threads]
        [t.join() for t in threads]
        record = deletion_record.read(file)
        assert (set(record.done), record.unreadable) == (set(keys), 0)
        assert len(record.opened) == 1


class TestOpeningIt:
    def test_it_is_opened_once_however_often_the_site_starts(self, file):
        for _ in range(3):
            deletion_record.prepare()
        (opened,) = entries(file)
        assert opened["state"] == "opened"

    def test_opening_it_at_once_still_opens_it_once(self, file):
        opened = {"state": "opened", "at": WHEN}
        threads = [
            threading.Thread(target=deletion_record._append, args=(file, opened))
            for _ in range(20)
        ]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert entries(file) == [opened]

    def test_a_record_that_was_lost_says_when_the_new_one_began(self, db, file):
        deletion_record.prepare()
        file.unlink()
        key = uuid.uuid4().hex
        deletion_record.start(db, key)
        opened, started = entries(file)
        assert (opened["state"], started["account"]) == ("opened", key)

    def test_a_problem_does_not_stop_the_site(self, folder, monkeypatch, caplog):
        monkeypatch.setattr(settings, "DELETION_RECORD_DIR", str(folder / "missing"))
        with caplog.at_level(logging.ERROR, logger="stock_analyzer"):
            deletion_record.prepare()
        assert "no account can be deleted" in caplog.text

    def test_the_site_opens_it_when_it_starts(self):
        import inspect

        from app import main

        assert "deletion_record.prepare()" in inspect.getsource(main.lifespan)


@pytest.fixture
def command(monkeypatch, capsys):
    monkeypatch.setattr(manage, "SessionLocal", TestSessionLocal)

    def run() -> tuple[int, str]:
        code = manage.main(["deleted-accounts"])
        return code, capsys.readouterr().out

    return run


class TestTheCommand:
    def test_nothing_came_back(self, file, command):
        write(file, OPENED, line("started", "b" * 32), line("done", "b" * 32))
        code, text = command()
        assert code == 0
        assert "Record kept since 2026-11-30T09:00:00+00:00" in text
        assert "Accounts deleted before that may be missing" in text
        assert "Accounts in the record: 1, confirmed: 1" in text
        assert "No account in the record exists" in text
        assert "WARNING" not in text

    def test_only_accounts_in_the_record_are_listed_by_key(
        self, client, db, file, command, user
    ):
        other = {"email": "other@example.com", "password": "OtherPass123"}
        assert client.post("/api/v1/auth/register", json=other).status_code == 201
        third = {**other, "email": "third@example.com"}
        assert client.post("/api/v1/auth/register", json=third).status_code == 201
        unsure = crud.get_user_by_email(db, other["email"]).account_key
        safe = crud.get_user_by_email(db, third["email"]).account_key
        write(
            file, OPENED, line("started", user.account_key), line("done", user.account_key),
            line("started", unsure), line("started", "b" * 32), line("done", "b" * 32),
        )  # fmt: skip
        code, text = command()
        assert code == 1
        back, unconfirmed = text.split("UNCONFIRMED")
        back = back.split("DELETED ACCOUNTS THAT ARE BACK")[1]
        assert user.account_key in back and unsure not in back
        assert unsure in unconfirmed and user.account_key not in unconfirmed
        assert safe not in text and "b" * 32 not in text
        assert "example.com" not in text
        assert "No account in the record exists" not in text

    def test_an_account_number_is_never_matched(self, db, file, command, user):
        write(file, OPENED, line("done", str(user.id)), line("done", f"{user.id:032x}"))
        code, text = command()
        assert "ARE BACK" not in text
        assert "1 line(s) cannot be read" in text
        assert code == 1

    def test_it_changes_nothing(self, db, file, command, user):
        write(file, OPENED, line("done", user.account_key))
        before = file.read_bytes()
        statements: list[str] = []

        def note(_conn, _cursor, statement, *_):
            statements.append(statement)

        event.listen(TEST_ENGINE, "before_cursor_execute", note)
        try:
            code, text = command()
        finally:
            event.remove(TEST_ENGINE, "before_cursor_execute", note)
        assert statements and all(each.startswith("SELECT") for each in statements)
        assert file.read_bytes() == before
        assert "Nothing was changed." in text
        assert exists(user.id)

    @pytest.mark.parametrize("keys", ["c" * 32, None])
    def test_it_warns_when_the_keys_may_be_new(self, db, file, command, user, keys):
        """Then an account can be back with another key, and not be listed."""
        write(
            file, OPENED, line("done", "b" * 32, keys=keys),
            line("done", "d" * 32), line("started", "e" * 32, keys=keys),
        )  # fmt: skip
        code, text = command()
        assert code == 1
        assert "WARNING: 2 account(s) in the record may have had other keys" in text
        assert "could be back and NOT be listed" in text
        assert "b" * 32 in text and "e" * 32 in text and "d" * 32 not in text

    def test_it_still_lists_those_whose_keys_did_not_change(self, db, file, command, user):
        write(file, OPENED, line("done", user.account_key, keys="c" * 32))
        code, text = command()
        assert code == 1
        assert "may have had other keys" in text
        assert user.account_key in text.split("ARE BACK")[1]

    def test_it_warns_if_the_database_has_no_set_of_keys(self, db, file, command):
        write(file, OPENED)
        db.query(KeySet).delete()
        db.commit()
        code, text = command()
        assert code == 1
        assert "may have had other keys" in text

    @pytest.mark.parametrize("problem", ["not set", "no file", "no folder", "cannot be read"])
    def test_no_record_never_looks_like_nothing_came_back(
        self, folder, file, command, monkeypatch, problem
    ):
        if problem == "not set":
            monkeypatch.setattr(settings, "DELETION_RECORD_DIR", "")
        elif problem == "no folder":
            monkeypatch.setattr(settings, "DELETION_RECORD_DIR", str(folder / "missing"))
        elif problem == "cannot be read":
            file.mkdir()
        code, text = command()
        assert code == 1
        assert "No account in the record exists" not in text

    @pytest.mark.parametrize(
        "broken",
        [
            "not json", "[]", "1", "{}", '{"state":"done"}',
            json.dumps(line("done", "short")), json.dumps(line("other", "b" * 32)),
            json.dumps(line("done", "b" * 32, at="yesterday")),
            json.dumps(line("done", "b" * 32, keys="short")),
            json.dumps({**line("done", "b" * 32), "account": None}),
            json.dumps({**line("done", "b" * 32), "account": 5}),
            '{"state":"done","account":"bbbb',
        ],
    )  # fmt: skip
    def test_a_line_that_cannot_be_read_is_reported_and_the_rest_still_count(
        self, file, command, user, broken
    ):
        write(file, OPENED)
        with file.open("a") as f:
            f.write(broken + "\n" + json.dumps(line("done", user.account_key)) + "\n")
        code, text = command()
        assert code == 1
        assert "WARNING: 1 line(s) cannot be read" in text
        assert user.account_key in text.split("ARE BACK")[1]

    def test_bytes_that_are_not_text_are_reported(self, file, command):
        file.write_bytes(json.dumps(OPENED).encode() + b"\n\xff\xfe\x00\n")
        code, text = command()
        assert (code, "1 line(s) cannot be read" in text) == (1, True)

    @pytest.mark.parametrize("opened", [[], [OPENED, OPENED]])
    def test_it_warns_if_part_of_it_may_be_lost(self, file, command, opened):
        write(file, *opened, line("done", "b" * 32))
        code, text = command()
        assert code == 1
        assert "part of it may be lost" in text
