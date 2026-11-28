"""
Who may spend what is left of the shared provider quota.

Part of the daily quota is kept for premium accounts. Once everyone has used
the rest, anything done for a free account, and the background alert sweep, is
answered from the cache or not at all. An analysis is admitted before it starts
(`services/provider_budget.py`) and never limited after that: one stopped
halfway has spent its requests and produced nothing.

This is checked at the moment a request would be sent, so cached data keeps
working. It reads a total held in memory, refreshed every few seconds by the
`UsageFlusher`, plus what this process has counted since, so it needs no
database.
"""

from contextvars import ContextVar

from .config import settings
from .usage import USAGE, UsageCounter

# Set for the rest of a request made by a premium account (see
# `api.deps.note_premium`). False by default, so code that nobody has thought
# about is limited and cannot eat into the reserve.
PREMIUM: ContextVar[bool] = ContextVar("premium_request", default=False)

EXHAUSTED_MESSAGE = (
    "Today's shared market data allowance for free accounts has been used up. "
    "Recently loaded data still works. Please try again later."
)


class BudgetExhausted(Exception):
    """A provider request was not sent, to protect the premium reserve."""

    def __init__(self) -> None:
        super().__init__(EXHAUSTED_MESSAGE)


def free_share() -> int:
    """How much of the daily quota is not kept for premium accounts."""
    return max(0, settings.PROVIDER_DAILY_QUOTA - settings.PROVIDER_PREMIUM_RESERVE)


class Budget:
    """What has been spent, as far as this process knows."""

    def __init__(self, counter: UsageCounter = USAGE) -> None:
        self._counter = counter
        self._stored = 0

    def refresh(self, stored: int) -> None:
        """Take the latest total across all processes from the database."""
        self._stored = stored

    def used(self) -> int:
        return self._stored + self._counter.pending("fmp")

    def check(self) -> None:
        """Raise unless one more request may be sent in this context."""
        if settings.PROVIDER_DAILY_QUOTA <= 0 or PREMIUM.get():
            return
        if self.used() >= free_share():
            raise BudgetExhausted()


BUDGET = Budget()
