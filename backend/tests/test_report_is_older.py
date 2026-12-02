"""The office's filing cabinet marks older reports, from the job list alone (#155)."""

from app import crud
from app.schemas.analysis_job import AnalysisJobCreate
from tests.test_sec_analyses import user  # noqa: F401
from tests.test_shared_reuse import _completed_analysis

OLDER = {"ticker": "AAPL", "current_price": 190.0, "recommendation": {"call": "buy"}}


def test_each_job_says_whether_its_report_is_older(client, auth_headers, db, user):  # noqa: F811
    new = _completed_analysis(db, user.id, ticker="KO")
    older = _completed_analysis(db, user.id, ticker="PEP", chart_data=OLDER)
    waiting = crud.create_analysis_job(db, AnalysisJobCreate(ticker="MSFT"), user_id=user.id)
    found = {job["id"]: job for job in client.get("/api/v1/analysis/", headers=auth_headers).json()}
    assert found[new.id]["report_is_older"] is False
    assert found[older.id]["report_is_older"] is True
    assert found[waiting.id]["report_is_older"] is None
