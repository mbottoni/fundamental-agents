"""Sign-in sessions: starting one, renewing it, and noticing a stolen token."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..core.config import logger, settings
from ..models.sign_in_session import SignInSession

# How long the last refresh token still works after it is used. Its answer can
# be lost, such as during a deploy, so the browser sends it again. This has to
# be longer than the website waits for an answer (30 seconds), and than it
# takes a second tab with older code, which does not take turns, to send it too.
REPEAT_ALLOWED = timedelta(minutes=2)


def _expiry(now: datetime) -> datetime:
    return now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)


def start_session(db: Session, user_id: int) -> SignInSession:
    """Start a session, and clear out this user's that have run out."""
    now = datetime.now(timezone.utc)
    db.query(SignInSession).filter(
        SignInSession.user_id == user_id, SignInSession.expires_at <= now
    ).delete(synchronize_session=False)
    session = SignInSession(
        id=uuid.uuid4().hex, user_id=user_id, turn=1, renewed_at=now, expires_at=_expiry(now)
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def session_exists(db: Session, session_id: str, user_id: int) -> bool:
    return (
        db.query(SignInSession.id)
        .filter(SignInSession.id == session_id, SignInSession.user_id == user_id)
        .first()
        is not None
    )


def end_session(db: Session, session_id: str, user_id: int) -> None:
    db.query(SignInSession).filter(
        SignInSession.id == session_id, SignInSession.user_id == user_id
    ).delete(synchronize_session=False)
    db.commit()


def renew_session(db: Session, session_id: str, user_id: int, turn: int) -> Optional[int]:
    """
    Use the refresh token made for `turn`. Returns the turn for the next one,
    or None if the session has ended.

    The database compares and raises the turn in one step, so of two requests
    with the same token, only one moves it on. The other is a repeat.

    A token used again later was copied, or its browser missed the answer.
    Nobody can tell which, or who has the newer one, so the session ends.
    """
    now = datetime.now(timezone.utc)
    this = (SignInSession.id == session_id, SignInSession.user_id == user_id)
    moved_on = (
        db.query(SignInSession)
        .filter(*this, SignInSession.turn == turn)
        .update(
            {
                SignInSession.turn: turn + 1,
                SignInSession.renewed_at: now,
                SignInSession.expires_at: _expiry(now),
            },
            synchronize_session=False,
        )
    )
    db.commit()
    if moved_on:
        return turn + 1

    repeated = (
        db.query(SignInSession.id)
        .filter(
            *this,
            SignInSession.turn == turn + 1,
            SignInSession.renewed_at >= now - REPEAT_ALLOWED,
        )
        .first()
    )
    if repeated:
        return turn + 1

    if db.query(SignInSession).filter(*this).delete(synchronize_session=False):
        logger.warning(
            "A used refresh token came back for user %d, so that session was ended", user_id
        )
    db.commit()
    return None
