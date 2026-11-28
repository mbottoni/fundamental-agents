from typing import Optional

from sqlalchemy.orm import Session

from ..core.config import logger
from ..models.analysis_job import IN_PROGRESS_STATUSES, AnalysisJob
from ..schemas.analysis_job import AnalysisJobCreate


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

    Re-running the same ticker minutes later costs a full pipeline pass, 20 or more
    provider requests and one of the user's daily analyses, to produce the same
    report from the same quarterly filings.
    """
    return _recent_complete(db, ticker, within_hours, user_id=user_id)


def get_reusable_job(db: Session, ticker: str, within_hours: int) -> Optional[AnalysisJob]:
    """
    Anyone's most recent completed analysis of a ticker, if it is fresh.

    The pipeline's output depends only on the ticker and the provider data
    behind it — nothing in a report is specific to who asked for it — so two
    users analysing the same ticker an hour apart were spending 20 or more provider
    requests each to build byte-identical documents. Against a 250 call/day
    quota that is the difference between serving twenty analyses a day and
    serving hundreds.

    Only jobs that actually produced a report qualify: a job can be 'complete'
    with no report row if the report insert failed, and copying nothing would
    hand the user an empty analysis.
    """
    return _recent_complete(db, ticker, within_hours, require_report=True)


def _recent_complete(
    db: Session,
    ticker: str,
    within_hours: int,
    *,
    user_id: Optional[int] = None,
    require_report: bool = False,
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
    if require_report:
        query = query.filter(AnalysisJob.report.has())
    return query.order_by(AnalysisJob.created_at.desc()).first()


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
