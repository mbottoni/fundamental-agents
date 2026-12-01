from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.config import logger
from ..core.security import get_password_hash
from ..models.sign_in_session import SignInSession
from ..models.user import User, normalise_email
from ..models.analysis_job import AnalysisJob
from ..schemas.user import UserCreate


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    """
    Retrieve a user by their email address, however it is capitalised.

    Every lookup by address comes through here, including the addresses inside
    tokens issued before addresses were stored in lower case.
    """
    return db.query(User).filter(User.email == normalise_email(email)).first()


def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    """Retrieve a user by their ID."""
    return db.query(User).filter(User.id == user_id).first()


def get_user_by_stripe_customer_id(db: Session, stripe_customer_id: str) -> Optional[User]:
    """Retrieve a user by their Stripe customer ID."""
    return db.query(User).filter(User.stripe_customer_id == stripe_customer_id).first()


def create_user(db: Session, user: UserCreate) -> User:
    """Create a new user with a hashed password."""
    hashed_password = get_password_hash(user.password)
    db_user = User(email=user.email, hashed_password=hashed_password)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    logger.info("Created new user %d", db_user.id)
    return db_user


def verify_user_email(db: Session, email: str) -> Optional[User]:
    """Mark a user's email as verified."""
    user = get_user_by_email(db, email)
    if not user:
        return None
    user.is_verified = True
    db.commit()
    db.refresh(user)
    logger.info("Email verified for user %d", user.id)
    return user


def set_user_password(
    db: Session, user: User, new_hashed_password: str, *, token_version: int
) -> bool:
    """
    Set a user's password, if `token_version` is still the account's.

    Raising the version ends every session and every reset link. The database
    compares and raises it in one step, so that of two requests made with the
    same version, only one can work.
    """
    changed = (
        db.query(User)
        .filter(User.id == user.id, User.token_version == token_version)
        .update(
            {
                User.hashed_password: new_hashed_password,
                User.token_version: User.token_version + 1,
            },
            synchronize_session=False,
        )
    )
    if changed:
        _delete_sessions(db, user.id)
    db.commit()
    db.refresh(user)
    return bool(changed)


def _delete_sessions(db: Session, user_id: int) -> None:
    """The version has already ended them. This does not leave their rows behind."""
    db.query(SignInSession).filter(SignInSession.user_id == user_id).delete(
        synchronize_session=False
    )


def reset_user_password(
    db: Session, email: str, new_hashed_password: str, *, token_version: int
) -> Optional[User]:
    """Set a new password with the `token_version` from a reset link."""
    user = get_user_by_email(db, email)
    if not user or not set_user_password(
        db, user, new_hashed_password, token_version=token_version
    ):
        return None
    logger.info("Password reset for user %d", user.id)
    return user


def end_user_sessions(db: Session, user: User) -> None:
    """End every session, and every reset link, whatever the version is by now."""
    db.query(User).filter(User.id == user.id).update(
        {User.token_version: User.token_version + 1}, synchronize_session=False
    )
    _delete_sessions(db, user.id)
    db.commit()
    db.refresh(user)
    logger.info("Every session ended for user %d", user.id)


def update_user_subscription(
    db: Session, user_id: int, stripe_customer_id: str, status: str
) -> Optional[User]:
    """Update a user's Stripe subscription details."""
    user = get_user_by_id(db, user_id)
    if not user:
        logger.warning("Cannot update subscription: user %d not found", user_id)
        return None
    user.stripe_customer_id = stripe_customer_id
    user.subscription_status = status
    db.commit()
    db.refresh(user)
    logger.info("Updated subscription for user %d: status=%s", user_id, status)
    return user


def deactivate_subscription_by_stripe_id(db: Session, stripe_customer_id: str) -> Optional[User]:
    """Deactivate a subscription by Stripe customer ID."""
    user = get_user_by_stripe_customer_id(db, stripe_customer_id)
    if not user:
        logger.warning("Cannot deactivate: no user with stripe_customer_id %s", stripe_customer_id)
        return None
    user.subscription_status = "cancelled"
    db.commit()
    db.refresh(user)
    logger.info("Subscription deactivated for user %d (stripe: %s)", user.id, stripe_customer_id)
    return user


def count_user_analyses_today(db: Session, user_id: int) -> int:
    """
    Count analyses a user has spent their daily allowance on today.

    Failed jobs are excluded: a user should not lose part of their quota to a
    bad ticker, an upstream outage, or a bug on our side.
    """
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(func.count(AnalysisJob.id))
        .filter(
            AnalysisJob.user_id == user_id,
            AnalysisJob.created_at >= today_start,
            AnalysisJob.status != "failed",
        )
        .scalar()
        or 0
    )
