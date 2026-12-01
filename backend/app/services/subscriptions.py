"""
Keeping each account's subscription the same as Stripe's.

Stripe can send an event late, twice, or in the wrong order. So an event only
says which subscription to look at. What is saved is what Stripe says about it
now, and the order of the events does not matter.
"""

from datetime import datetime, timezone
from typing import Any, Optional

import stripe
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.config import logger
from ..models.stripe_event import StripeEvent
from ..models.user import User

# Stripe's library waits 80 seconds by default. An account is locked for as
# long as this takes, and Stripe sends the event again after an error.
stripe.default_http_client = stripe.RequestsClient(timeout=10)
stripe.max_network_retries = 0

CHECKOUT = "checkout.session.completed"
HANDLED = frozenset(
    {
        CHECKOUT,
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
        "customer.subscription.paused",
        "customer.subscription.resumed",
        "invoice.paid",
        "invoice.payment_succeeded",
        "invoice.payment_failed",
    }
)

# Best first. Only "active", as it is saved, gives premium.
_RANKS = (
    ("active", "trialing"),
    ("past_due",),
    ("unpaid", "paused", "incomplete"),
    ("canceled", "incomplete_expired"),
)
# The app's own words for some of Stripe's.
_SAVED_AS = {"trialing": "active", "canceled": "cancelled", "incomplete_expired": "cancelled"}

# One that can still take money, or start to again.
UNFINISHED = frozenset({"active", "past_due", "unpaid", "paused", "incomplete"})


def describe(error: stripe.StripeError) -> str:
    """For the log. Stripe's message can hold an email address."""
    return f"{type(error).__name__}, code={error.code}, request={error.request_id}"


def has_unfinished_subscription(user: User) -> bool:
    # The id too: an account can be premium by its address, with nothing to pay.
    return bool(user.stripe_subscription_id) and user.subscription_status in UNFINISHED


def _id(value: Any) -> Optional[str]:
    """Stripe sends either an id, or the whole object."""
    return value.get("id") if isinstance(value, dict) else value


def _time(value: Optional[int]) -> Optional[datetime]:
    return datetime.fromtimestamp(value, timezone.utc) if value else None


def subscription_in(event_type: str, thing: dict) -> Optional[str]:
    """Which subscription an event is about, if it is about one."""
    if event_type.startswith("customer.subscription."):
        return thing.get("id")
    if thing.get("subscription"):
        return _id(thing["subscription"])
    # Where newer versions of Stripe's API put it on an invoice. The version of
    # an event is chosen in Stripe's dashboard, not by the library used here.
    details = (thing.get("parent") or {}).get("subscription_details") or {}
    return _id(details.get("subscription"))


def _rank(subscription: dict) -> tuple[int, int]:
    """Higher is better, then newer. A status nobody knows gives nothing."""
    for place, statuses in enumerate(_RANKS):
        if subscription["status"] in statuses:
            return len(_RANKS) - place, subscription.get("created") or 0
    return 0, subscription.get("created") or 0


def _period_end(subscription: dict) -> Optional[datetime]:
    end = subscription.get("current_period_end")
    if not end:  # in newer versions of Stripe's API, it is on each item
        items = (subscription.get("items") or {}).get("data") or [{}]
        end = items[0].get("current_period_end")
    return _time(end)


def _record(db: Session, event: dict, customer: Optional[str], subscription: Optional[str]):
    """The event's row, or None if it has already been dealt with."""
    db.add(
        StripeEvent(
            event_id=event["id"],
            type=event["type"],
            sent_at=_time(event["created"]),
            customer_id=customer,
            subscription_id=subscription,
        )
    )
    try:
        db.commit()
    except IntegrityError:  # it has been here before
        db.rollback()
    row = db.query(StripeEvent).filter(StripeEvent.event_id == event["id"]).one()
    return None if row.processed_at else row


def _find_user(db: Session, event: dict, customer: str) -> Optional[User]:
    linked = db.query(User).filter(User.stripe_customer_id == customer).first()
    if event["type"] != CHECKOUT:
        return linked

    reference = event["data"]["object"].get("client_reference_id")
    try:
        user = db.get(User, int(reference))
    except (TypeError, ValueError):
        user = None
    if user is None:
        logger.error("Stripe event %s has no account we know", event["id"])
    elif linked is not None and linked.id != user.id:
        # A customer belongs to one account. Trying again would change nothing.
        logger.error(
            "Stripe event %s is for user %d, but its customer belongs to user %d",
            event["id"], user.id, linked.id,
        )  # fmt: skip
        return None
    return user


def _update(db: Session, user_id: int, subscription_id: str) -> str:
    """
    Save what Stripe says now. Returns the status that was saved.

    The account is locked before Stripe is asked, so an answer can never be
    saved after a newer one. The lock must allow rows that point to the
    account (`key_share`), or it would hold up that user's analyses.
    """
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .populate_existing()
        .with_for_update(key_share=True)
        .one()
    )
    found = [stripe.Subscription.retrieve(subscription_id)]
    current = user.stripe_subscription_id
    if current and current != subscription_id:
        try:
            found.append(stripe.Subscription.retrieve(current))
        except stripe.InvalidRequestError as e:
            if e.code != "resource_missing":
                raise
            # Such as one made with test keys, before the live ones.
            logger.warning("Stripe no longer has the subscription user %d had", user_id)

    live = [s for s in found if _SAVED_AS.get(s["status"], s["status"]) in UNFINISHED]
    if len(live) > 1:
        logger.error("User %d has two subscriptions that have not ended", user_id)

    best = max(found, key=_rank)
    user.stripe_customer_id = _id(best["customer"])
    user.stripe_subscription_id = best["id"]
    user.subscription_status = _SAVED_AS.get(best["status"], best["status"])
    user.subscription_period_end = _period_end(best)
    return user.subscription_status


def handle_event(db: Session, event: dict) -> str:
    """
    Deal with a signed event. Returns "success", "ignored" or "duplicate".

    Anything raised leaves it unfinished, so Stripe's next try can still work.
    This asks Stripe over the network, so never call it on the event loop.
    """
    event_type, thing = event["type"], event["data"]["object"]
    if event_type not in HANDLED:
        return "ignored"

    customer = _id(thing.get("customer"))
    subscription_id = subscription_in(event_type, thing)
    row = _record(db, event, customer, subscription_id)
    if row is None:
        return "duplicate"

    # One without a subscription is about another kind of payment.
    user = _find_user(db, event, customer) if customer and subscription_id else None
    if user is None:
        row.result = "ignored"
    else:
        row_id, user_id = row.id, user.id
        result = _update(db, user_id, subscription_id)
        row = db.get(StripeEvent, row_id)
        row.user_id, row.result = user_id, result
    row.processed_at = datetime.now(timezone.utc)
    result = row.result
    db.commit()  # the subscription and the event together, which ends the lock
    logger.info("Stripe event %s (%s): %s", event["id"], event_type, result)
    return "ignored" if result == "ignored" else "success"
