from typing import Optional

from sqlalchemy.orm import Session

from ..core.config import logger
from ..models.analysis_job import IN_PROGRESS_STATUSES, AnalysisJob
from ..schemas.analysis_job import AnalysisJobCreate
from .crud_report import is_sec_report


def create_analysis_job(
    db: Session, job: AnalysisJobCreate, user_id: int, status: Optional[str] = None
) -> AnalysisJob:
    """
    Create a new analysis job for a user.

    A job is queued (`pending`) unless a status is given. Creating the row is
    what enqueues it, so a job that must not be run by a worker has to be
    created in its final status, not moved there afterwards.
    """
    db_job = AnalysisJob(ticker=job.ticker, user_id=user_id)
    if status is not None:
        db_job.status = status
    db.add(db_job)
    db.commit()
    db.refresh(db_job)
    logger.info("Created analysis job %d for ticker %s (user %d)", db_job.id, job.ticker, user_id)
    return db_job


def get_analysis_job(db: Session, job_id: int) -> Optional[AnalysisJob]:
    """Retrieve an analysis job by its ID."""
    return db.query(AnalysisJob).filter(AnalysisJob.id == job_id).first()


def get_recent_complete_job(
    db: Session, user_id: int, ticker: str, within_hours: int
) -> Optional[AnalysisJob]:
    """
    The user's most recent completed analysis of a ticker, if it is fresh.

    Re-running the same ticker minutes later uses one of the user's daily
    analyses to make the same report from the same filings.
    """
    return _recent_complete(db, ticker, within_hours, user_id=user_id)


def get_reusable_job(db: Session, ticker: str, within_hours: int) -> Optional[AnalysisJob]:
    """
    Anyone's most recent completed analysis of a ticker, if it is fresh.

    Nothing in a report is specific to who asked for it: it depends only on
    the ticker, the filings and the day.

    Only jobs that actually produced a report qualify: a job can be 'complete'
    with no report row if the report insert failed, and copying nothing would
    hand the user an empty analysis.
    """
    return _recent_complete(db, ticker, within_hours)


def _recent_complete(
    db: Session,
    ticker: str,
    within_hours: int,
    *,
    user_id: Optional[int] = None,
) -> Optional[AnalysisJob]:
    from datetime import datetime, timedelta, timezone

    cutoff = datetime.now(timezone.utc) - timedelta(hours=within_hours)
    query = db.query(AnalysisJob).filter(
        AnalysisJob.ticker == ticker.upper(),
        AnalysisJob.status == "complete",
        AnalysisJob.created_at >= cutoff,
    )
    if user_id is not None:
        query = query.filter(AnalysisJob.user_id == user_id)
    # Only the new reports. The older ones have a price and a call, so reusing
    # one would give them to someone who asked for a new report.
    # A job can also be complete with no report, if saving the report failed.
    for job in query.order_by(AnalysisJob.created_at.desc()):
        if job.report is not None and is_sec_report(job.report):
            return job
    return None


def get_user_jobs(db: Session, user_id: int) -> list[AnalysisJob]:
    """Retrieve all analysis jobs for a user, ordered by most recent first."""
    return (
        db.query(AnalysisJob)
        .filter(AnalysisJob.user_id == user_id)
        .order_by(AnalysisJob.created_at.desc())
        .all()
    )


def update_job_status(
    db: Session, job_id: int, status: str, error_message: Optional[str] = None
) -> Optional[AnalysisJob]:
    """
    Update the status of an analysis job.

    A failure message is recorded alongside the status so the user gets a
    reason rather than a bare "failed"; advancing to any other status clears
    any message left by an earlier attempt.
    """
    db_job = get_analysis_job(db, job_id)
    if not db_job:
        logger.warning("Cannot update status: job %d not found", job_id)
        return None
    db_job.status = status
    db_job.error_message = error_message
    db.commit()
    db.refresh(db_job)
    logger.info("Job %d status updated to '%s'", job_id, status)
    return db_job


def fail_stale_jobs(db: Session, message: str) -> int:
    """
    Mark jobs that were still running as failed.

    Analyses run as in-process background tasks, so a restart leaves them
    stranded in a non-terminal status and the frontend polls them forever.
    """
    stale = (
        db.query(AnalysisJob)
        .filter(AnalysisJob.status.in_(IN_PROGRESS_STATUSES))
        .all()
    )
    for job in stale:
        job.status = "failed"
        job.error_message = message
    if stale:
        db.commit()
        logger.warning("Marked %d interrupted job(s) as failed", len(stale))
    return len(stale)
