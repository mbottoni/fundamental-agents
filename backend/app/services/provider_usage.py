"""
Stored provider usage: what has been spent of the shared daily quota.

Each process counts its own requests in memory (`core/usage.py`) and a
`UsageFlusher` adds them to the database every few seconds, so the total covers
the API and the worker together. A process that is killed outright loses what
it had not yet stored; one that stops normally stores it on the way out.
"""

import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import func
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from ..core.budget import BUDGET
from ..core.config import logger, settings
from ..core.usage import FIELDS, USAGE, Counts, UsageCounter
from ..models.provider_usage import ProviderUsage

FMP = "fmp"
WINDOW = timedelta(hours=24)
# Long enough to compare this week with last, short enough to stay tiny.
RETENTION = timedelta(days=30)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def store(db: Session, counts: Counts, now: Optional[datetime] = None) -> None:
    """
    Add counts to this hour's rows.

    One upsert per endpoint that increments in the database: two processes
    reading a total, adding to it and writing it back would lose one of the two.
    """
    now = now or _now()
    dialect = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
    # A fixed order, so two processes cannot each hold a row the other wants.
    for (provider, endpoint), row in sorted(counts.items()):
        insert = dialect.insert(ProviderUsage).values(
            hour=_hour(now), provider=provider, endpoint=endpoint, **row
        )
        db.execute(
            insert.on_conflict_do_update(
                index_elements=["hour", "provider", "endpoint"],
                set_={
                    field: getattr(ProviderUsage, field) + insert.excluded[field]
                    for field in FIELDS
                },
            )
        )
    db.query(ProviderUsage).filter(ProviderUsage.hour < now - RETENTION).delete(
        synchronize_session=False
    )
    db.commit()


def _window_start(now: datetime) -> datetime:
    # Whole hours only, rounded outwards: the total covers between 24 and 25
    # hours, so it can overstate what was spent and never understate it.
    return _hour(now - WINDOW)


def requests_in_window(db: Session, provider: str = FMP, now: Optional[datetime] = None) -> int:
    """Requests sent to a provider over the last 24 hours, by every process."""
    total = (
        db.query(func.sum(ProviderUsage.requests))
        .filter(
            ProviderUsage.provider == provider,
            ProviderUsage.hour >= _window_start(now or _now()),
        )
        .scalar()
    )
    return int(total or 0)


def by_endpoint(db: Session, now: Optional[datetime] = None) -> list[dict[str, Any]]:
    """The last 24 hours by provider and endpoint, most requests first."""
    rows = (
        db.query(
            ProviderUsage.provider,
            ProviderUsage.endpoint,
            *(func.sum(getattr(ProviderUsage, field)).label(field) for field in FIELDS),
        )
        .filter(ProviderUsage.hour >= _window_start(now or _now()))
        .group_by(ProviderUsage.provider, ProviderUsage.endpoint)
        .all()
    )
    result = [
        {
            "provider": row.provider,
            "endpoint": row.endpoint,
            **{field: int(getattr(row, field) or 0) for field in FIELDS},
        }
        for row in rows
    ]
    return sorted(result, key=lambda r: (-r["requests"], r["provider"], r["endpoint"]))


class UsageFlusher:
    """Stores this process's counts every few seconds, on its own thread."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        counter: UsageCounter = USAGE,
        interval: Optional[float] = None,
    ) -> None:
        self._session_factory = session_factory
        self._counter = counter
        self._interval = interval if interval is not None else settings.PROVIDER_USAGE_FLUSH_SECONDS
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._warned = False

    def flush(self) -> None:
        """Store what has been counted. Never raises; on failure, keeps it."""
        counts = self._counter.drain()
        if counts:
            try:
                db = self._session_factory()
                try:
                    store(db, counts)
                finally:
                    db.close()
            except Exception as e:  # noqa: BLE001 - counting must not break the app
                self._counter.restore(counts)
                logger.warning("Could not store provider usage, will retry: %s", e)
                return
        # Even with nothing to store: the other process may have spent some.
        self._refresh_total()

    def _refresh_total(self) -> None:
        """
        Tell the budget the latest total, and warn once when it passes the
        threshold (again only after it has dropped below).
        """
        try:
            db = self._session_factory()
            try:
                used = requests_in_window(db)
            finally:
                db.close()
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not read provider usage: %s", e)
            return
        BUDGET.refresh(used)

        quota = settings.PROVIDER_DAILY_QUOTA
        over = quota > 0 and used * 100 >= quota * settings.PROVIDER_USAGE_WARN_PERCENT
        if over and not self._warned:
            logger.warning(
                "Provider quota: %d of %d daily requests used in the last 24 hours. "
                "See `python -m app.manage usage`.",
                used,
                quota,
            )
        self._warned = over

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self.flush()

    def start(self) -> None:
        # At once, not after the first interval: a process that has just
        # restarted would otherwise think nothing has been spent.
        self.flush()
        self._thread = threading.Thread(target=self._run, name="usage-flusher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the thread and store whatever is left."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.flush()
