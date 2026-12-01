"""
The real steps of an analysis, saved as they happen.

The page shows these as people at work, so nothing here may be made up. Each
list belongs to one try of a job. It holds names and times and nothing else:
no price, no call, and no message from outside.
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from ..models.analysis_job import STEPS, AnalysisJob


class StepLog:
    """Saves the steps of one try. The order is the order they really ran in."""

    def __init__(self, db: Session, job_id: int, attempt: int) -> None:
        self._db = db
        self._job_id = job_id
        self._attempt = attempt
        self._steps: list[dict[str, Any]] = []

    def begin(self, name: str) -> None:
        """A step starts, which means that the one before it has ended."""
        if name not in STEPS:
            raise ValueError(f"There is no step called {name}.")
        now = datetime.now(timezone.utc).isoformat()
        self._end(now)
        self._steps.append({"name": name, "started_at": now, "ended_at": None, "failed": False})
        self._save()

    def finish(self, failed: bool = False) -> None:
        """Nothing more will start. If the try failed, it was in the last step."""
        if not self._steps:
            return
        self._end(datetime.now(timezone.utc).isoformat())
        self._steps[-1]["failed"] = failed
        self._save()

    def _end(self, now: str) -> None:
        if self._steps and self._steps[-1]["ended_at"] is None:
            self._steps[-1]["ended_at"] = now

    def _save(self) -> None:
        # Only while this is still the job's newest try. A slow worker can lose
        # its job to another, and must not write over that one's steps.
        self._db.execute(
            update(AnalysisJob)
            .where(AnalysisJob.id == self._job_id, AnalysisJob.attempts == self._attempt)
            .values(step_log={"attempt": self._attempt, "steps": self._steps})
            .execution_options(synchronize_session=False)
        )
        self._db.commit()
