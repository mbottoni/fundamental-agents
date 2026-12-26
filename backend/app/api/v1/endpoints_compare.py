"""
Stock Comparison Endpoint
=========================
Fetches key financial data for two tickers from FMP and returns
a structured side-by-side comparison without running the full analysis pipeline.
"""

import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app import models
from app.api.deps import get_current_user
from app.core.market_data import (
    PLAN_RESTRICTED,
    TTL_PROFILE,
    TTL_QUOTE,
    fmp_get,
    not_in_plan,
)

logger = logging.getLogger("stock_analyzer.api.compare")
router = APIRouter()


def _fmp(endpoint: str, params: dict, ttl: float = TTL_PROFILE) -> Any:
    return fmp_get(endpoint, params, ttl=ttl)


def _safe(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        return round(float(v), 4)
    except (TypeError, ValueError):
        return None


def _get_stock_data(ticker: str) -> dict:
    """Fetch profile, key metrics, ratios, and quote for one ticker."""
    # First, because a ticker outside the plan is refused here, while its
    # profile is still served: the table would have a name and nothing else.
    ratios_raw = _fmp("ratios", {"symbol": ticker, "limit": "1"})
    if ratios_raw is PLAN_RESTRICTED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_in_plan(ticker))

    profile_raw = _fmp("profile", {"symbol": ticker})
    profile = profile_raw[0] if isinstance(profile_raw, list) and profile_raw else {}

    ratios = ratios_raw[0] if isinstance(ratios_raw, list) and ratios_raw else {}

    metrics_raw = _fmp("key-metrics", {"symbol": ticker, "limit": "1"})
    metrics = metrics_raw[0] if isinstance(metrics_raw, list) and metrics_raw else {}

    quote_raw = _fmp("quote", {"symbol": ticker}, ttl=TTL_QUOTE)
    quote = quote_raw[0] if isinstance(quote_raw, list) and quote_raw else {}

    growth_raw = _fmp("financial-growth", {"symbol": ticker, "limit": "1"})
    growth = growth_raw[0] if isinstance(growth_raw, list) and growth_raw else {}

    return {
        "ticker": ticker,
        "name": profile.get("companyName", ticker),
        "sector": profile.get("sector", "N/A"),
        "industry": profile.get("industry", "N/A"),
        "description": profile.get("description", "")[:300],
        "price": _safe(quote.get("price")),
        "market_cap": _safe(profile.get("mktCap") or profile.get("marketCap")),
        "change_pct": _safe(quote.get("changePercentage")),
        # Valuation
        "pe_ratio": _safe(ratios.get("priceToEarningsRatio")),
        "pb_ratio": _safe(ratios.get("priceToBookRatio")),
        "ps_ratio": _safe(ratios.get("priceToSalesRatio")),
        "ev_ebitda": _safe(metrics.get("evToEBITDA")),
        "peg_ratio": _safe(ratios.get("priceToEarningsGrowthRatio")),
        # Profitability
        "gross_margin": _safe(ratios.get("grossProfitMargin")),
        "operating_margin": _safe(ratios.get("operatingProfitMargin")),
        "net_margin": _safe(ratios.get("netProfitMargin")),
        "roe": _safe(metrics.get("returnOnEquity")),
        "roa": _safe(metrics.get("returnOnAssets")),
        "roic": _safe(metrics.get("returnOnInvestedCapital")),
        # Growth
        "revenue_growth": _safe(growth.get("revenueGrowth")),
        "net_income_growth": _safe(growth.get("netIncomeGrowth")),
        "eps_growth": _safe(growth.get("epsgrowth") or growth.get("epsGrowth")),
        # Financial Health
        "current_ratio": _safe(ratios.get("currentRatio")),
        "debt_equity": _safe(ratios.get("debtToEquityRatio")),
        # The provider reports 0 when there is no separate interest expense
        # (Apple's). That is "not available", not "cannot cover its interest".
        "interest_coverage": _safe(ratios.get("interestCoverageRatio") or None),
        # Dividends
        "dividend_yield": _safe(ratios.get("dividendYield")),
        "payout_ratio": _safe(ratios.get("dividendPayoutRatio")),
        # Other
        "beta": _safe(profile.get("beta")),
        "avg_volume": _safe(profile.get("averageVolume")),
    }


@router.get("/")
def compare_stocks(
    ticker1: str = Query(..., description="First ticker symbol"),
    ticker2: str = Query(..., description="Second ticker symbol"),
    current_user: models.User = Depends(get_current_user),
):
    """Compare two stocks side-by-side across valuation, profitability, growth, and health."""
    t1 = ticker1.strip().upper()
    t2 = ticker2.strip().upper()

    if t1 == t2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Please provide two different tickers."
        )

    data1 = _get_stock_data(t1)
    data2 = _get_stock_data(t2)

    if not data1.get("price") and not data2.get("price"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Could not fetch data for either ticker."
        )

    return {"stock1": data1, "stock2": data2}
