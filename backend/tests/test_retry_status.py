"""
A try that will be tried again never looks like a final failure.

A page stops following a job as soon as it has failed. So these run the real
worker with the real pipeline, and look at the job after every commit, as a
page could.
"""

import pytest
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app import crud, worker
from app.agents import orchestrator
from app.core import sec
from app.core.config import settings
from app.schemas.analysis_job import AnalysisJobCreate
from app.services import job_queue
from tests.conftest import TEST_ENGINE, TestSessionLocal
from tests.test_sec_analyses import filings, user  # noqa: F401


@pytest.fixture
def job(db, user, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worker, "SessionLocal", TestSessionLocal)
    return crud.create_analysis_job(db, AnalysisJobCreate(ticker="AAPL"), user_id=user.id)


@pytest.fixture
def seen(job):
    """What each commit leaves for others to see, without repeats."""
    found, job_id = [], job.id

    def look(session):
        with TEST_ENGINE.connect() as connection:
            row = connection.execute(
                text("SELECT status, error_message FROM analysisjobs WHERE id = :id"),
                {"id": job_id},
            ).one()
        if not found or found[-1] != tuple(row):
            found.append(tuple(row))

    event.listen(Session, "after_commit", look)
    yield found
    event.remove(Session, "after_commit", look)


def one_try(db):
    claimed = job_queue.claim_next_job(db, worker_id="a worker")
    worker._run_one(claimed.id, claimed.ticker)


def test_a_failure_that_is_tried_again_is_never_shown(db, job, seen, filings):  # noqa: F811
    answer, filings["value"] = filings["value"], sec.SecUnavailable("down")
    one_try(db)
    assert seen == [("gathering_data", None), ("pending", None)]

    filings["value"] = answer
    one_try(db)
    assert "failed" not in [status for status, _ in seen]
    assert seen[-1] == ("complete", None)


def test_an_error_nobody_expected_is_not_shown_either(
    db,
    job,
    seen,
    filings,
    monkeypatch,  # noqa: F811
):
    def fail(*args, **kwargs):
        raise KeyError("a bug")

    monkeypatch.setattr(orchestrator.crud, "create_report", fail)
    one_try(db)
    assert "failed" not in [status for status, _ in seen]
    assert seen[-1] == ("pending", None)


def test_the_last_failure_is_shown_once_with_its_reason(db, job, seen, filings):  # noqa: F811
    filings["value"] = sec.SecUnavailable("down")
    for _ in range(settings.ANALYSIS_MAX_ATTEMPTS):
        assert "failed" not in [status for status, _ in seen]
        one_try(db)
    failures = [row for row in seen if row[0] == "failed"]
    assert len(failures) == 1
    assert "could not be loaded just now" in failures[0][1]
    db.refresh(job)
    assert (job.status, job.locked_at, job.locked_by) == ("failed", None, None)
    assert [step["state"] for step in job.steps] == ["failed"]


def test_a_permanent_failure_is_shown_after_one_try(db, job, seen, filings):  # noqa: F811
    filings["value"] = None
    one_try(db)
    assert [status for status, _ in seen] == ["gathering_data", "failed"]
    assert "No usable annual statements" in seen[-1][1]
    db.refresh(job)
    assert (job.attempts, job.locked_at) == (1, None)
