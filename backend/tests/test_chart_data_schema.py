"""
The chart payload schema must describe what the pipeline actually emits.

`_build_chart_data` used to return a bare dict whose shape was mirrored by hand
in the frontend's TypeScript. Nothing enforced the mirror and nothing failed
when it drifted — the chart just rendered empty.

Now that the shape is declared, a wrong field name is worse than useless: it
would be *dropped* on serialization, so these tests assert that validating a
real payload preserves every value in it.
"""

from typing import Any

import pytest

from app.agents.orchestrator import Orchestrator
from app.agents.technical_analysis_agent import TechnicalAnalysisAgent
from app.schemas.chart_data import ChartData


def _assert_preserved(source: Any, result: Any, path: str = "") -> None:
    """Every key and value in `source` must survive into `result` unchanged."""
    if isinstance(source, dict):
        assert isinstance(result, dict), f"{path}: expected a dict, got {type(result)}"
        for key, value in source.items():
            assert key in result, f"{path}.{key} was dropped by the schema"
            _assert_preserved(value, result[key], f"{path}.{key}")
    elif isinstance(source, list):
        assert isinstance(result, list), f"{path}: expected a list"
        assert len(source) == len(result), f"{path}: length changed"
        for i, item in enumerate(source):
            _assert_preserved(item, result[i], f"{path}[{i}]")
    else:
        assert source == result, f"{path}: {source!r} became {result!r}"


def price_history(sessions: int = 300) -> list[dict]:
    """Newest first, as the provider returns them; long enough for every window."""
    return [
        {
            "date": f"session-{i}",
            "close": 200 - i * 0.2 + (i % 7),
            "high": 202 - i * 0.2 + (i % 7),
            "low": 198 - i * 0.2 + (i % 7),
            "volume": 5_000_000 + (i % 11) * 100_000,
        }
        for i in range(sessions)
    ]


def segment_rows(newest: dict) -> list[dict]:
    """Two years, newest first, with the provider's fields (seen 2026-11-28)."""
    return [
        {
            "symbol": "AAPL",
            "fiscalYear": year,
            "period": "FY",
            "reportedCurrency": "USD",
            "date": f"{year}-09-26",
            "data": data,
        }
        for year, data in ((2026, newest), (2025, {"Last year": 1}))
    ]


@pytest.fixture
def built_payload() -> dict:
    """What the orchestrator emits for a company with complete data."""
    orchestrator = Orchestrator("AAPL")
    return orchestrator._build_chart_data(
        raw_data={
            "profile": {"companyName": "Apple Inc."},
            "prices": [
                {
                    "date": "2026-03-02",
                    "close": 190.5,
                    "high": 191.0,
                    "low": 188.0,
                    "volume": 5_000_000,
                },
                {
                    "date": "2026-03-01",
                    "close": 188.0,
                    "high": 189.0,
                    "low": 187.0,
                    "volume": 4_000_000,
                },
            ],
            "revenue_segments": {
                "product": segment_rows({"iPhone": 200_000, "Mac": 40_000}),
                "geographic": segment_rows({"Americas": 150_000}),
            },
            "dividend_history": [{"date": "2026-02-10", "dividend": 0.25}],
        },
        metrics={
            "groups": {
                "profitability": {
                    "gross_margin": 0.45,
                    "operating_margin": 0.30,
                    "net_margin": 0.25,
                    "roe": 1.5,
                    "roa": 0.28,
                    "roic": 0.55,
                },
                "valuation": {
                    "pe_ratio": 30.1,
                    "pb_ratio": 45.0,
                    "ps_ratio": 7.5,
                    "ev_ebitda": 22.0,
                    "peg_ratio": 2.4,
                },
                "growth": {"revenue_growth": 0.08, "net_income_growth": 0.11, "eps_growth": 0.13},
                "liquidity": {"current_ratio": 1.1, "quick_ratio": 0.9},
                "leverage": {"de_ratio": 1.8, "interest_coverage": 25.0},
            },
        },
        # From the agent itself, never by hand: a hand-written version used the
        # same wrong names as the schema, so the two agreed with each other
        # while every real value was dropped.
        technical=TechnicalAnalysisAgent().run({"prices": price_history()}),
        risk={
            "risk_rating": "Moderate",
            "annual_volatility": 0.27,
            "sharpe_ratio": 1.1,
            "sortino_ratio": 1.4,
            "max_drawdown_pct": -18.2,
            "beta": 1.15,
            "var_historical_95": -0.031,
            "annualized_return": 0.19,
            "window_start": "2025-03-01",
            "window_end": "2026-03-01",
        },
        sentiment={
            "positive_articles_count": 7,
            "neutral_articles_count": 3,
            "negative_articles_count": 2,
            "average_sentiment_compound": 0.31,
        },
        valuation={
            "dcf_intrinsic_value_per_share": 205.0,
            "wacc": 0.085,
            "sensitivity": {"low": 170.0, "high": 250.0},
            "net_debt": -50_000,
            "status": "ok",
            "error": None,
        },
        assessment={
            "recommendation": "BUY",
            "composite_score": 71.5,
            "confidence": 80,
            "rationale": "Quality compounder at a fair price.",
            "coverage": 0.9,
            "factors": [
                {
                    "key": "valuation",
                    "label": "Valuation",
                    "weight": 0.3,
                    "score": 62.0,
                    "drivers": ["DCF suggests 8% upside"],
                },
            ],
        },
        peers={
            "peer_count": 3,
            "peers": [{"symbol": "MSFT", "name": "Microsoft", "market_cap": 3.1e12}],
            "comparisons": [
                {
                    "key": "pe_ratio",
                    "label": "P/E",
                    "company": 30.1,
                    "peer_median": 27.0,
                    "premium_discount": 0.115,
                    "percentile": 0.66,
                    "lower_is_better": True,
                    "verdict": "12% above the peer median",
                },
            ],
            "sector": {
                "sector": "Technology",
                "industry": "Consumer Electronics",
                "sector_pe": 28.0,
                "industry_pe": 26.0,
                "vs_sector_pe": 0.075,
                "vs_industry_pe": 0.157,
                "as_of": "2026-03-01",
            },
            "relative_valuation_score": 58.0,
            "summary": "Slightly expensive against peers.",
        },
        earnings={
            "available": True,
            "next_date": "2026-04-28",
            "days_until": 57,
            "is_imminent": False,
            "eps_estimate": 1.55,
            "beat_rate": 0.75,
            "reports_assessed": 4,
            "recent_surprises": [
                {
                    "date": "2026-01-30",
                    "eps_actual": 2.4,
                    "eps_estimated": 2.35,
                    "surprise_pct": 0.021,
                },
            ],
        },
    )


class TestSchemaMatchesProducer:
    def test_a_complete_payload_validates(self, built_payload):
        ChartData.model_validate(built_payload)

    def test_no_field_is_dropped(self, built_payload):
        """
        The failure this guards against: a field named wrongly in the schema is
        silently discarded on serialization, and the chart renders empty.
        """
        result = ChartData.model_validate(built_payload).model_dump()
        _assert_preserved(built_payload, result)


class TestSchemaToleratesThinData:
    """
    The pipeline already copes with partial provider data. Declaring a shape
    must not turn a thin report into a failed analysis.
    """

    def test_a_minimal_payload_validates(self):
        orchestrator = Orchestrator("XYZ")
        payload = orchestrator._build_chart_data(
            raw_data={},
            metrics={},
            technical={},
            risk={},
            sentiment={},
            valuation={},
            assessment={},
            peers={},
            earnings={},
        )
        ChartData.model_validate(payload)

    def test_an_out_of_plan_earnings_section_validates(self):
        """EarningsAgent returns just {available, note} when data is missing."""
        ChartData.model_validate(
            {"ticker": "XYZ", "earnings": {"available": False, "note": "No data."}}
        )

    def test_unknown_extra_keys_do_not_raise(self):
        """A new field added upstream must not break existing deployments."""
        ChartData.model_validate({"ticker": "XYZ", "something_new": 1})


@pytest.mark.parametrize(
    "section", ["bollinger_bands", "volume_profile", "momentum", "support_resistance", "macd"]
)
def test_every_technical_value_reaches_the_page(built_payload, section):
    """With enough history nothing should be empty; all of four sections were."""
    values = ChartData.model_validate(built_payload).model_dump()[section]
    assert values
    assert all(value is not None for value in values.values()), values


def test_revenue_segments_are_the_latest_years_and_nothing_else(built_payload):
    """The year itself was charted as 100% of the revenue."""
    assert built_payload["revenue_segments"] == {
        "product": [
            {"name": "iPhone", "value": 200_000.0},
            {"name": "Mac", "value": 40_000.0},
        ],
        "geographic": [{"name": "Americas", "value": 150_000.0}],
    }


@pytest.mark.parametrize(
    "rows",
    [
        None,
        [],
        {},
        ["x"],
        [{"fiscalYear": 2026}],
        [{"fiscalYear": 2026, "data": None}],
        [{"fiscalYear": 2026, "data": {"iPhone": None, "Mac": "n/a"}}],
    ],
)
def test_without_usable_segments_there_is_no_chart(rows):
    """No chart is better than a wrong one."""
    built = Orchestrator._build_revenue_segments(
        {"revenue_segments": {"product": rows, "geographic": rows}}
    )
    assert built == {"product": [], "geographic": []}
