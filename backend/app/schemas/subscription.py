from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel


class SubscriptionView(BaseModel):
    # Stripe's word, or "unknown".
    status: str
    # Not the next payment: a cancelled one has it too. When a payment is late,
    # it can be the end of a period that has not been paid for.
    period_end: Optional[datetime] = None


class BillingPage(BaseModel):
    """One of Stripe's pages. Each Stripe customer has its own."""

    # What to send to open it. Ours, because Stripe's ids stay on the server.
    # Empty for the customer saved on the account.
    subscription: Optional[int] = None
    # The ones that have not ended. None, if it is only for past payments.
    subscriptions: list[SubscriptionView]


class AccountSubscription(BaseModel):
    plan: Literal["free", "premium"]
    # Premium because of PREMIUM_EMAILS, so it needs no payment.
    by_address: bool
    pages: list[BillingPage]


class PortalRequest(BaseModel):
    subscription: Optional[int] = None


class PortalSession(BaseModel):
    url: str
