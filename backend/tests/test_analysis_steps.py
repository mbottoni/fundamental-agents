"""
The steps of an analysis are the ones that really ran, when they ran.

The page shows them as people at work. A step from an earlier try, or one whose
worker has died, would show work that nobody is doing.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from app import crud, models
from app.agents import orchestrator, sec_report
from app.agents.orchestrator import Orchestrator
from app.core import sec
from app.core.config import settings
from app.models.analysis_job import STEPS
from app.schemas.analysis_job import AnalysisJobCreate, AnalysisStep
from app.services import job_queue
from app.services.analysis_steps import StepLog
from tests.test_sec_analyses import filings, run, start, user  # noqa: F401
from tests.test_shared_reuse import _register

# The work each step is about.
WORK = {
    "filings": (sec.client, "statements"),
    "business": (sec_report.rating, "rate_business"),
    "value": (sec_report.rating, "estimate_value"),
    "figures": (sec_report, "_history"),
    "report": (orchestrator.crud, "create_report"),
}


def new_job(db, user) -> models.AnalysisJob:  # noqa: F811
    return crud.create_analysis_job(db, AnalysisJobCreate(ticker="AAPL"), user_id=user.id)


def claim(db) -> models.AnalysisJob:
    job = job_queue.claim_next_job(db, worker_id="a worker")
    assert job is not None
    return job


def states(job) -> list[tuple[str, str]]:
    return [(step["name"], step["state"]) for step in job.steps]


def progress(client, headers, job_id: int) -> dict:
    answer = client.get(f"/api/v1/analysis/{job_id}", headers=headers)
    assert answer.status_code == 200
    return answer.json()


def test_the_work_and_the_schema_have_every_step():
    assert tuple(WORK) == STEPS
    assert AnalysisStep.model_fields["name"].annotation.__args__ == STEPS


def test_a_finished_job_has_every_step_in_order(
    client,
    auth_headers,
    db,
    user,
    filings,  # noqa: F811
):
    before = datetime.now(timezone.utc)
    job, _ = run(db, user)
    after = datetime.now(timezone.utc)

    steps = progress(client, auth_headers, job.id)["steps"]
    assert [(step["name"], step["state"]) for step in steps] == [
        (name, "done") for name in ("filings", "business", "value", "figures", "report")
    ]
    times = [
        datetime.fromisoformat(step[when]) for step in steps for when in ("started_at", "ended_at")
    ]
    # One at a time: each ends before the next one starts.
    assert [before, *times, after] == sorted([before, *times, after])


@pytest.mark.parametrize("name", STEPS)
def test_a_step_is_saved_before_its_work_starts(
    db,
    user,
    filings,
    monkeypatch,
    name,  # noqa: F811
):
    target, attribute = WORK[name]
    real, seen = getattr(target, attribute), []

    def work(*args, **kwargs):
        # Committed, or nobody else could see it. (The last step also has a
        # change of status after it, which leaves a transaction open.)
        if name != "report":
            assert not db.in_transaction()
        db.expire_all()
        seen.append(states(db.query(models.AnalysisJob).one()))
        return real(*args, **kwargs)

    monkeypatch.setattr(target, attribute, work)
    job, _ = run(db, user)
    assert job.status == "complete"
    earlier = STEPS[: STEPS.index(name)]
    assert seen == [[*((step, "done") for step in earlier), (name, "working")]]


@pytest.mark.parametrize("name", STEPS)
def test_a_failure_is_in_the_step_where_it_happened(
    client,
    auth_headers,
    db,
    user,
    filings,
    monkeypatch,
    name,  # noqa: F811
):
    def fail(*args, **kwargs):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(*WORK[name], fail)
    job, _ = run(db, user)

    answer = progress(client, auth_headers, job.id)
    assert answer["status"] == "failed"
    earlier = STEPS[: STEPS.index(name)]
    assert [(step["name"], step["state"]) for step in answer["steps"]] == [
        *((step, "done") for step in earlier),
        (name, "failed"),
    ]
    assert all(step["ended_at"] for step in answer["steps"])
    assert "secret" not in json.dumps(answer["steps"]) + json.dumps(job.step_log)


def test_steps_hold_only_names_and_times(db, user, filings):  # noqa: F811
    job, _ = run(db, user)
    assert set(job.step_log) == {"attempt", "steps"}
    for step in job.step_log["steps"]:
        assert set(step) == {"name", "started_at", "ended_at", "failed"}


def test_a_step_nobody_knows_is_refused(db, user):  # noqa: F811
    with pytest.raises(ValueError):
        StepLog(db, new_job(db, user).id, attempt=0).begin("AAPL at $190")


class TestAnotherTry:
    def test_it_has_only_its_own_steps(
        self,
        client,
        auth_headers,
        db,
        user,
        filings,  # noqa: F811
    ):
        answer, filings["value"] = filings["value"], sec.SecUnavailable("down")
        new_job(db, user)
        job = claim(db)
        Orchestrator(job.ticker).run_analysis(db=db, job=job)
        db.refresh(job)
        assert states(job) == [("filings", "failed")]

        # Nobody works on it while it waits, or before the next try starts.
        assert job_queue.requeue_or_fail(db, job.id, "down")
        waiting = progress(client, auth_headers, job.id)
        assert (waiting["status"], waiting["steps"], waiting["attempts"]) == ("pending", [], 1)
        job = claim(db)
        assert job.attempts == 2
        claimed = progress(client, auth_headers, job.id)
        assert (claimed["status"], claimed["steps"], claimed["attempts"]) == (
            "gathering_data",
            [],
            2,
        )
        assert claimed["progress"] != waiting["progress"]

        filings["value"] = answer
        Orchestrator(job.ticker).run_analysis(db=db, job=job)
        db.refresh(job)
        assert states(job) == [(name, "done") for name in STEPS]

    def test_a_slow_worker_cannot_write_over_the_one_that_took_its_job(
        self,
        db,
        user,  # noqa: F811
    ):
        new_job(db, user)
        job = claim(db)
        slow = StepLog(db, job.id, job.attempts)
        slow.begin("filings")

        job.status, job.locked_at = "pending", None
        db.commit()
        job = claim(db)
        StepLog(db, job.id, job.attempts).begin("filings")
        db.refresh(job)
        theirs = job.step_log

        slow.begin("business")
        slow.finish(failed=True)
        db.refresh(job)
        assert job.step_log == theirs
        assert states(job) == [("filings", "working")]

    def test_one_job_does_not_change_another(self, db, user):  # noqa: F811
        mine, other = new_job(db, user), new_job(db, user)
        StepLog(db, mine.id, attempt=0).begin("filings")
        db.refresh(other)
        assert other.step_log is None

    def test_a_worker_that_died_is_not_still_working(self, db, user):  # noqa: F811
        new_job(db, user)
        job = claim(db)
        StepLog(db, job.id, job.attempts).begin("filings")
        db.refresh(job)
        assert states(job) == [("filings", "working")]

        # Its last try, so it fails. It could not say that it stopped.
        job.attempts = settings.ANALYSIS_MAX_ATTEMPTS
        job.step_log = {**job.step_log, "attempt": job.attempts}
        job.locked_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
        job_queue.reclaim_expired_jobs(db)
        db.refresh(job)
        assert (job.status, states(job)) == ("failed", [("filings", "failed")])
        assert job.steps[0]["ended_at"] is None  # nobody knows when


def test_nothing_is_saved_for_a_job_that_was_deleted(db, user):  # noqa: F811
    job = new_job(db, user)
    steps = StepLog(db, job.id, attempt=0)
    steps.begin("filings")
    db.delete(job)
    db.commit()
    steps.begin("business")
    steps.finish()
    assert db.query(models.AnalysisJob).count() == 0


class TestWithoutSteps:
    def test_a_copied_report_has_none(
        self,
        client,
        auth_headers,
        db,
        user,
        filings,  # noqa: F811
    ):
        done, _ = run(db, user)
        assert len(done.steps) == len(STEPS)
        headers = _register(client, "other@example.com")

        copy = start(client, headers)
        assert (copy["status"], copy["id"] != done.id) == ("complete", True)
        assert progress(client, headers, copy["id"])["steps"] == []
        assert client.get(f"/api/v1/analysis/{done.id}", headers=headers).status_code == 403

    def test_starting_and_listing_do_not_give_steps_to_replay(
        self,
        client,
        auth_headers,
        db,
        user,
        filings,  # noqa: F811
    ):
        done, _ = run(db, user)
        # Their own report, which is already on file.
        again = start(client, auth_headers)
        assert again["id"] == done.id
        assert "steps" not in again
        (listed,) = client.get("/api/v1/analysis/", headers=auth_headers).json()
        assert "steps" not in listed

    def test_an_older_job_still_opens(self, client, auth_headers, db, user):  # noqa: F811
        job = new_job(db, user)
        job.status, job.attempts = "complete", 1
        db.commit()
        answer = progress(client, auth_headers, job.id)
        assert (answer["steps"], answer["progress"]) == ([], "1.0")

    def test_a_step_from_a_newer_version_is_left_out(
        self,
        client,
        auth_headers,
        db,
        user,
        filings,  # noqa: F811
    ):
        job, _ = run(db, user)
        newer = {**job.step_log["steps"][0], "name": "something new"}
        job.step_log = {**job.step_log, "steps": [newer, *job.step_log["steps"]]}
        db.commit()
        names = [step["name"] for step in progress(client, auth_headers, job.id)["steps"]]
        assert tuple(names) == STEPS


def test_progress_changes_with_every_start_end_and_try(db, user, filings):  # noqa: F811
    job = new_job(db, user)
    found = [job.progress]

    def look():
        db.refresh(job)
        found.append(job.progress)

    claim(db)
    look()
    steps = StepLog(db, job.id, attempt=1)
    for name in STEPS:
        steps.begin(name)
        look()
    steps.finish()
    look()
    assert len(set(found)) == len(found)
    look()
    assert found[-1] == found[-2]
