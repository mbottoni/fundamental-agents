"""
Orchestrator
============
Makes a report from a company's SEC filings (`run_analysis`, `sec_report.py`).

**Analyses no longer use the agents below.** They made the older reports, and
are still here only until they are removed (#67):

  1. Data Gathering      → raw financial data, prices, profile, news
  2. Financial Metrics   → 30+ fundamental ratios & growth metrics
  3. Technical Analysis  → RSI, MACD, MAs, Bollinger, volume, momentum
  4. Risk Assessment     → volatility, Sharpe, Sortino, VaR, drawdown
  5. News Sentiment      → VADER compound scores on recent articles
  6. Valuation (DCF)     → intrinsic value per share
  7. Peer Comparison     → multiples against comparable companies and sector
  8. Recommendation      → weighted factor score → buy/hold/sell
  9. Synthesis Report    → comprehensive markdown report
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from .. import crud, models
from ..core import sec
from ..core.sec_statements import Statements
from ..core.tickers import normalise_ticker
from ..services.analysis_steps import StepLog
from . import sec_report
from .data_gathering_agent import NOT_IN_PLAN, PROVIDER_ERROR, DataGatheringAgent
from .earnings_agent import EarningsAgent
from .financial_metrics_agent import FinancialMetricsAgent
from .narrative_agent import NarrativeAgent
from .news_sentiment_agent import NewsSentimentAgent
from .peer_comparison_agent import PeerComparisonAgent
from .recommendation import RecommendationEngine
from .risk_assessment_agent import RiskAssessmentAgent
from .synthesis_reporting_agent import SynthesisReportingAgent
from .technical_analysis_agent import TechnicalAnalysisAgent
from .valuation_agent import ValuationAgent

logger = logging.getLogger("stock_analyzer.orchestrator")

# Max price points to send to the frontend for charts
CHART_PRICE_LIMIT = 120


class JobDeleted(Exception):
    """The job's account, and the job with it, was deleted."""


class DataUnavailableError(Exception):
    """
    Raised when the inputs an analysis needs could not be retrieved.

    `permanent` says another attempt cannot change the outcome: the ticker
    does not exist, publishes no statements, or is outside the data plan. The
    worker retries everything else.
    """

    def __init__(self, message: str, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


@dataclass(frozen=True)
class Failure:
    """
    Why a try failed, in words for the user, and whether another cannot help.
    Only the worker knows if there will be another.
    """

    message: str
    permanent: bool


class Orchestrator:
    """
    Coordinates the multi‑agent analysis pipeline.

    Pipeline stages update the job status in the database so the
    frontend can display real‑time progress.
    """

    def __init__(self, ticker: str) -> None:
        self.ticker = ticker.upper()
        self.data_agent = DataGatheringAgent()
        self.metrics_agent = FinancialMetricsAgent()
        self.technical_agent = TechnicalAnalysisAgent()
        self.risk_agent = RiskAssessmentAgent()
        self.sentiment_agent = NewsSentimentAgent()
        self.valuation_agent = ValuationAgent()
        self.peer_agent = PeerComparisonAgent()
        self.earnings_agent = EarningsAgent()
        self.narrative_agent = NarrativeAgent()
        self.recommendation_engine = RecommendationEngine()
        self.synthesis_agent = SynthesisReportingAgent()

    def _build_chart_data(
        self,
        raw_data: dict,
        metrics: dict,
        technical: dict,
        risk: dict,
        sentiment: dict,
        valuation: dict,
        assessment: dict,
        peers: dict,
        earnings: dict,
    ) -> dict[str, Any]:
        """
        Build a structured dict for the frontend charting components.
        Keeps only the data needed for visualizations (not the full raw dump).
        """
        prices = raw_data.get("prices", [])
        profile = raw_data.get("profile") or {}

        # Price history (newest first → reverse for chronological charts)
        price_series = [
            {
                "date": p["date"],
                "close": p["close"],
                "high": p.get("high"),
                "low": p.get("low"),
                "volume": p.get("volume"),
            }
            for p in prices[:CHART_PRICE_LIMIT]
            if p.get("date") and p.get("close")
        ]
        price_series.reverse()

        # Moving averages as overlay on the same chart
        ma = technical.get("moving_averages", {})

        # Bollinger bands
        bb = technical.get("bollinger_bands", {})

        # Build profitability bar chart data
        prof = metrics.get("groups", {}).get("profitability", {})
        profitability_bars = [
            {"name": "Gross Margin", "value": _pct(prof.get("gross_margin"))},
            {"name": "Op. Margin", "value": _pct(prof.get("operating_margin"))},
            {"name": "Net Margin", "value": _pct(prof.get("net_margin"))},
            {"name": "ROE", "value": _pct(prof.get("roe"))},
            {"name": "ROA", "value": _pct(prof.get("roa"))},
            {"name": "ROIC", "value": _pct(prof.get("roic"))},
        ]

        # Valuation comparison
        val = metrics.get("groups", {}).get("valuation", {})
        valuation_bars = [
            {"name": "P/E", "value": val.get("pe_ratio")},
            {"name": "P/B", "value": val.get("pb_ratio")},
            {"name": "P/S", "value": val.get("ps_ratio")},
            {"name": "EV/EBITDA", "value": val.get("ev_ebitda")},
            {"name": "PEG", "value": val.get("peg_ratio")},
        ]

        # Sentiment donut
        sentiment_donut = [
            {
                "name": "Positive",
                "value": sentiment.get("positive_articles_count", 0),
                "color": "#34d399",
            },
            {
                "name": "Neutral",
                "value": sentiment.get("neutral_articles_count", 0),
                "color": "#9ca3af",
            },
            {
                "name": "Negative",
                "value": sentiment.get("negative_articles_count", 0),
                "color": "#f87171",
            },
        ]

        # Growth bars
        growth = metrics.get("groups", {}).get("growth", {})
        growth_bars = [
            {"name": "Revenue", "value": _pct(growth.get("revenue_growth"))},
            {"name": "Net Income", "value": _pct(growth.get("net_income_growth"))},
            {"name": "EPS", "value": _pct(growth.get("eps_growth"))},
        ]

        return {
            "ticker": self.ticker,
            "company_name": profile.get("companyName", "Unknown"),
            "current_price": prices[0].get("close") if prices else None,
            "price_series": price_series,
            "moving_averages": {
                "sma_20": ma.get("sma_20"),
                "sma_50": ma.get("sma_50"),
                "sma_200": ma.get("sma_200"),
            },
            "bollinger_bands": bb,
            "rsi": technical.get("rsi"),
            "macd": technical.get("macd", {}),
            "atr": technical.get("atr"),
            "volume_profile": technical.get("volume_profile", {}),
            "momentum": technical.get("momentum", {}),
            "trend_signals": technical.get("trend_signals", []),
            "support_resistance": technical.get("support_resistance", {}),
            "profitability": profitability_bars,
            "valuation_multiples": valuation_bars,
            "sentiment": sentiment_donut,
            "sentiment_score": sentiment.get("average_sentiment_compound", 0),
            "growth": growth_bars,
            "risk": {
                "rating": risk.get("risk_rating", "unknown"),
                "annual_volatility": risk.get("annual_volatility"),
                "sharpe_ratio": risk.get("sharpe_ratio"),
                "sortino_ratio": risk.get("sortino_ratio"),
                "max_drawdown_pct": risk.get("max_drawdown_pct"),
                "beta": risk.get("beta"),
                "var_95": risk.get("var_historical_95"),
                "annualized_return": risk.get("annualized_return"),
                "window_start": risk.get("window_start"),
                "window_end": risk.get("window_end"),
            },
            "dcf": {
                "intrinsic_value": valuation.get("dcf_intrinsic_value_per_share"),
                "wacc": valuation.get("wacc"),
                "current_price": prices[0].get("close") if prices else None,
                "value_low": (valuation.get("sensitivity") or {}).get("low"),
                "value_high": (valuation.get("sensitivity") or {}).get("high"),
                "net_debt": valuation.get("net_debt"),
                "status": valuation.get("status"),
                "error": valuation.get("error"),
            },
            "liquidity": metrics.get("groups", {}).get("liquidity", {}),
            "leverage": metrics.get("groups", {}).get("leverage", {}),
            "revenue_segments": self._build_revenue_segments(raw_data),
            "dividend_history": self._build_dividend_history(raw_data),
            "peers": {
                "peer_count": peers.get("peer_count", 0),
                "companies": peers.get("peers", []),
                "comparisons": peers.get("comparisons", []),
                "sector": peers.get("sector", {}),
                "relative_valuation_score": peers.get("relative_valuation_score"),
                "summary": peers.get("summary"),
            },
            "earnings": earnings,
            "recommendation": {
                "call": assessment.get("recommendation"),
                "composite_score": assessment.get("composite_score"),
                "confidence": assessment.get("confidence"),
                "rationale": assessment.get("rationale"),
                "coverage": assessment.get("coverage"),
                "factors": assessment.get("factors", []),
            },
        }

    @staticmethod
    def _build_revenue_segments(raw_data: dict) -> dict:
        """The latest year's revenue by product and by region, for the charts."""
        segments = raw_data.get("revenue_segments") or {}
        return {
            kind: Orchestrator._latest_segments(segments.get(kind))
            for kind in ("product", "geographic")
        }

    @staticmethod
    def _latest_segments(rows: Any) -> list[dict[str, Any]]:
        """
        The segments of the newest row.

        Only from `data`, where the provider puts them. Beside it are facts
        about the row, and `fiscalYear` is a number: taking every number in the
        row charted the year 2026 as the whole of the company's revenue.
        """
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            return []
        data = rows[0].get("data")
        if not isinstance(data, dict):
            return []
        return [
            {"name": name, "value": float(value)}
            for name, value in data.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        ]

    @staticmethod
    def _build_dividend_history(raw_data: dict) -> list[dict]:
        """Extract dividend history for charts."""
        divs = raw_data.get("dividend_history", [])
        return [
            {"date": d.get("date", ""), "dividend": d.get("dividend", 0)}
            for d in divs
            if d.get("date") and d.get("dividend")
        ]

    def _require_gathered(self, raw_data: Optional[dict]) -> None:
        """Raise the right error for a ticker the data agent gave up on."""
        reason = (raw_data or {}).get("unavailable")

        if reason == NOT_IN_PLAN:
            raise DataUnavailableError(
                f"'{self.ticker}' is not covered by the current market data plan, so it "
                "cannot be analysed here. Trying again will not help.",
                permanent=True,
            )
        if reason == PROVIDER_ERROR:
            raise DataUnavailableError(
                f"The market data provider did not answer for '{self.ticker}'. This is "
                "usually temporary — please try again shortly."
            )
        if not raw_data or not raw_data.get("profile"):
            raise DataUnavailableError(
                f"No company profile was returned for '{self.ticker}'. Check that the "
                "ticker symbol is correct and listed on a supported exchange.",
                permanent=True,
            )
        if not (raw_data.get("financials") or {}).get("income_statement"):
            raise DataUnavailableError(
                f"No financial statements were returned for '{self.ticker}'. Funds, "
                "ETFs and some foreign listings do not publish the statements this "
                "analysis depends on.",
                permanent=True,
            )
        if not raw_data.get("prices"):
            raise DataUnavailableError(
                f"No price history was returned for '{self.ticker}', so the technical "
                "and risk analysis cannot run. This is usually a temporary data "
                "provider issue — please try again shortly."
            )

    def _statements(self) -> Statements:
        """The company's annual statements, or the right error without them."""
        try:
            statements = sec.client.statements(self.ticker)
        except sec.SecNotConfigured:
            raise DataUnavailableError(
                "Company filings are not set up on this site, so it cannot make reports.",
                permanent=True,
            ) from None
        except sec.SecUnavailable:
            # A failed request says nothing about the company.
            raise DataUnavailableError(
                "The SEC's filings could not be loaded just now. Please try again later."
            ) from None
        if statements is None:
            raise DataUnavailableError(
                f"No usable annual statements were found at the SEC for '{self.ticker}'. Check "
                "the ticker symbol. Funds, ETFs and companies that do not file annual reports "
                "with the SEC cannot be analysed here.",
                permanent=True,
            )
        return statements

    def run_analysis(self, db: Session, job: models.AnalysisJob) -> Optional[Failure]:
        """
        Make the report from SEC filings, and save it.

        It has no price and no call, because reports are copied between users.
        So no snapshot is written either: it would have neither, and alerts and
        history are about calls.

        Returns why this try failed, or None if it did not, or if the job was
        deleted. **It must not save the job as failed.** It may be tried again,
        and a page that saw that would stop following it.
        """
        # Kept, because the job can be deleted with its account at any time.
        job_id = job.id
        steps = StepLog(db, job_id, attempt=job.attempts)
        logger.info("Starting analysis for %s (job %d)", self.ticker, job_id)

        try:
            if crud.update_job_status(db, job_id=job_id, status="gathering_data") is None:
                raise JobDeleted()
            steps.begin("filings")
            statements = self._statements()

            if crud.update_job_status(db, job_id=job_id, status="analyzing") is None:
                raise JobDeleted()
            today = datetime.now(timezone.utc).date()
            # The ratings page's spelling, because the report links to it.
            made = sec_report.build(
                normalise_ticker(self.ticker), statements, today, begin=steps.begin
            )

            if crud.update_job_status(db, job_id=job_id, status="generating_report") is None:
                raise JobDeleted()
            report_id = crud.create_report(
                db,
                content=made.content,
                job_id=job_id,
                chart_data=made.chart_data,
            ).id
            # Before the status, so that a finished job has all its steps.
            steps.finish()
            crud.update_job_status(db, job_id=job_id, status="complete")

            logger.info(
                "Analysis complete for %s (job %d, report %d)",
                self.ticker,
                job_id,
                report_id,
            )

        except Exception as e:
            # A failed write has to be undone before anything else can be read.
            # The database refuses a report whose job has been deleted.
            db.rollback()
            if crud.get_analysis_job(db, job_id) is None:
                logger.info("Job %d was deleted with its account, so it was stopped", job_id)
                return None
            logger.error(
                "Analysis pipeline failed for %s (job %d): %s",
                self.ticker,
                job_id,
                e,
                exc_info=True,
            )
            steps.finish(failed=True)
            return Failure(
                self._failure_message(e),
                permanent=isinstance(e, DataUnavailableError) and e.permanent,
            )

        return None

    def _failure_message(self, error: Exception) -> str:
        """
        Translate an exception into something the user can act on.

        A bare "failed" leaves no way to tell a mistyped ticker from an expired
        API key or a provider outage.
        """
        if isinstance(error, DataUnavailableError):
            return str(error)
        if isinstance(error, ValueError):
            return str(error)
        return (
            f"The analysis of {self.ticker} could not be completed due to an unexpected "
            "error. Please try again; if it keeps failing, the data provider may be "
            "unavailable."
        )


def _pct(v: Any) -> float | None:
    """Convert decimal ratio to percentage for chart display."""
    if v is not None:
        try:
            return round(float(v) * 100, 2)
        except (TypeError, ValueError):
            pass
    return None
