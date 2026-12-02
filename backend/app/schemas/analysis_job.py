import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class AnalysisJobBase(BaseModel):
    ticker: str

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        # Allows class shares and exchange suffixes (BRK.B, BF-B, RY.TO) as well
        # as the six-character symbols a letters-only rule rejected.
        v = v.strip().upper()
        if not re.match(r"^[A-Z0-9]{1,6}([.\-][A-Z0-9]{1,4})?$", v):
            raise ValueError(
                "Ticker must be 1 to 6 characters, optionally followed by a class or "
                "exchange suffix (e.g. AAPL, BRK.B, RY.TO)."
            )
        return v


class AnalysisJobCreate(AnalysisJobBase):
    pass


class AnalysisJob(AnalysisJobBase):
    id: int
    user_id: int
    status: str
    error_message: Optional[str] = None
    report_id: Optional[int] = None
    report_is_older: Optional[bool] = Field(
        None, description="Whether its report was made by the older code, with a price and a call."
    )
    created_at: datetime

    model_config = {"from_attributes": True}


class AnalysisStep(BaseModel):
    """Something an analysis really did, or is doing now."""

    name: Literal["filings", "business", "value", "figures", "report"]
    state: Literal["working", "done", "failed"]
    started_at: datetime
    ended_at: Optional[datetime] = Field(
        None, description="Empty while it runs, and when its worker stopped without saying so."
    )

    model_config = {"from_attributes": True}


class AnalysisJobProgress(AnalysisJob):
    """One job, with what its newest try has really done so far."""

    steps: list[AnalysisStep] = Field(
        description=(
            "In the order they ran. Empty while the job waits, for a report that was already "
            "on file, and for older jobs."
        )
    )
    progress: str = Field(description="Changes when a step does. Send it back as `seen`.")
    attempts: int = Field(
        description="Which try this is. More than 1 while it waits means an earlier try failed."
    )
