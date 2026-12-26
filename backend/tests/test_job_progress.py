"""Waiting for an analysis to change, and not holding up a deploy by doing so."""

import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from app import crud, models
from app.api.v1 import endpoints_analysis
from app.core import shutdown
from app.services.analysis_steps import StepLog
from tests.conftest import TEST_ENGINE
from tests.test_shared_reuse import _register

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(endpoints_analysis, "MAX_WAIT_SECONDS", 0.6)
    monkeypatch.setattr(endpoints_analysis, "CHECK_SECONDS", 0.05)
    monkeypatch.setattr(endpoints_analysis, "is_stopping", lambda: False)


@pytest.fixture
def job(client, auth_headers) -> int:
    response = client.post("/api/v1/analysis/", json={"ticker": "AAPL"}, headers=auth_headers)
    return response.json()["id"]


def ask(client, headers, job, wait_while=None, seen=None):
    """The answer, and how long it took."""
    params = {"wait_while": wait_while} if wait_while else {}
    if seen is not None:
        params["seen"] = seen
    started = time.monotonic()
    response = client.get(f"/api/v1/analysis/{job}", params=params, headers=headers)
    return response, time.monotonic() - started


@pytest.fixture
def looks(monkeypatch) -> list[str]:
    """The status found each time the job is looked up."""
    real, found = endpoints_analysis._own_job, []

    def look(*args):
        job = real(*args)
        found.append(job.status)
        return job

    monkeypatch.setattr(endpoints_analysis, "_own_job", look)
    return found


def test_without_wait_while_the_answer_is_immediate(client, auth_headers, job, looks):
    response, _ = ask(client, auth_headers, job)
    assert (response.status_code, response.json()["status"]) == (200, "pending")
    assert looks == ["pending"]


def test_an_unchanged_job_is_answered_after_the_wait(client, auth_headers, job, looks):
    response, took = ask(client, auth_headers, job, "pending")
    assert (response.status_code, response.json()["status"]) == (200, "pending")
    assert took >= 0.6
    assert len(looks) > 1


def test_a_change_ends_the_wait(client, auth_headers, db, job, monkeypatch, looks):
    # Long enough that the test would clearly be waiting for it.
    monkeypatch.setattr(endpoints_analysis, "MAX_WAIT_SECONDS", 30)
    look = endpoints_analysis._own_job

    def look_then_change(*args):
        found = look(*args)
        if len(looks) == 3:
            crud.update_job_status(db, job_id=job, status="analyzing")
        return found

    monkeypatch.setattr(endpoints_analysis, "_own_job", look_then_change)
    response, took = ask(client, auth_headers, job, "pending")
    assert response.json()["status"] == "analyzing"
    assert looks == ["pending", "pending", "pending", "analyzing"]
    assert took < 15


@pytest.mark.parametrize(
    "now, known",
    [
        ("analyzing", "pending"),  # it changed before the request
        ("pending", "analyzing"),  # a retry goes back to the queue
        ("complete", "complete"),  # nothing more will change
        ("failed", "failed"),
        ("pending", "nonsense"),
    ],
)
def test_there_is_no_wait_when_there_is_nothing_to_wait_for(
    client, auth_headers, db, job, looks, now, known
):
    crud.update_job_status(db, job_id=job, status=now)
    response, _ = ask(client, auth_headers, job, known)
    assert response.json()["status"] == now
    assert looks == [now]


@pytest.fixture
def step_starts(db, job, monkeypatch, looks):
    """A step starts after the third look. The status stays the same."""
    look = endpoints_analysis._own_job

    def look_then_start(*args):
        found = look(*args)
        if len(looks) == 3:
            StepLog(db, job, attempt=0).begin("filings")
        return found

    crud.update_job_status(db, job_id=job, status="analyzing")
    monkeypatch.setattr(endpoints_analysis, "_own_job", look_then_start)


def test_a_change_of_step_ends_the_wait(client, auth_headers, job, monkeypatch, looks, step_starts):
    monkeypatch.setattr(endpoints_analysis, "MAX_WAIT_SECONDS", 30)
    response, took = ask(client, auth_headers, job, "analyzing", seen="0.0")
    answer = response.json()
    assert [step["name"] for step in answer["steps"]] == ["filings"]
    assert answer["progress"] == "0.1"
    assert looks == ["analyzing"] * 4
    assert took < 15


def test_a_page_that_does_not_know_about_steps_waits_for_the_status(
    client, auth_headers, job, looks, step_starts
):
    response, took = ask(client, auth_headers, job, "analyzing")
    assert response.json()["progress"] == "0.1"
    assert took >= 0.6
    assert len(looks) > 4


def test_steps_already_seen_do_not_end_the_wait(client, auth_headers, db, job, looks):
    crud.update_job_status(db, job_id=job, status="analyzing")
    StepLog(db, job, attempt=0).begin("filings")
    _, took = ask(client, auth_headers, job, "analyzing", seen="0.1")
    assert took >= 0.6
    assert len(looks) > 1


def test_another_users_job_is_refused_without_a_wait(client, job):
    headers = _register(client, "other@example.com")
    assert ask(client, headers, job, "pending")[0].status_code == 403
    assert ask(client, headers, 999, "pending")[0].status_code == 404
    assert ask(client, {}, job, "pending")[0].status_code == 401


def test_a_job_deleted_during_the_wait_is_not_found(client, auth_headers, db, job, monkeypatch):
    real, calls = endpoints_analysis._own_job, []

    def look_then_delete(*args):
        found = real(*args)
        if not calls:
            calls.append(1)
            db.query(models.AnalysisJob).delete()
            db.commit()
        return found

    monkeypatch.setattr(endpoints_analysis, "_own_job", look_then_delete)
    assert ask(client, auth_headers, job, "pending")[0].status_code == 404


def test_a_waiting_request_holds_no_database_connection(client, auth_headers, job, monkeypatch):
    """Otherwise a few people watching would use up the pool."""
    from sqlalchemy import event

    held, while_waiting = set(), []
    real_sleep = endpoints_analysis.asyncio.sleep

    def taken(dbapi_connection, record, proxy):
        held.add(id(proxy))

    def returned(dbapi_connection, record):
        held.clear()

    async def sleep(seconds):
        while_waiting.append(len(held))
        await real_sleep(seconds)

    event.listen(TEST_ENGINE, "checkout", taken)
    event.listen(TEST_ENGINE, "checkin", returned)
    monkeypatch.setattr(endpoints_analysis.asyncio, "sleep", sleep)
    try:
        ask(client, auth_headers, job, "pending")
    finally:
        event.remove(TEST_ENGINE, "checkout", taken)
        event.remove(TEST_ENGINE, "checkin", returned)
    assert while_waiting and set(while_waiting) == {0}


def test_a_waiting_request_is_answered_when_the_server_is_stopping(
    client, auth_headers, job, monkeypatch, looks
):
    monkeypatch.setattr(endpoints_analysis, "MAX_WAIT_SECONDS", 30)
    monkeypatch.setattr(endpoints_analysis, "is_stopping", lambda: len(looks) >= 2)
    response, took = ask(client, auth_headers, job, "pending")
    assert (response.status_code, len(looks)) == (200, 2)
    assert took < 15


class TestWatchForStop:
    @pytest.fixture(autouse=True)
    def put_back(self):
        before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
        yield
        for signum, handler in before.items():
            signal.signal(signum, handler)
        shutdown._stopping.clear()

    def test_the_signal_is_noted_and_still_reaches_the_server(self):
        received = []
        signal.signal(signal.SIGTERM, lambda signum, frame: received.append(signum))
        shutdown.watch_for_stop()
        assert not shutdown.is_stopping()
        signal.raise_signal(signal.SIGTERM)
        assert shutdown.is_stopping()
        assert received == [signal.SIGTERM]

    def test_a_default_handler_is_left_alone(self):
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        shutdown.watch_for_stop()
        assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL

    def test_it_does_nothing_outside_the_main_thread(self):
        before = signal.getsignal(signal.SIGTERM)
        thread = threading.Thread(target=shutdown.watch_for_stop)
        thread.start()
        thread.join()
        assert signal.getsignal(signal.SIGTERM) == before


def test_a_real_server_stops_without_finishing_the_wait(tmp_path):
    """
    With the real Uvicorn, because what matters is how the two fit together:
    its handlers are set first, and it waits for open requests.
    """
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    # A wait far longer than the test, so finishing early can only be the signal.
    script = (
        "import uvicorn\n"
        "from app.api.v1 import endpoints_analysis\n"
        "endpoints_analysis.MAX_WAIT_SECONDS = 300\n"
        "from app.main import app\n"
        f"uvicorn.run(app, host='127.0.0.1', port={port}, log_level='warning')\n"
    )
    environment = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{tmp_path}/server.db",
        "ANALYSIS_WORKER_INLINE": "false",
        "ALERT_SWEEP_MINUTES": "0",
    }
    server = subprocess.Popen([sys.executable, "-c", script], cwd=BACKEND, env=environment)
    try:
        for _ in range(240):
            try:
                httpx.get(f"{url}/healthz", timeout=5)
                break
            except httpx.TransportError:
                assert server.poll() is None, "the server did not start"
                time.sleep(0.25)

        account = {"email": "a@example.com", "password": "TestPass123"}
        httpx.post(f"{url}/api/v1/auth/register", json=account, timeout=30)
        login = httpx.post(
            f"{url}/api/v1/auth/login",
            timeout=30,
            data={"username": account["email"], "password": account["password"]},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        job = httpx.post(
            f"{url}/api/v1/analysis/", json={"ticker": "AAPL"}, headers=headers, timeout=30
        ).json()["id"]

        answers = []

        def wait():
            answers.append(
                httpx.get(
                    f"{url}/api/v1/analysis/{job}?wait_while=pending", headers=headers, timeout=120
                )
            )

        waiting = threading.Thread(target=wait)
        waiting.start()
        time.sleep(2)
        assert not answers, "the request did not wait"

        server.send_signal(signal.SIGTERM)
        server.wait(timeout=60)
        waiting.join(timeout=30)
        # It got its answer, rather than being cut off.
        assert [a.status_code for a in answers] == [200]
        assert answers[0].json()["status"] == "pending"
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()
