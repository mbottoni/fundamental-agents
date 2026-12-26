"""
Running without a news source.

The live site has none: NewsAPI's free plan does not allow production use. Two
things must hold. Nothing is sent to NewsAPI, and having no news is never
mistaken for neutral news, in the score or in the report.
"""

import httpx
import pytest

from app.agents import data_gathering_agent
from app.agents.data_gathering_agent import DataGatheringAgent
from app.agents.narrative_agent import NarrativeAgent
from app.agents.news_sentiment_agent import NewsSentimentAgent
from app.agents.recommendation import RecommendationEngine
from app.agents.synthesis_reporting_agent import SynthesisReportingAgent
from app.core import market_data
from app.core.config import Settings
from tests.test_recommendation import metrics_payload, sentiment_payload, technical_payload


@pytest.fixture
def hosts(monkeypatch) -> list[str]:
    """Every host a request is sent to. Everything is answered with one row."""
    market_data.CACHE.clear()
    asked: list[str] = []

    def get(url, params=None, timeout=None):
        asked.append(httpx.URL(url).host)
        return httpx.Response(
            200, json=[{"companyName": "Apple Inc."}], request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(market_data.httpx, "get", get)
    yield asked
    market_data.CACHE.clear()


@pytest.fixture
def no_source() -> dict:
    return NewsSentimentAgent().run([], enabled=False)


def test_the_app_starts_without_a_key(monkeypatch):
    monkeypatch.delenv("NEWS_API_KEY", raising=False)
    settings = Settings(
        _env_file=None,
        SECRET_KEY="a-long-enough-value-for-the-length-check-0123456789",
        DATABASE_URL="postgresql://u:p@db/app",
        FINANCIAL_MODELING_PREP_API_KEY="k",
        STRIPE_SECRET_KEY="sk_test_x",
        STRIPE_WEBHOOK_SECRET="whsec_x",
    )
    assert settings.NEWS_API_KEY == ""


@pytest.mark.parametrize("key", ["", "a-key"])
def test_newsapi_is_contacted_only_with_a_key(monkeypatch, hosts, key):
    monkeypatch.setattr(data_gathering_agent.settings, "NEWS_API_KEY", key)
    raw = DataGatheringAgent().run("AAPL")
    assert ("newsapi.org" in hosts) is bool(key)
    assert raw["news_enabled"] is bool(key)
    assert "financialmodelingprep.com" in hosts  # the rest of the run happened


def test_news_cached_from_before_is_not_used(monkeypatch, hosts):
    """With a shared cache, articles can outlive the key that fetched them."""
    monkeypatch.setattr(data_gathering_agent.settings, "NEWS_API_KEY", "")
    agent = DataGatheringAgent()
    key = data_gathering_agent.cache_key("newsapi", {"q": '"Apple Inc." OR "AAPL"'})
    agent.client.cache.set(key, [{"title": "Old news about Apple"}], 60)
    assert agent.get_news("AAPL", "Apple Inc.") == []


def evaluate(sentiment: dict) -> dict:
    return RecommendationEngine().evaluate(
        metrics=metrics_payload(),
        valuation={"dcf_intrinsic_value_per_share": 110.0},
        technical=technical_payload(),
        risk={"risk_rating": "moderate"},
        sentiment=sentiment,
        current_price=100.0,
    )


def news_factor(assessment: dict) -> dict:
    return next(f for f in assessment["factors"] if f["key"] == "sentiment")


def test_the_other_factors_share_the_news_weight(no_source):
    without = evaluate(no_source)
    factor = news_factor(without)
    assert factor["score"] is None
    assert factor["drivers"] == ["no news source — not scored"]

    scored = [f for f in without["factors"] if f["score"] is not None]
    weight = sum(f["weight"] for f in scored)
    expected = sum(f["score"] * f["weight"] for f in scored) / weight
    assert without["composite_score"] == pytest.approx(expected, abs=0.01)
    assert without["coverage"] == pytest.approx(weight, abs=0.01)


def test_no_news_is_not_neutral_news(no_source):
    """A neutral reading is a score of 0, which pulls the total towards 0."""
    neutral = evaluate(sentiment_payload(compound=0.0))
    without = evaluate(no_source)
    assert news_factor(neutral)["score"] == 0
    assert abs(without["composite_score"]) > abs(neutral["composite_score"])
    assert without["coverage"] < neutral["coverage"]


@pytest.mark.parametrize(
    ("sentiment", "reason"),
    [
        (NewsSentimentAgent().run([], enabled=False), "This analysis has no news source."),
        (NewsSentimentAgent().run([]), "No news articles were returned."),
    ],
)
def test_the_report_gives_the_reason_and_no_mood(sentiment, reason):
    section = SynthesisReportingAgent()._section_sentiment(sentiment)
    assert reason in section
    assert "News is not part of the score" in section
    for word in ("Neutral", "Overall Mood", "Compound"):
        assert word not in section


def test_the_report_still_gives_the_mood_when_there_are_articles():
    section = SynthesisReportingAgent()._section_sentiment(sentiment_payload(compound=0.0))
    assert "**Overall Mood:** Neutral" in section


def test_the_written_summary_is_given_no_score(no_source):
    def given(sentiment: dict) -> dict:
        return NarrativeAgent(api_key="").build_payload(
            ticker="AAPL",
            profile={},
            assessment={},
            metrics={},
            valuation={},
            risk={},
            peers={},
            earnings={},
            sentiment=sentiment,
            current_price=None,
        )["sentiment"]

    assert given(no_source) == {"score": None, "articles": 0}
    assert given(sentiment_payload(compound=0.0))["score"] == 0.0
