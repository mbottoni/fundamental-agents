"""
Deleting an account, and everything stored about it. This cannot be undone.

The order is what makes it safe:
1. Lock the account, so that nothing can be added to it meanwhile.
2. Close its checkout pages and cancel its subscriptions, and make sure of each.
3. Only then delete anything, all together or not at all. Just before that is
   saved, write it in the record outside the database (`deletion_record`).

Nothing is deleted unless Stripe confirms every cancellation, or someone could
be charged for an account that is gone. Cancelling cannot be undone, so one
that worked stays cancelled, and it is safe to try again.
"""

from typing import Optional

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from ..core.config import logger
from ..models.alert import Alert
from ..models.analysis_job import AnalysisJob
from ..models.analysis_snapshot import AnalysisSnapshot
from ..models.entered_price import EnteredPrice
from ..models.holding import Holding
from ..models.report import Report
from ..models.sign_in_session import SignInSession
from ..models.stripe_checkout import StripeCheckout
from ..models.stripe_event import StripeEvent
from ..models.stripe_subscription import StripeSubscription
from ..models.user import User
from ..models.watchlist import WatchlistItem
from . import deletion_record, subscriptions

# Every table that belongs to a user, in an order the database allows. Not left
# to its own rules: some of these have none, and the account would be refused.
# A test fails if one is missing.
DELETED = (
    Report,  # the only one found through its analysis
    AnalysisSnapshot,
    Alert,
    AnalysisJob,
    EnteredPrice,
    Holding,
    WatchlistItem,
    SignInSession,
    StripeEvent,
    StripeSubscription,
)
# These stay, without a user. See the model for why.
KEPT_WITHOUT_A_USER = (StripeCheckout,)


class AccountChanged(Exception):
    """The password or the sessions changed after the password was checked."""


def _lock(db: Session, user_id: int) -> Optional[User]:
    # The strongest lock. It also waits for, and then refuses, new rows that
    # point to the account. A weaker one could miss a row added meanwhile.
    return (
        db.query(User)
        .filter(User.id == user_id)
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )


def delete_account(db: Session, user_id: int, hashed_password: str, token_version: int) -> None:
    """
    Delete an account whose password has just been checked, against these.

    Raises `AccountChanged`, `deletion_record.RecordUnavailable`, or what
    `subscriptions.end_everything` raises, and then nothing has been deleted.
    Commits only at the very end.
    """
    user = _lock(db, user_id)
    if user is None:
        return  # another request has just deleted it
    if (user.hashed_password, user.token_version) != (hashed_password, token_version):
        raise AccountChanged()

    subscriptions.end_everything(db, user)
    account_key = user.account_key

    customers = select(StripeSubscription.customer_id).where(
        StripeSubscription.user_id == user_id
    )
    customer_ids = set(db.execute(customers).scalars()) | {user.stripe_customer_id}
    # Reports point to an analysis, not to the account, so lock those too: the
    # worker may be about to save one.
    jobs = select(AnalysisJob.id).where(AnalysisJob.user_id == user_id)
    job_ids = list(db.execute(jobs.with_for_update()).scalars())

    for model in DELETED:
        if model is Report:
            mine = Report.job_id.in_(job_ids)
        elif model is StripeEvent:
            # Some were saved before it was known whose they were.
            known = [customer for customer in customer_ids if customer]
            mine = or_(StripeEvent.user_id == user_id, StripeEvent.customer_id.in_(known))
        else:
            mine = model.user_id == user_id
        db.execute(delete(model).where(mine).execution_options(synchronize_session=False))
    for model in KEPT_WITHOUT_A_USER:
        db.execute(
            update(model)
            .where(model.user_id == user_id)
            .values(user_id=None)
            .execution_options(synchronize_session=False)
        )
    db.execute(
        delete(User).where(User.id == user_id).execution_options(synchronize_session=False)
    )
    db.expunge_all()  # what it still holds is gone
    deletion_record.start(db, account_key)
    db.commit()
    deletion_record.finish(db, account_key)
    logger.info("Account deleted: user %d", user_id)
