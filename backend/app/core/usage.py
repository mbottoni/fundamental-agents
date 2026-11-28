"""
Counting provider requests, in memory.

The market-data client counts here and nowhere else, so it needs no database
and cannot be slowed or broken by one. `services/provider_usage.py` moves the
counts into the database every few seconds.
"""

import threading

FIELDS = ("requests", "throttled", "restricted", "errors", "cache_hits")

# (provider, endpoint) -> {field: count}
Counts = dict[tuple[str, str], dict[str, int]]


class UsageCounter:
    """A thread-safe set of counters that can be taken away and handed back."""

    def __init__(self) -> None:
        self._counts: Counts = {}
        self._lock = threading.Lock()

    def add(self, provider: str, endpoint: str, field: str, amount: int = 1) -> None:
        if field not in FIELDS:
            raise ValueError(f"Unknown usage field: {field}")
        with self._lock:
            row = self._counts.setdefault((provider, endpoint), dict.fromkeys(FIELDS, 0))
            row[field] += amount

    def drain(self) -> Counts:
        """Take everything counted so far, leaving the counter empty."""
        with self._lock:
            counts, self._counts = self._counts, {}
            return counts

    def pending(self, provider: str) -> int:
        """Requests to a provider counted here and not yet taken away."""
        with self._lock:
            return sum(
                row["requests"] for (name, _), row in self._counts.items() if name == provider
            )

    def restore(self, counts: Counts) -> None:
        """Hand back counts that could not be stored, to go with the next lot."""
        for (provider, endpoint), row in counts.items():
            for field, amount in row.items():
                if amount:
                    self.add(provider, endpoint, field, amount)


USAGE = UsageCounter()
