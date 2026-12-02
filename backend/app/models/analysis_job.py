from typing import Any, Optional

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from ..db.base_class import Base, TimestampMixin

# Statuses a job can still move on from; anything else is terminal.
IN_PROGRESS_STATUSES = ("pending", "gathering_data", "analyzing", "generating_report")

# Waiting to be picked up by a worker. Separated from the statuses above because
# a pending job needs no rescue when a worker dies — it was never claimed.
QUEUED_STATUS = "pending"

# Claimed and being worked on. A job in one of these holds a lease; if its
# worker dies the lease expires and another worker takes it over.
RUNNING_STATUSES = ("gathering_data", "analyzing", "generating_report")

# What an analysis really does, in order. Each is a person in the office (#147).
# "report" is putting the report together and saving it.
STEPS = ("filings", "business", "value", "figures", "report")


class AnalysisJob(Base, TimestampMixin):
    __tablename__ = "analysisjobs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    ticker = Column(String, index=True, nullable=False)
    status = Column(String, default="pending", nullable=False)
    # Why a job failed, in language the user can act on.
    error_message = Column(Text, nullable=True)

    # ── Queue bookkeeping ─────────────────────────────────────
    #
    # The job table doubles as the work queue. A worker claims a row, holds a
    # lease on it by refreshing `locked_at`, and releases it on success or
    # failure. A lease that stops being refreshed — because the worker was
    # killed mid-deploy — expires, and the job is picked up again rather than
    # being abandoned.
    attempts = Column(Integer, default=0, nullable=False, server_default="0")
    locked_at = Column(DateTime(timezone=True), nullable=True, index=True)
    locked_by = Column(String, nullable=True)

    # The steps of one try, and which try it was (`services/analysis_steps.py`).
    # Empty for older jobs, and for a copied report, because no work was done.
    step_log = Column(JSON(none_as_null=True), nullable=True)

    owner = relationship("User", back_populates="analysis_jobs")
    report = relationship(
        "Report",
        back_populates="job",
        uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def report_id(self) -> Optional[int]:
        """Return the linked report's ID, if any."""
        return self.report.id if self.report else None

    @property
    def report_is_older(self) -> Optional[bool]:
        """Whether its report is an older one, with a price and a call. None without one."""
        if self.report is None:
            return None
        from ..crud.crud_report import is_sec_report

        return not is_sec_report(self.report)

    @property
    def steps(self) -> list[dict[str, Any]]:
        """
        What the newest try has done so far, and nothing from an earlier one.

        None while the job waits, because nobody is working on it.
        """
        log = self.step_log or {}
        if self.status == QUEUED_STATUS or log.get("attempt") != self.attempts:
            return []
        steps = []
        for step in log["steps"]:
            # A newer version could have added one, before a rollback to this.
            if step["name"] not in STEPS:
                continue
            # A worker that dies cannot say so. Once the job has failed, nobody
            # is still working on its last step.
            if step["failed"] or (step["ended_at"] is None and self.status == "failed"):
                state = "failed"
            else:
                state = "working" if step["ended_at"] is None else "done"
            steps.append({**step, "state": state})
        return steps

    @property
    def progress(self) -> str:
        """Changes whenever a try or one of its steps starts or ends."""
        events = sum(1 if step["ended_at"] is None else 2 for step in self.steps)
        return f"{self.attempts}.{events}"

    def __repr__(self) -> str:
        return f"<AnalysisJob(id={self.id}, ticker={self.ticker}, status={self.status})>"
