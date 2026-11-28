"""
Admitting analyses against the shared provider quota.

Checked twice: when a free account asks for an analysis, so the answer comes at
once, and again when a worker is about to run it. The second covers what the
first cannot see: several requests accepted at the same moment, and retries,
each of which costs as much as a first attempt.
"""

from typing import Optional

from sqlalchemy.orm import Session

from ..core.budget import free_share
from ..core.config import settings
from ..core.usage import USAGE
from ..models.analysis_job import IN_PROGRESS_STATUSES, RUNNING_STATUSES, AnalysisJob
from ..models.user import User
from .provider_usage import requests_in_window


ANALYSIS_REFUSED = (
    "Today's shared allowance for new analyses on free accounts has been used up. "
    "This did not use one of your daily analyses. Please try again later."
)


def _fits(db: Session, others: int) -> bool:
    """Whether one more analysis fits in the free share, after `others` more."""
    if settings.PROVIDER_DAILY_QUOTA <= 0:
        return True
    cost = settings.PROVIDER_ANALYSIS_COST
    # Plus what this process has not stored yet: in the worker, that is the
    # analysis that has only just finished.
    used = requests_in_window(db) + USAGE.pending("fmp")
    return used + (others + 1) * cost <= free_share()


def can_queue(db: Session, user: User) -> bool:
    """
    Whether this account may start a new analysis now.

    Every job not yet finished counts in full, premium ones included: they
    will spend their requests before this one does. A running job's own
    requests may be counted twice, which errs towards the reserve.
    """
    if user.subscription_status == "active":
        return True
    unfinished = (
        db.query(AnalysisJob).filter(AnalysisJob.status.in_(IN_PROGRESS_STATUSES)).count()
    )
    return _fits(db, unfinished)


def can_run(db: Session, job: AnalysisJob) -> bool:
    """
    Whether a worker may start this claimed job.

    Only the other running jobs count here. Queued ones are checked when
    their own turn comes; counting them would let a long queue block itself.
    """
    owner: Optional[User] = db.get(User, job.user_id)
    if owner is not None and owner.subscription_status == "active":
        return True
    running = (
        db.query(AnalysisJob)
        .filter(AnalysisJob.status.in_(RUNNING_STATUSES), AnalysisJob.id != job.id)
        .count()
    )
    return _fits(db, running)
