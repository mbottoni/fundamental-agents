"""
Which accounts were deleted, kept outside the database.

Restoring a database backup brings deleted accounts back, and would undo any
record kept in it. This one is a file in storage of its own. It has accounts'
random keys and times: no address, no name, and no account number, because
numbers are used again after a restore (#142).

An account has two lines: "started", which is on the disk before its deletion
is saved, and "done", after it. Only "started" is not proof, because the server
may have stopped in between. The account may never have been deleted.
"""

import fcntl
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from ..core.config import logger, settings
from ..models.key_set import KeySet
from ..models.user import User

FILE = "deleted-accounts.jsonl"
OPENED, STARTED, DONE = "opened", "started", "done"
_KEY = re.compile(r"[0-9a-f]{32}")


class RecordUnavailable(Exception):
    """The record could not be written, so nothing may be deleted."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def path() -> Optional[Path]:
    return Path(settings.DELETION_RECORD_DIR) / FILE if settings.DELETION_RECORD_DIR else None


def _append(file: Path, entry: dict) -> None:
    """Add a line, and return only once it is on the disk."""
    line = json.dumps(entry, separators=(",", ":")).encode() + b"\n"
    descriptor = os.open(file, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        size = os.fstat(descriptor).st_size
        if size and entry["state"] == OPENED:
            return  # something else has just opened it
        if size and os.pread(descriptor, 1, size - 1) != b"\n":
            # A crash left half a line. Adding to it would lose this one too.
            line = b"\n" + line
        if size == 0 and entry["state"] != OPENED:
            # Lost since it was opened. Say from when this new one counts.
            opened = {"state": OPENED, "at": entry["at"]}
            line = json.dumps(opened, separators=(",", ":")).encode() + b"\n" + line
        if os.write(descriptor, line) != len(line):
            raise OSError("only part of the line was written")
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    # A new file is only safe once its folder is on the disk too.
    folder = os.open(file.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def prepare() -> None:
    """
    Open the record when the site starts, so that an empty one can be told
    from one that is missing. A problem here must not stop the site.
    """
    file = path()
    if file is None:
        if settings.is_production:
            logger.error("DELETION_RECORD_DIR is not set, so no account can be deleted")
        return
    try:
        # It opens it even if it exists, which shows whether it can be written.
        _append(file, {"state": OPENED, "at": _now()})
    except OSError as e:
        logger.error(
            "The record of deleted accounts cannot be written (%s), so no account can be deleted",
            type(e).__name__,
        )


def _key_set(db: Session) -> Optional[str]:
    return db.query(KeySet.key_set).order_by(KeySet.id).limit(1).scalar()


def _add(db: Session, state: str, account_key: str) -> None:
    file = path()
    if file is None:
        if settings.is_production:
            raise RecordUnavailable("DELETION_RECORD_DIR is not set")
        return  # in development, there are no backups to restore
    entry = {"state": state, "account": account_key, "keys": _key_set(db), "at": _now()}
    try:
        _append(file, entry)
    except OSError as e:
        raise RecordUnavailable(type(e).__name__) from e


def start(db: Session, account_key: str) -> None:
    """Call this last before saving a deletion. Delete nothing if it raises."""
    _add(db, STARTED, account_key)


def finish(db: Session, account_key: str) -> None:
    """Confirm a deletion that has been saved. Never raises: it is done."""
    try:
        _add(db, DONE, account_key)
    except Exception as e:  # noqa: BLE001
        logger.error(
            "An account was deleted, but the record could not confirm it (%s)", type(e).__name__
        )


@dataclass
class Record:
    """What is in the file."""

    opened: list[str] = field(default_factory=list)
    started: dict[str, str] = field(default_factory=dict)
    done: dict[str, str] = field(default_factory=dict)
    # Which set of keys each account's key is from.
    key_sets: dict[str, Optional[str]] = field(default_factory=dict)
    unreadable: int = 0


def read(file: Path) -> Record:
    record = Record()
    for line in file.read_bytes().split(b"\n"):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            state, at = entry["state"], datetime.fromisoformat(entry["at"]).isoformat()
            if state == OPENED:
                record.opened.append(at)
                continue
            account, keys = entry["account"], entry["keys"]
            if state not in (STARTED, DONE) or not _KEY.fullmatch(account):
                raise ValueError
            if keys is not None and not _KEY.fullmatch(keys):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            record.unreadable += 1
            continue
        (record.started if state == STARTED else record.done)[account] = at
        record.key_sets[account] = keys
    return record


def report(db: Session) -> tuple[list[str], bool]:
    """
    What to tell an operator, and whether nothing needs looking into.

    It only compares keys, and changes nothing. It must never look as if
    nothing has come back when it cannot tell.
    """
    file = path()
    if file is None:
        return ["DELETION_RECORD_DIR is not set, so there is no record to check."], False
    try:
        record = read(file)
    except OSError as e:
        return [
            f"The record cannot be read ({type(e).__name__}). This does not mean that no "
            "accounts were deleted."
        ], False

    lines, fine = [], True
    recorded = set(record.started) | set(record.done)
    if record.opened:
        lines.append(
            f"Record kept since {max(record.opened)}. Accounts deleted before that may be missing."
        )
    else:
        fine = False
        lines.append("WARNING: the record does not say when it began, so part of it may be lost.")
    if len(record.opened) > 1:
        fine = False
        lines.append("WARNING: it was opened more than once, so part of it may be lost.")
    if record.unreadable:
        fine = False
        lines.append(f"WARNING: {record.unreadable} line(s) cannot be read. Look at the file.")
    lines.append(f"Accounts in the record: {len(recorded)}, confirmed: {len(record.done)}")

    current = _key_set(db)
    others = sorted(key for key in recorded if record.key_sets[key] != current)
    if current is None or others:
        fine = False
        lines.append(
            f"WARNING: {len(others)} account(s) in the record may have had other keys. An older "
            "backup may have been restored, which can give every account a new key. Then these "
            "accounts could be back and NOT be listed below."
        )
        lines += [
            f"  {key}  {record.done.get(key) or record.started[key]}" for key in others
        ]

    back = {
        key
        for (key,) in db.query(User.account_key).filter(User.account_key.in_(recorded))
    }
    confirmed = sorted(back & set(record.done))
    unconfirmed = sorted(back - set(record.done))
    if confirmed:
        fine = False
        lines.append("DELETED ACCOUNTS THAT ARE BACK (key, when it was deleted):")
        lines += [f"  {key}  {record.done[key]}" for key in confirmed]
    if unconfirmed:
        fine = False
        lines.append(
            "UNCONFIRMED: these exist, and may never have been deleted. Check each one "
            "(key, when its deletion began):"
        )
        lines += [f"  {key}  {record.started[key]}" for key in unconfirmed]
    if not back:
        lines.append("No account in the record exists with the same key.")
    lines.append("Nothing was changed.")
    return lines, fine
