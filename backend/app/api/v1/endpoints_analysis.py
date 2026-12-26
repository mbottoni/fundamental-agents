import asyncio
import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.shutdown import is_stopping
from app.models.analysis_job import IN_PROGRESS_STATUSES

logger = logging.getLogger("stock_analyzer.api.analysis")

router = APIRouter()

# How long a status request may wait for a change, and how often it looks.
# Less than the 10 seconds Docker gives the API to stop.
MAX_WAIT_SECONDS = 8.0
CHECK_SECONDS = 1.0


def _reuse_existing_analysis(
    db: Session, source: models.AnalysisJob, user_id: int, ticker: str
) -> models.AnalysisJob:
    """
    Give the user their own completed job backed by an existing report.

    The report is copied rather than shared: `Report.job_id` is unique and every
    ownership check keys off the job's owner, so a shared row would either break
    the constraint or hand one user a job they do not own.
    """
    # Born complete, never pending: the job table is the work queue, and a
    # pending row is an invitation for a worker to claim it and run the whole
    # pipeline for a report this function is about to supply.
    job = crud.create_analysis_job(
        db,
        job=schemas.AnalysisJobCreate(ticker=ticker),
        user_id=user_id,
        status="complete",
    )
    crud.copy_report(db, source=source.report, job_id=job.id)

    # The snapshot backs the per-user history, past-call performance and
    # leaderboard views. A user with no row simply never appears in them.
    source_snapshot = crud.get_snapshot_by_job_id(db, job_id=source.id)
    if source_snapshot is not None:
        try:
            crud.copy_snapshot(db, source_snapshot, user_id=user_id, job_id=job.id)
        except Exception as e:  # noqa: BLE001 - never fail a finished report
            logger.error("Could not copy snapshot for job %d: %s", job.id, e)
    else:
        # Jobs predating snapshots, or one whose snapshot insert failed.
        logger.info("Source job %d has no snapshot to copy", source.id)

    db.refresh(job)
    return job


@router.post("/", response_model=schemas.AnalysisJob, status_code=status.HTTP_202_ACCEPTED)
def start_analysis(
    request: schemas.AnalysisJobCreate,
    force: bool = Query(
        False, description="Re-run even if a recent analysis of this ticker exists"
    ),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Start a new stock analysis job for the given ticker.

    A recent completed analysis of the same ticker is reused unless `force` is
    set: the filings are annual, so running it again soon makes the same
    report. Only reports from SEC filings are reused, never the older ones.
    Free-tier users are limited to a daily cap.

    Reuse happens at two levels. The user's own recent analysis is returned
    as-is — they already have that report. Failing that, any user's recent
    analysis of the ticker is copied into a new job for this user: nothing in a
    report depends on who asked for it.
    """
    if not force:
        recent = crud.get_recent_complete_job(
            db,
            user_id=current_user.id,
            ticker=request.ticker,
            within_hours=settings.ANALYSIS_REUSE_HOURS,
        )
        if recent is not None:
            logger.info(
                "Reusing analysis job %d for %s (user %d)",
                recent.id,
                request.ticker,
                current_user.id,
            )
            return recent

    # Enforce free-tier daily limit.
    #
    # This deliberately also covers the shared-reuse path below. That path
    # spends no provider quota, but exempting it would quietly turn the free
    # tier into unlimited analyses for any already-popular ticker — a pricing
    # change, not a caching one.
    if current_user.subscription_status != "active":
        today_count = crud.count_user_analyses_today(db, current_user.id)
        if today_count >= settings.FREE_TIER_DAILY_ANALYSES:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Free plan limit reached ({settings.FREE_TIER_DAILY_ANALYSES} analyses/day). "
                    "Upgrade to Premium for unlimited analyses."
                ),
            )

    if not force:
        shared = crud.get_reusable_job(
            db,
            ticker=request.ticker,
            within_hours=settings.ANALYSIS_REUSE_HOURS,
        )
        if shared is not None:
            job = _reuse_existing_analysis(
                db, source=shared, user_id=current_user.id, ticker=request.ticker
            )
            logger.info(
                "Copied analysis job %d to job %d for %s (user %d) — no provider calls",
                shared.id,
                job.id,
                request.ticker,
                current_user.id,
            )
            return job

    # Creating the row *is* the enqueue: the job table is the queue, and a
    # worker will claim this row. It no longer runs in the web process, so a
    # deploy cannot destroy it mid-flight.
    job = crud.create_analysis_job(db=db, job=request, user_id=current_user.id)
    logger.info("Analysis job %d queued for %s by user %d", job.id, request.ticker, current_user.id)
    return job


def _own_job(db: Session, job_id: int, user_id: int) -> schemas.AnalysisJobProgress:
    """
    The user's job as it is now, as plain data.

    Closing the session gives its connection back to the pool, so that a
    request that is waiting does not hold one. It can still be used again.
    """
    try:
        job = crud.get_analysis_job(db, job_id=job_id)
        if not job:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
        if job.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access this job.",
            )
        return schemas.AnalysisJobProgress.model_validate(job)
    finally:
        db.close()


@router.get("/{job_id}", response_model=schemas.AnalysisJobProgress)
async def get_job_status(
    job_id: int,
    wait_while: Optional[str] = Query(
        None,
        max_length=32,
        description=(
            "A status. While the job still has it, wait a few seconds for it to change "
            "before answering. A finished job is always answered straight away."
        ),
    ),
    seen: Optional[str] = Query(
        None,
        max_length=32,
        description=(
            "Only with `wait_while`: the `progress` of the last answer. A change to the "
            "job's steps then ends the wait too."
        ),
    ),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Get the current status of an analysis job, and its steps.

    With `wait_while`, a change is answered soon after it happens, so a page
    can follow a job with few requests. `async`, so that waiting does not use
    one of the threads other requests need.
    """
    user_id = current_user.id  # before the session is closed
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while True:
        job = await run_in_threadpool(_own_job, db, job_id, user_id)
        if (
            job.status != wait_while
            or (seen is not None and job.progress != seen)
            or job.status not in IN_PROGRESS_STATUSES
            or time.monotonic() >= deadline
            or is_stopping()
        ):
            return job
        await asyncio.sleep(CHECK_SECONDS)


@router.get("/", response_model=list[schemas.AnalysisJob])
def list_user_jobs(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """List all analysis jobs for the current user."""
    return crud.get_user_jobs(db, user_id=current_user.id)
