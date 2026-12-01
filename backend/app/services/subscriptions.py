"""
Keeping each account's subscription the same as Stripe's.

Stripe can send an event late, twice, or in the wrong order. So an event only
says which subscription to look at. What is saved is what Stripe says about it
now, and the order of the events does not matter.

An account can have several, with different customers. All are kept, and the
best one decides what the account gets, so one ending does not end the others.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import stripe
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.config import logger
from ..models.stripe_checkout import StripeCheckout
from ..models.stripe_event import StripeEvent
from ..models.stripe_subscription import StripeSubscription
from ..models.user import User
from ..schemas.subscription import BillingPage, SubscriptionView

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

# Ours, for one that Stripe no longer has, such as one made with test keys.
MISSING = "missing"
# These never start again, so there is no need to ask about them. Anything
# else, even a status nobody knows, may still take money.
ENDED = frozenset({"canceled", "incomplete_expired", MISSING})


def describe(error: stripe.StripeError) -> str:
    """For the log. Stripe's message can hold an email address."""
    return f"{type(error).__name__}, code={error.code}, request={error.request_id}"


def unfinished(db: Session, user: User) -> list[str]:
    """
    Stripe's id of each of an account's subscriptions that has not ended.

    It does not use the account's own status, which is always "active" for one
    that is premium by its address.
    """
    saved = dict(
        db.query(StripeSubscription.stripe_id, StripeSubscription.status)
        .filter(StripeSubscription.user_id == user.id)
        .order_by(StripeSubscription.id)
        .all()
    )
    # From before every subscription was kept, or from older code in a rollback.
    if user.stripe_subscription_id and user.stripe_subscription_id not in saved:
        ended = user.subscription_status == "cancelled"
        saved[user.stripe_subscription_id] = "canceled" if ended else "unknown"
    return [stripe_id for stripe_id, status in saved.items() if status not in ENDED]


class NotConfirmed(Exception):
    """Stripe did not confirm that something has ended."""


# Stripe closes a checkout page after 24 hours, unless it is told otherwise.
CHECKOUT_LIFETIME = timedelta(hours=25)
# Long enough for a late event about a payment on one.
CHECKOUT_KEPT = timedelta(days=30)


def start_checkout(db: Session, user: User) -> StripeCheckout:
    """
    Record a checkout page before Stripe makes it, so that none is unknown.

    Commits, and clears out old ones, which nobody can pay on any more.
    """
    db.query(StripeCheckout).filter(
        StripeCheckout.created_at < datetime.now(timezone.utc) - CHECKOUT_KEPT
    ).delete(synchronize_session=False)
    checkout = StripeCheckout(reference=uuid.uuid4().hex, user_id=user.id)
    db.add(checkout)
    db.commit()
    db.refresh(checkout)
    return checkout


def finish_checkout(db: Session, checkout_id: int, session_id: str) -> bool:
    """
    Save which page Stripe made. False if the account has been deleted since,
    and then nobody may be given the page's address.
    """
    saved = (
        db.query(StripeCheckout)
        .filter(StripeCheckout.id == checkout_id, StripeCheckout.user_id.isnot(None))
        .update({StripeCheckout.session_id: session_id}, synchronize_session=False)
    )
    db.commit()
    return bool(saved)


def _cancel(subscription_id: str) -> bool:
    """End a subscription now, and make sure. False if it had already ended."""
    if stripe.Subscription.retrieve(subscription_id)["status"] in ENDED:
        return False
    if stripe.Subscription.cancel(subscription_id)["status"] not in ENDED:
        raise NotConfirmed()
    return True


def _close(session_id: str) -> Optional[str]:
    """Close a checkout page, and make sure. Returns what was bought on it."""
    page = stripe.checkout.Session.retrieve(session_id)
    if page["status"] == "open":
        page = stripe.checkout.Session.expire(session_id)
    if page["status"] == "complete":
        bought = _id(page.get("subscription"))
        if bought is None:
            raise NotConfirmed()
        return bought
    if page["status"] != "expired":
        raise NotConfirmed()
    return None


def end_everything(db: Session, user: User) -> None:
    """
    Make sure that an account can never be charged again, to delete it.

    Call it with the account locked. Raises `NotConfirmed` or a `StripeError`
    unless Stripe confirms every part, even for something Stripe says it does
    not have: with the wrong key, it would say that about all of them.
    """
    to_cancel = dict.fromkeys(unfinished(db, user))
    open_pages = (
        db.query(StripeCheckout.session_id)
        .filter(
            StripeCheckout.user_id == user.id,
            StripeCheckout.session_id.isnot(None),
            StripeCheckout.created_at > datetime.now(timezone.utc) - CHECKOUT_LIFETIME,
        )
        .order_by(StripeCheckout.id)
    )
    # Pages first: one may have been paid on, and its event not arrived yet.
    for (session_id,) in open_pages.all():
        bought = _close(session_id)
        if bought:
            to_cancel[bought] = None
    for subscription_id in to_cancel:
        if _cancel(subscription_id):
            logger.info("Subscription cancelled to delete user %d", user.id)


def _cancel_if_deleted(db: Session, event: dict, subscription_id: str) -> bool:
    """
    Cancel what was bought for an account that has been deleted here.

    Only with proof of that, which is our own reference, as Stripe has it.
    """
    deleted = db.query(StripeCheckout.reference).filter(StripeCheckout.user_id.is_(None))
    if deleted.first() is None:
        return False
    found = stripe.Subscription.retrieve(subscription_id)
    reference = (found.get("metadata") or {}).get("checkout")
    if not reference or not deleted.filter(StripeCheckout.reference == reference).first():
        return False
    if _cancel(subscription_id):
        logger.error(
            "Stripe event %s: subscription %s was for a deleted account, so it was cancelled. "
            "Check in Stripe whether to refund it.",
            event["id"], subscription_id,
        )  # fmt: skip
    return True


def billing_pages(db: Session, user: User) -> list[BillingPage]:
    """
    Stripe's pages for an account: one for each customer with a subscription
    that has not ended, or else the one for past payments. Does not ask Stripe.
    """
    waiting = unfinished(db, user)
    rows = (
        db.query(StripeSubscription)
        .filter(StripeSubscription.user_id == user.id, StripeSubscription.stripe_id.in_(waiting))
        .order_by(StripeSubscription.id)
        .all()
    )
    pages: dict[Optional[str], BillingPage] = {}
    for row in rows:
        page = pages.setdefault(
            row.customer_id, BillingPage(subscription=row.id, subscriptions=[])
        )
        page.subscriptions.append(SubscriptionView(status=row.status, period_end=row.period_end))

    without_a_row = set(waiting) - {row.stripe_id for row in rows}
    if without_a_row or (not pages and user.stripe_customer_id):
        page = pages.setdefault(user.stripe_customer_id, BillingPage(subscriptions=[]))
        page.subscriptions += [SubscriptionView(status="unknown") for _ in without_a_row]
    return list(pages.values())


def customer_for(db: Session, user: User, subscription: Optional[int]) -> Optional[str]:
    """The Stripe customer whose page to open, if it is this account's."""
    if subscription is None:
        return user.stripe_customer_id
    return (
        db.query(StripeSubscription.customer_id)
        .filter(StripeSubscription.id == subscription, StripeSubscription.user_id == user.id)
        .scalar()
    )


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


def _rank(subscription: StripeSubscription) -> tuple[int, float]:
    """Higher is better, then newer. A status nobody knows gives nothing."""
    started = subscription.started_at
    if started and not started.tzinfo:  # SQLite leaves out the time zone, UTC
        started = started.replace(tzinfo=timezone.utc)
    newness = started.timestamp() if started else 0
    if subscription.status == MISSING:
        return -1, newness
    for place, statuses in enumerate(_RANKS):
        if subscription.status in statuses:
            return len(_RANKS) - place, newness
    return 0, newness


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


def _owners(db: Session, customer: str, subscription_id: str) -> set[int]:
    """Who the subscription or its customer is already known to belong to."""
    known = db.query(StripeSubscription.user_id).filter(
        (StripeSubscription.stripe_id == subscription_id)
        | (StripeSubscription.customer_id == customer)
    )
    linked = db.query(User.id).filter(User.stripe_customer_id == customer)
    return {user_id for (user_id,) in known.union(linked)}


def _with_key(db: Session, key: Any) -> set[int]:
    """The account with this key. Its number is never accepted as one."""
    if not isinstance(key, str) or not key:
        return set()
    return set(db.execute(select(User.id).where(User.account_key == key)).scalars())


def _named_in(db: Session, metadata: dict) -> set[int]:
    """
    The accounts that a subscription's metadata proves it belongs to.

    Both the key and the reference are random, so neither can be used again.
    `user_id`, from before there were keys, can be: it proves nothing (#142).
    """
    found = _with_key(db, metadata.get("account"))
    reference = metadata.get("checkout")
    if isinstance(reference, str) and reference:
        checkout = select(StripeCheckout.user_id).where(
            StripeCheckout.reference == reference, StripeCheckout.user_id.isnot(None)
        )
        found |= set(db.execute(checkout).scalars())
    return found


def _find_user(db: Session, event: dict, customer: str, subscription_id: str) -> Optional[User]:
    owners = _owners(db, customer, subscription_id)
    if event["type"] == CHECKOUT:
        owners |= _with_key(db, event["data"]["object"].get("client_reference_id"))
    if not owners:
        # What Stripe has now, not a copy in the event. Its status is only used
        # to see whether it has ended: the account is not locked yet.
        found = stripe.Subscription.retrieve(subscription_id)
        metadata = found.get("metadata") or {}
        if found["status"] in ENDED:
            # Nothing left to do, such as after one was cancelled to delete its
            # account.
            return None
        owners = _named_in(db, metadata)
        if not owners:
            if event["type"] == CHECKOUT or {"account", "checkout", "user_id"} & set(metadata):
                logger.error("Stripe event %s has no account we can be sure of", event["id"])
            return None  # or it has nothing to do with this site
    if len(owners) > 1:
        # Each belongs to one account. Trying again would change nothing.
        logger.error(
            "Stripe event %s is about more than one account: %s", event["id"], sorted(owners)
        )
        return None
    return db.get(User, owners.pop())


def _save(db: Session, user_id: int, found: dict) -> None:
    row = (
        db.query(StripeSubscription).filter(StripeSubscription.stripe_id == found["id"]).first()
    )
    if row is None:
        row = StripeSubscription(stripe_id=found["id"], user_id=user_id)
        db.add(row)
    row.customer_id = _id(found["customer"])
    row.status = found["status"]
    row.started_at = _time(found.get("created"))
    row.period_end = _period_end(found)


def _update(db: Session, user_id: int, subscription_id: str) -> Optional[str]:
    """
    Save what Stripe says now. Returns the status that was saved, or None if
    the account has just been deleted.

    The account is locked before Stripe is asked, so an answer can never be
    saved after a newer one. The lock must allow rows that point to the
    account (`key_share`), or it would hold up that user's analyses.
    """
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .populate_existing()
        .with_for_update(key_share=True)
        .one_or_none()
    )
    if user is None:
        return None
    others = [stripe_id for stripe_id in unfinished(db, user) if stripe_id != subscription_id]
    # This one first. Its answer shows that the key is for the right Stripe
    # account, so if another is missing, that is not because of the key.
    _save(db, user_id, stripe.Subscription.retrieve(subscription_id))
    for other in others:
        try:
            _save(db, user_id, stripe.Subscription.retrieve(other))
        except stripe.InvalidRequestError as e:
            if e.code != "resource_missing":
                raise
            logger.warning("Stripe no longer has a subscription user %d had", user_id)
            db.query(StripeSubscription).filter(StripeSubscription.stripe_id == other).update(
                {StripeSubscription.status: MISSING}, synchronize_session="fetch"
            )
    db.flush()

    rows = (
        db.query(StripeSubscription)
        .filter(StripeSubscription.user_id == user_id)
        .populate_existing()
        .all()
    )
    if sum(row.status not in ENDED for row in rows) > 1:
        logger.error("User %d has more than one subscription that has not ended", user_id)

    best = max(rows, key=_rank)
    user.stripe_customer_id = best.customer_id
    user.stripe_subscription_id = best.stripe_id
    user.subscription_status = _SAVED_AS.get(best.status, best.status)
    user.subscription_period_end = best.period_end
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
    user = None
    if customer and subscription_id:
        user = _find_user(db, event, customer, subscription_id)
    row_id, user_id = row.id, user.id if user else None
    result = _update(db, user_id, subscription_id) if user_id else None
    if result is None:
        user_id, result = None, "ignored"
        if subscription_id and _cancel_if_deleted(db, event, subscription_id):
            result = "deleted account"

    row = db.get(StripeEvent, row_id, populate_existing=True)
    if row is None:  # it was about an account that has just been deleted
        db.commit()
        return "ignored"
    row.user_id, row.result = user_id, result
    row.processed_at = datetime.now(timezone.utc)
    db.commit()  # the subscription and the event together, which ends the lock
    logger.info("Stripe event %s (%s): %s", event["id"], event_type, result)
    return "ignored" if result == "ignored" else "success"
