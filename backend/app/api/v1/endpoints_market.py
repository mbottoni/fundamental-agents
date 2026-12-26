"""
Market Overview & Stock Lists Endpoints
========================================
Provides market-wide data:
  - Market movers (gainers / losers / most active)
  - Sector performance
  - Curated stock lists / themes
"""

import logging
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app import models
from app.api.deps import get_current_user
from app.core.budget import BUDGET
from app.core.market_data import TTL_PRICES, TTL_PROFILE, client, fmp_get

logger = logging.getLogger("stock_analyzer.api.market")
router = APIRouter()


def _fmp(endpoint: str, params: dict | None = None) -> Any:
    """
    Market-wide data is identical for every user, so it caches well.

    For an hour, because opening the market page costs four requests or more:
    at five minutes, one tab refreshed now and then could spend the day's quota.
    """
    return fmp_get(endpoint, params or {}, ttl=TTL_PRICES)


# ── Market Movers ─────────────────────────────────────────────


@router.get("/gainers")
def top_gainers(current_user: models.User = Depends(get_current_user)):
    data = _fmp("biggest-gainers")
    if not data:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Could not fetch gainers."
        )
    return data[:20] if isinstance(data, list) else data


@router.get("/losers")
def top_losers(current_user: models.User = Depends(get_current_user)):
    data = _fmp("biggest-losers")
    if not data:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Could not fetch losers."
        )
    return data[:20] if isinstance(data, list) else data


@router.get("/most-active")
def most_active(current_user: models.User = Depends(get_current_user)):
    data = _fmp("most-actives")
    if not data:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Could not fetch active stocks."
        )
    return data[:20] if isinstance(data, list) else data


# ── Sector Performance ────────────────────────────────────────

# Snapshots exist only for trading days; how many days back to look.
MAX_TRADING_DAY_LOOKBACK = 5


@router.get("/sector-performance")
def sector_performance(current_user: models.User = Depends(get_current_user)):
    """
    How each sector moved on the latest trading day, in percent.

    The provider gives one exchange per request, NASDAQ unless told otherwise.
    """
    day = date.today()
    for _ in range(MAX_TRADING_DAY_LOOKBACK):
        rows = _fmp("sector-performance-snapshot", {"date": day.isoformat()})
        if not isinstance(rows, list):
            break  # a failure or a refusal: earlier days would go the same way
        sectors = [
            {
                "sector": row["sector"],
                "changesPercentage": row["averageChange"],
                "date": row.get("date"),
                "exchange": row.get("exchange"),
            }
            for row in rows
            if row.get("sector") and row.get("averageChange") is not None
        ]
        if sectors:
            return sectors
        day -= timedelta(days=1)
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY, detail="Could not fetch sector performance."
    )


# ── Curated Stock Lists (Themes) ─────────────────────────────

STOCK_THEMES = {
    "magnificent-7": {
        "name": "Magnificent 7",
        "description": "The seven mega-cap tech companies driving market returns",
        "tickers": ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA"],
    },
    "dividend-aristocrats": {
        "name": "Dividend Aristocrats",
        "description": "Companies that have increased dividends for 25+ consecutive years",
        "tickers": ["JNJ", "PG", "KO", "PEP", "MMM", "ABT", "ABBV", "T", "XOM", "CVX"],
    },
    "ai-leaders": {
        "name": "AI & Machine Learning",
        "description": "Companies at the forefront of artificial intelligence",
        "tickers": ["NVDA", "MSFT", "GOOGL", "AMD", "PLTR", "CRM", "SNOW", "AI", "PATH", "DDOG"],
    },
    "clean-energy": {
        "name": "Clean Energy",
        "description": "Renewable energy and sustainable technology companies",
        "tickers": ["ENPH", "SEDG", "FSLR", "NEE", "BEP", "PLUG", "RUN", "NOVA", "CSIQ", "DQ"],
    },
    "healthcare-innovation": {
        "name": "Healthcare Innovation",
        "description": "Biotech and healthcare disruptors",
        "tickers": ["LLY", "NVO", "MRNA", "ISRG", "DXCM", "VEEV", "HIMS", "DOCS", "TDOC", "ALGN"],
    },
    "fintech": {
        "name": "Fintech Leaders",
        "description": "Financial technology companies reshaping finance",
        "tickers": ["SQ", "PYPL", "COIN", "SOFI", "AFRM", "HOOD", "NU", "MELI", "ADYEN", "FIS"],
    },
    "semiconductors": {
        "name": "Semiconductors",
        "description": "Chip makers powering the global economy",
        "tickers": ["NVDA", "AMD", "INTC", "TSM", "ASML", "AVGO", "QCOM", "MRVL", "MU", "LRCX"],
    },
    "value-stocks": {
        "name": "Value Stocks",
        "description": "Established companies trading at attractive valuations",
        "tickers": ["BRK.B", "JPM", "BAC", "WFC", "C", "UNH", "CVS", "GM", "F", "VALE"],
    },
}


@router.get("/lists")
def get_stock_lists(current_user: models.User = Depends(get_current_user)):
    """Return all available curated stock lists with metadata."""
    return [
        {"id": k, "name": v["name"], "description": v["description"], "count": len(v["tickers"])}
        for k, v in STOCK_THEMES.items()
    ]


@router.get("/lists/{list_id}")
def get_stock_list_detail(list_id: str, current_user: models.User = Depends(get_current_user)):
    """
    Return a curated stock list with a recent price for each ticker.

    From company profiles, so a price can be up to six hours old. `batch-quote`
    is not in the current plan, and neither are many single quotes (GOOGL,
    MNST), while profiles are answered for those too. They are also cached for
    longer, and shared with the analyses.
    """
    theme = STOCK_THEMES.get(list_id)
    if not theme:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"List '{list_id}' not found."
        )

    profiles = client.get_many(
        {
            t: (lambda symbol=t: fmp_get("profile", {"symbol": symbol}, ttl=TTL_PROFILE))
            for t in theme["tickers"]
        }
    )

    if not any(profiles.values()):
        BUDGET.check()  # if the shared allowance is why, say that

    stocks = []
    for t in theme["tickers"]:
        found = profiles.get(t)
        p = found[0] if isinstance(found, list) and found else {}
        stocks.append(
            {
                "ticker": t,
                "name": p.get("companyName") or t,
                "price": p.get("price"),
                "change": p.get("change"),
                "change_pct": p.get("changePercentage"),
                "market_cap": p.get("marketCap"),
                "volume": p.get("volume"),
            }
        )

    return {
        "id": list_id,
        "name": theme["name"],
        "description": theme["description"],
        "stocks": stocks,
    }
