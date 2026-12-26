"""
Asking the SEC for data.

Most of this is about manners and privacy: no request without a contact, the
contact sent to nobody else and never logged, requests spaced out, and no
retry after being told to slow down.
"""

import logging
import threading

import httpx
import pytest

from app.core import sec
from app.core.config import settings
from app.core.market_data import TTLCache
from app.core.sec import SecClient, SecNotConfigured, SecUnavailable
from app.core.usage import USAGE
from tests.test_sec_statements import BASE, company

CONTACT = "contact@example.com"
SPACING = sec.MIN_INTERVAL_SECONDS  # before the fixture below sets it to 0
TICKERS = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Berkshire"},
}


class FakeSec:
    """Answers each URL with its responses in turn, repeating the last."""

    def __init__(self):
        self.calls: list[tuple[httpx.URL, dict]] = []
        self.options: list[dict] = []
        self.tickers: list = [(200, TICKERS)]
        self.facts: list = [(200, company(BASE))]

    def __call__(self, url, headers=None, timeout=None, follow_redirects=True):
        self.calls.append((httpx.URL(url), headers))
        self.options.append({"follow_redirects": follow_redirects})
        queue = self.tickers if "company_tickers" in url else self.facts
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        status, body = item
        request = httpx.Request("GET", url)
        if isinstance(body, str):
            return httpx.Response(status, text=body, request=request)
        return httpx.Response(status, json=body, request=request)

    def asked(self, part: str) -> int:
        return sum(part in str(url) for url, _ in self.calls)


@pytest.fixture(autouse=True)
def fake(monkeypatch) -> FakeSec:
    stub = FakeSec()
    monkeypatch.setattr(sec.httpx, "get", stub)
    monkeypatch.setattr(sec, "MIN_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(sec, "BACKOFF_BASE_SECONDS", 0)
    monkeypatch.setattr(sec, "_PACE", sec._Pace())  # a refusal pauses the whole process
    monkeypatch.setattr(settings, "SEC_CONTACT_EMAIL", CONTACT)
    return stub


@pytest.fixture
def client() -> SecClient:
    return SecClient(cache=TTLCache())


class TestContact:
    @pytest.mark.parametrize("contact", ["", "   "])
    def test_nothing_is_sent_without_one(self, fake, client, monkeypatch, contact):
        monkeypatch.setattr(settings, "SEC_CONTACT_EMAIL", contact)
        with pytest.raises(SecNotConfigured):
            client.statements("AAPL")
        assert fake.calls == []

    def test_it_goes_only_to_the_sec_and_only_in_the_user_agent(self, fake, client):
        client.statements("AAPL")
        assert {url.host for url, _ in fake.calls} == {"www.sec.gov", "data.sec.gov"}
        for url, headers in fake.calls:
            assert url.scheme == "https"
            assert CONTACT in headers["User-Agent"]
            assert CONTACT not in str(url)
            assert not any(CONTACT in v for k, v in headers.items() if k != "User-Agent")
        # A redirect would carry the header to whatever host it names.
        assert all(o == {"follow_redirects": False} for o in fake.options)

    @pytest.mark.parametrize(
        "answer",
        [
            (403, "blocked"),
            (500, "down"),
            (302, "moved"),
            (200, "<html>"),
            httpx.ConnectError(f"cannot connect as {CONTACT}"),
        ],
    )
    def test_it_is_never_logged_or_put_in_an_error(self, fake, client, caplog, answer):
        fake.facts = [answer]
        with caplog.at_level(logging.DEBUG), pytest.raises(SecUnavailable) as failed:
            client.statements("AAPL")
        assert CONTACT not in caplog.text + str(failed.value)


class TestManners:
    @pytest.mark.parametrize("status", [403, 429])
    def test_a_refusal_is_not_retried(self, fake, client, status):
        fake.facts = [(status, "slow down")]
        with pytest.raises(SecUnavailable):
            client.statements("AAPL")
        assert fake.asked("companyfacts") == 1

    @pytest.mark.parametrize("status", [403, 429])
    def test_after_a_refusal_nothing_is_sent_for_a_while(self, fake, client, monkeypatch, status):
        now = [1000.0]
        monkeypatch.setattr(sec.time, "monotonic", lambda: now[0])
        fake.facts = [(status, "slow down"), (200, company(BASE))]
        with pytest.raises(SecUnavailable):
            client.statements("AAPL")
        sent = len(fake.calls)

        # Another user, another company, and another client in this process.
        now[0] += sec.PAUSE_SECONDS - 1
        for ticker, other in (("AAPL", client), ("BRK.B", SecClient(cache=TTLCache()))):
            with pytest.raises(SecUnavailable):
                other.statements(ticker)
        assert len(fake.calls) == sent

        now[0] += 2
        assert client.statements("AAPL") is not None

    @pytest.mark.parametrize("problem", [(503, "busy"), httpx.ReadTimeout("slow")])
    def test_a_passing_failure_is_retried(self, fake, client, problem):
        fake.facts = [problem, (200, company(BASE))]
        assert client.statements("AAPL").income_statement[0]["revenue"] == 100
        assert fake.asked("companyfacts") == 2

    def test_retries_stop(self, fake, client):
        fake.facts = [(503, "busy")]
        with pytest.raises(SecUnavailable):
            client.statements("AAPL")
        assert fake.asked("companyfacts") == sec.MAX_ATTEMPTS

    def test_requests_are_spaced_out_across_threads(self, monkeypatch):
        monkeypatch.setattr(sec, "MIN_INTERVAL_SECONDS", 0.25)
        monkeypatch.setattr(sec.time, "monotonic", lambda: 100.0)
        waits: list[float] = []
        monkeypatch.setattr(sec.time, "sleep", waits.append)
        pace = sec._Pace()
        threads = [threading.Thread(target=pace.wait) for _ in range(5)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(waits) == pytest.approx([0.25, 0.5, 0.75, 1.0])

    def test_two_processes_together_stay_under_the_limit(self):
        assert 2 / SPACING < 10

    def test_requests_are_counted_apart_from_fmp(self, client):
        USAGE.drain()
        client.statements("AAPL")
        client.statements("AAPL")
        counted = USAGE.drain()
        assert counted[("sec", "companyfacts")]["requests"] == 1
        assert counted[("sec", "companyfacts")]["cache_hits"] == 1
        assert not [key for key in counted if key[0] == "fmp"]


class TestAnswers:
    def test_the_number_is_padded_and_share_classes_are_found(self, fake, client):
        client.statements("brk.b")
        assert str(fake.calls[-1][0]).endswith("/CIK0001067983.json")

    def test_an_unknown_ticker_is_none_and_asks_for_no_facts(self, fake, client):
        assert client.statements("NOPE") is None
        assert fake.asked("companyfacts") == 0

    @pytest.mark.parametrize("answer", [(404, "none"), (200, {"facts": {}})])
    def test_having_no_statements_is_none_and_remembered(self, fake, client, answer):
        fake.facts = [answer]
        assert client.statements("AAPL") is None
        assert client.statements("AAPL") is None
        assert fake.asked("companyfacts") == 1

    def test_a_failure_is_not_none_and_not_remembered(self, fake, client):
        fake.facts = [(400, "bad"), (200, company(BASE))]
        with pytest.raises(SecUnavailable):
            client.statements("AAPL")
        assert client.statements("AAPL") is not None

    @pytest.mark.parametrize("answer", [(200, {}), (404, "gone")])
    def test_a_missing_ticker_list_is_a_failure(self, fake, client, answer):
        """Otherwise every company would look unknown for a day."""
        fake.tickers = [answer]
        with pytest.raises(SecUnavailable):
            client.statements("AAPL")

    def test_the_cached_result_is_the_same(self, fake, client):
        assert client.statements("AAPL") == client.statements("AAPL")
        assert (fake.asked("company_tickers"), fake.asked("companyfacts")) == (1, 1)


def test_the_command_shows_what_was_not_found(monkeypatch, capsys):
    from app import manage

    monkeypatch.setattr(sec, "client", SecClient(cache=TTLCache()))
    assert manage.main(["sec", "AAPL"]) == 0
    out = capsys.readouterr().out
    assert "Source: SEC EDGAR" in out and "not found" in out and "totalDebt" in out
    assert manage.main(["sec", "NOPE"]) == 1

    monkeypatch.setattr(sec, "client", SecClient(cache=TTLCache()))  # nothing cached
    monkeypatch.setattr(settings, "SEC_CONTACT_EMAIL", "")
    assert manage.main(["sec", "AAPL"]) == 1
    assert "SEC_CONTACT_EMAIL is not set" in capsys.readouterr().out
