"""
New analyses use SEC filings and nothing else.

Their reports are copied between users, so they must have no price and no call,
and an older report, which has both, must never be given in place of one.
"""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import crud, models
from app.agents import sec_report
from app.agents.orchestrator import Orchestrator
from app.core import sec
from app.schemas.analysis_job import AnalysisJobCreate
from app.services import job_queue
from tests.sec_samples import reportable
from tests.test_rating import TODAY
from tests.test_shared_reuse import _completed_analysis

OLD = {"ticker": "AAPL", "current_price": 190.0, "recommendation": {"call": "buy"}}


@pytest.fixture
def user(db, test_user):
    return crud.get_user_by_email(db, test_user["email"])


@pytest.fixture
def other(db, client):
    details = {"email": "author@example.com", "password": "TestPass123"}
    client.post("/api/v1/auth/register", json=details)
    return crud.get_user_by_email(db, details["email"])


@pytest.fixture
def filings(monkeypatch):
    """The SEC's answer. An exception is raised. Any other request fails the test."""
    answer = {"value": reportable()}

    def statements(ticker):
        if isinstance(answer["value"], Exception):
            raise answer["value"]
        return answer["value"]

    def refuse(*args, **kwargs):
        raise AssertionError(f"an unexpected request: {args}")

    monkeypatch.setattr(sec.client, "statements", statements)
    for name in ("get", "post", "request"):
        monkeypatch.setattr(httpx, name, refuse)
    return answer


def run(db, user, ticker="AAPL"):
    job = crud.create_analysis_job(db, AnalysisJobCreate(ticker=ticker), user_id=user.id)
    failure = Orchestrator(ticker).run_analysis(db=db, job=job)
    if failure is not None:
        # As the worker does after the last try.
        job_queue.requeue_or_fail(db, job.id, failure.message, retry=False)
    db.refresh(job)
    return job, failure is not None and failure.permanent


def start(client, headers, ticker="AAPL"):
    return client.post("/api/v1/analysis/", json={"ticker": ticker}, headers=headers).json()


class TestRunning:
    def test_it_saves_the_new_report_and_the_owner_can_open_it(
        self, client, auth_headers, db, user, filings
    ):
        job, permanent = run(db, user)
        assert (job.status, job.error_message, permanent) == ("complete", None, False)

        answer = client.get(f"/api/v1/reports/{job.report.id}", headers=auth_headers)
        assert answer.status_code == 200
        assert "SEC EDGAR" in answer.json()["content"]
        chart = answer.json()["chart_data"]
        assert chart["sec"]["source"] == "SEC EDGAR"
        assert chart["current_price"] is None
        # The API fills in the older reports' parts, with nothing in them.
        for name in ("call", "composite_score", "confidence"):
            assert chart["recommendation"][name] is None
        assert chart["price_series"] == []

    def test_it_saves_no_price_or_call_for_history_and_alerts(self, db, user, filings):
        run(db, user)
        assert db.query(models.AnalysisSnapshot).count() == 0

    def test_a_private_price_does_not_reach_the_report(self, db, user, filings):
        db.add(
            models.EnteredPrice(
                user_id=user.id, ticker="AAPL", priced_on=TODAY, year_end=TODAY, price=9876.54
            )
        )
        db.commit()
        job, _ = run(db, user)
        assert "9876" not in job.report.content + job.report.chart_data

    def test_the_report_links_to_the_ratings_page_by_its_spelling(self, db, user, filings):
        job, _ = run(db, user, "BRK.B")
        assert job.ticker == "BRK.B"
        assert "(/rating/BRK-B)" in job.report.content

    @pytest.mark.parametrize(
        ("answer", "permanent", "says"),
        [
            (None, True, "No usable annual statements"),
            (sec.SecNotConfigured("x"), True, "not set up"),
            # A failed request says nothing about the company.
            (sec.SecUnavailable("companyfacts: HTTP 403"), False, "try again later"),
        ],
    )
    def test_a_failure_says_why_and_whether_to_try_again(
        self, db, user, filings, answer, permanent, says
    ):
        filings["value"] = answer
        job, told = run(db, user, "ZZZ")
        assert told is permanent
        assert job.status == "failed" and says in job.error_message
        assert "403" not in job.error_message
        assert job.report is None
        assert crud.count_user_analyses_today(db, user.id) == 0


class TestReuse:
    def test_another_users_older_report_is_not_copied(
        self, client, auth_headers, db, other
    ):
        _completed_analysis(db, other.id, chart_data=OLD)
        assert start(client, auth_headers)["status"] == "pending"
        assert db.query(models.Report).count() == 1

    def test_your_own_older_report_is_not_given_back(self, client, auth_headers, db, user):
        old = _completed_analysis(db, user.id, chart_data=OLD)
        job = start(client, auth_headers)
        assert job["id"] != old.id and job["status"] == "pending"

    def test_a_new_report_is_found_behind_a_later_older_one(
        self, client, auth_headers, db, user
    ):
        """After a rollback, the latest report can be an older kind."""
        new = _completed_analysis(db, user.id)
        # Otherwise both are from the same second, and either could be later.
        new.created_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
        _completed_analysis(db, user.id, chart_data=OLD)
        assert start(client, auth_headers)["id"] == new.id

    def test_a_copied_new_report_comes_without_a_price_or_a_call(
        self, client, auth_headers, db, user, other, filings
    ):
        made, _ = run(db, other)
        job = start(client, auth_headers)
        assert job["status"] == "complete" and job["id"] != made.id
        copied = crud.get_report_by_job_id(db, job["id"])
        assert copied.content == made.report.content
        assert json.loads(copied.chart_data)["sec"]
        assert db.query(models.AnalysisSnapshot).count() == 0

    @pytest.mark.parametrize("stored", [None, "", "not json", "[]", "null", '{"sec": null}'])
    def test_chart_data_that_is_not_a_new_reports_is_not_reused(
        self, client, auth_headers, db, other, stored
    ):
        job = _completed_analysis(db, other.id)
        job.report.chart_data = stored
        db.commit()
        assert start(client, auth_headers)["status"] == "pending"


def test_an_older_report_still_opens(client, auth_headers, db, user):
    job = _completed_analysis(db, user.id, chart_data=OLD)
    answer = client.get(f"/api/v1/reports/{job.report.id}", headers=auth_headers)
    assert answer.status_code == 200
    assert answer.json()["chart_data"]["current_price"] == 190.0
    assert answer.json()["chart_data"]["sec"] is None


def test_the_test_reports_are_the_new_kind():
    """Otherwise the reuse tests could pass without testing anything."""
    assert sec_report.build("AAPL", reportable(), TODAY).chart_data["sec"]
