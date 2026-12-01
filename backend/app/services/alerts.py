"""
Watchlist Alert Evaluation
==========================
Turns a saved watchlist into something that does work between visits.

It tells a user when the two latest analyses of a company they watch disagree.
Only older analyses have a call to compare, because new ones hold none. Nothing
here needs a market price, so it must make no FMP request.

Evaluation is idempotent — running it twice in a row produces one alert, not
two — because it is driven both by a periodic task and by an explicit request.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..models.alert import KIND_RECOMMENDATION_CHANGE, Alert
from ..models.analysis_snapshot import AnalysisSnapshot
from ..models.watchlist import WatchlistItem

logger = logging.getLogger("stock_analyzer.services.alerts")

# No second alert of the same kind for the same ticker inside this window.
DEDUPE_HOURS = 24


def _alerted_since(db: Session, user_id: int, ticker: str, kind: str, since: datetime) -> bool:
    return (
        db.query(Alert)
        .filter(
            Alert.user_id == user_id,
            Alert.ticker == ticker,
            Alert.kind == kind,
            Alert.created_at >= since,
        )
        .first()
        is not None
    )


def _recently_alerted(db: Session, user_id: int, ticker: str, kind: str) -> bool:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=DEDUPE_HOURS)
    return _alerted_since(db, user_id, ticker, kind, cutoff)


def _check_recommendation_changes(db: Session, items: list[WatchlistItem]) -> list[Alert]:
    """
    Alert once when the two most recent analyses of a watched ticker disagree.

    They go on disagreeing until the ticker is analysed again, so an alert
    since the latest one means that this change has been told. The daily limit
    alone let it come back every day.
    """
    alerts: list[Alert] = []

    for item in items:
        snapshots = (
            db.query(AnalysisSnapshot)
            .filter(
                AnalysisSnapshot.user_id == item.user_id,
                AnalysisSnapshot.ticker == item.ticker,
            )
            .order_by(AnalysisSnapshot.created_at.desc())
            .limit(2)
            .all()
        )
        if len(snapshots) < 2:
            continue

        latest, previous = snapshots
        # Without both calls there is no change to describe.
        if not latest.recommendation or not previous.recommendation:
            continue
        if latest.recommendation == previous.recommendation:
            continue
        told = (db, item.user_id, item.ticker, KIND_RECOMMENDATION_CHANGE)
        if _recently_alerted(*told) or _alerted_since(*told, latest.created_at):
            continue

        alerts.append(
            Alert(
                user_id=item.user_id,
                ticker=item.ticker,
                kind=KIND_RECOMMENDATION_CHANGE,
                triggered_value=latest.composite_score,
                message=(
                    f"{item.ticker} moved from {previous.recommendation.upper()} to "
                    f"{latest.recommendation.upper()} in the latest analysis."
                ),
            )
        )

    return alerts


def evaluate_alerts(db: Session, user_id: Optional[int] = None) -> list[Alert]:
    """
    Evaluate every watchlist (or one user's) and persist any new alerts.

    Returns the alerts created by this run — an empty list when nothing has
    changed, which is the normal case.
    """
    query = db.query(WatchlistItem)
    if user_id is not None:
        query = query.filter(WatchlistItem.user_id == user_id)
    items = query.all()
    if not items:
        return []

    new_alerts = _check_recommendation_changes(db, items)

    if new_alerts:
        db.add_all(new_alerts)
        db.commit()
        for alert in new_alerts:
            db.refresh(alert)
        logger.info("Raised %d watchlist alert(s)", len(new_alerts))

    return new_alerts
