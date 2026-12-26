"""
Everything the app stores about one user, as a JSON file.

Every table that belongs to a user, and every column in it, is listed below as
included or left out. A test fails if one is missing, so that new data cannot
be forgotten. It is the most private file the app makes: every query here must
be limited to one user, and nothing in it may be logged.
"""

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import IO, Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.alert import Alert
from ..models.analysis_job import AnalysisJob
from ..models.analysis_snapshot import AnalysisSnapshot
from ..models.entered_price import EnteredPrice
from ..models.holding import Holding
from ..models.report import Report
from ..models.sign_in_session import SignInSession
from ..models.stripe_checkout import StripeCheckout
from ..models.stripe_event import StripeEvent
from ..models.stripe_subscription import StripeSubscription
from ..models.user import User
from ..models.watchlist import WatchlistItem

# Rows are read and written a few at a time, because the API has little memory
# and some users have many long reports.
ROWS_AT_A_TIME = 20

_DATES = ("created_at", "updated_at")


@dataclass(frozen=True)
class Section:
    name: str
    model: Any
    included: tuple[str, ...]
    # Our own row numbers, and who the rows belong to, which the file says once.
    left_out: tuple[str, ...] = ("id", "user_id")


ACCOUNT = Section(
    "account",
    User,
    ("email", "is_verified", "subscription_status", "subscription_period_end", *_DATES),
    # Secrets, and Stripe's ids.
    (
        "id",
        "account_key",
        "hashed_password",
        "token_version",
        "stripe_customer_id",
        "stripe_subscription_id",
    ),  # fmt: skip
)

# `id` and `job_id` are kept where they connect a report or a snapshot to its
# analysis.
SECTIONS = (
    Section(
        "holdings",
        Holding,
        ("ticker", "quantity", "cost_per_share", "opened_on", "notes", "price", "priced_on", *_DATES),
    ),
    Section(
        "entered_prices",
        EnteredPrice,
        ("ticker", "price", "priced_on", "business", "price_rating", "call", "year_end", *_DATES),
    ),
    Section(
        "watchlist",
        WatchlistItem,
        # The targets are no longer used (#128), but some may still be saved.
        ("ticker", "notes", "target_price", "target_direction", *_DATES),
    ),
    Section(
        "alerts", Alert, ("ticker", "kind", "message", "triggered_value", "read_at", *_DATES)
    ),
    Section(
        "analyses",
        AnalysisJob,
        ("id", "ticker", "status", "error_message", "step_log", *_DATES),
        # How the queue keeps track of the work.
        ("user_id", "attempts", "locked_at", "locked_by"),
    ),
    Section("reports", Report, ("job_id", "content", "chart_data", *_DATES), ("id",)),
    Section(
        "snapshots",
        AnalysisSnapshot,
        (
            "job_id", "ticker", "recommendation", "composite_score", "confidence", "price",
            "dcf_value", "risk_rating", *_DATES,
        ),
    ),
    Section(
        "subscriptions",
        StripeSubscription,
        ("status", "started_at", "period_end", *_DATES),
        ("id", "user_id", "stripe_id", "customer_id"),
    ),
    Section(
        "subscription_events",
        StripeEvent,
        ("type", "sent_at", "result", "processed_at", *_DATES),
        ("id", "user_id", "event_id", "customer_id", "subscription_id"),
    ),
)  # fmt: skip

# Tables that belong to a user, with nothing in the file.
LEFT_OUT = (
    SignInSession,  # what its tokens are checked against
    StripeCheckout,  # only references to Stripe's pages
)


def _rows(section: Section, user_id: int):
    model = section.model
    query = select(*(getattr(model, name) for name in section.included))
    if model is Report:  # the only one without a user of its own
        query = query.join(AnalysisJob, AnalysisJob.id == Report.job_id).where(
            AnalysisJob.user_id == user_id
        )
    else:
        query = query.where(model.user_id == user_id)
    return query.order_by(model.id)


def _plain(value: Any) -> Any:
    """What JSON can hold. It has no NaN or infinity, so those become null."""
    if isinstance(value, datetime):
        # SQLite gives times back without their time zone, which is UTC.
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _chart_data(stored: Optional[str]) -> Any:
    """The data itself, not a string of JSON inside the JSON."""
    if stored is None:
        return None
    try:
        # It also accepts NaN, infinity and numbers too large for a float.
        return json.loads(
            stored, parse_constant=lambda _: None, parse_float=lambda n: _plain(float(n))
        )
    except ValueError:
        return stored


def _entry(section: Section, row: Any) -> str:
    entry = {name: _plain(value) for name, value in zip(section.included, row)}
    if section.model is Report:
        entry["chart_data"] = _chart_data(entry["chart_data"])
    return json.dumps(entry, ensure_ascii=False, allow_nan=False)


def write(db: Session, user_id: int, file: IO[bytes]) -> None:
    """Write everything stored about a user to `file`, as JSON."""

    def put(text: str) -> None:
        file.write(text.encode("utf-8"))

    account = db.execute(
        select(*(getattr(User, name) for name in ACCOUNT.included)).where(User.id == user_id)
    ).one()
    now = _plain(datetime.now(timezone.utc))
    put(f'{{\n"exported_at": {json.dumps(now)},\n"account": {_entry(ACCOUNT, account)}')
    for section in SECTIONS:
        put(f',\n"{section.name}": [')
        rows = db.execute(_rows(section, user_id), execution_options={"yield_per": ROWS_AT_A_TIME})
        for i, row in enumerate(rows):
            put((",\n" if i else "\n") + _entry(section, row))
        put("]")
    put("\n}\n")
