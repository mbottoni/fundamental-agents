import logging

import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app import models, schemas
from app.api.deps import get_current_user, premium_by_address
from app.core.config import settings
from app.core.db import get_db
from app.services import subscriptions

logger = logging.getLogger("stock_analyzer.api.stripe")

router = APIRouter()
stripe.api_key = settings.STRIPE_SECRET_KEY


@router.post("/create-checkout-session")
def create_checkout_session(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Create a Stripe checkout session for the premium subscription."""
    if not settings.STRIPE_PREMIUM_PRICE_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payment processing is not configured.",
        )
    if subscriptions.unfinished(db, current_user):
        # A second one would be charged as well as the first.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have a subscription that has not ended.",
        )

    checkout = subscriptions.start_checkout(db, current_user)
    checkout_id, reference, user_id = checkout.id, checkout.reference, current_user.id
    account_key = current_user.account_key
    try:
        checkout_session = stripe.checkout.Session.create(
            line_items=[{"price": settings.STRIPE_PREMIUM_PRICE_ID, "quantity": 1}],
            mode="subscription",
            success_url=f"{settings.FRONTEND_URL}/dashboard?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{settings.FRONTEND_URL}/pricing",
            customer_email=current_user.email,
            client_reference_id=account_key,
            # On the subscription itself, so that its events find the account
            # whichever customer it has, and show if it has been deleted. Only
            # this code sets them. Never the account's number: after a restored
            # backup, it can be someone else's.
            subscription_data={"metadata": {"account": account_key, "checkout": reference}},
        )
        if not subscriptions.finish_checkout(db, checkout_id, checkout_session.id):
            # Deleted meanwhile. Nobody has the page's address, so nobody can
            # pay on it, even if it cannot be closed here.
            try:
                stripe.checkout.Session.expire(checkout_session.id)
            except stripe.StripeError as e:
                logger.error("Unused checkout not closed: %s", subscriptions.describe(e))
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials.",
            )
        # `url` is Stripe's hosted checkout page. The frontend navigates to it,
        # so it needs neither stripe.js nor a publishable key baked into its
        # build. `sessionId` stays for anything still calling the old way.
        return {"sessionId": checkout_session.id, "url": checkout_session.url}
    except stripe.error.StripeError as e:
        logger.error(
            "Stripe checkout error for user %d: %s", user_id, subscriptions.describe(e)
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment processing error. Please try again.",
        )


@router.get("/subscription", response_model=schemas.AccountSubscription)
def get_subscription(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The user's plan and subscriptions, as last saved. Does not ask Stripe."""
    return schemas.AccountSubscription(
        plan="premium" if current_user.subscription_status == "active" else "free",
        by_address=premium_by_address(current_user),
        pages=subscriptions.billing_pages(db, current_user),
    )


@router.post("/portal-session", response_model=schemas.PortalSession)
def create_portal_session(
    body: schemas.PortalRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """A link to one of Stripe's own pages, to cancel or to change a card."""
    customer = subscriptions.customer_for(db, current_user, body.subscription)
    if customer is None:
        # The same for another user's as for one that does not exist.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="There is no subscription to manage.",
        )
    try:
        session = stripe.billing_portal.Session.create(
            customer=customer,
            return_url=f"{settings.FRONTEND_URL}/account",
        )
    except stripe.StripeError as e:
        logger.error(
            "Stripe portal error for user %d: %s", current_user.id, subscriptions.describe(e)
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Stripe's page could not be opened. Please try again.",
        ) from None
    return {"url": session.url}


@router.post("/cancel-subscription")
def cancel_subscription(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Cancel the current user's Stripe subscription."""
    if not current_user.stripe_customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active subscription found.",
        )

    try:
        # List active subscriptions for this customer
        found = stripe.Subscription.list(
            customer=current_user.stripe_customer_id,
            status="active",
            limit=1,
        )
        if not found.data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No active subscription found.",
            )

        # Cancel at period end (graceful cancellation)
        sub = stripe.Subscription.modify(
            found.data[0].id,
            cancel_at_period_end=True,
        )
        logger.info(
            "Subscription %s set to cancel at period end for user %d",
            sub.id, current_user.id,
        )
        return {
            "message": "Subscription will be cancelled at the end of the current billing period.",
            "cancel_at": sub.cancel_at,
        }
    except stripe.error.StripeError as e:
        logger.error(
            "Stripe cancel error for user %d: %s", current_user.id, subscriptions.describe(e)
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to cancel subscription. Please try again.",
        )


# Exempt from rate limiting (see rate_limit.EXEMPT_PATHS): deliveries carry no
# user token and share a handful of addresses, so they would pile into one
# bucket. Authenticity comes from the signature check below, not call volume.
@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(None),
    db: Session = Depends(get_db),
):
    """Handle incoming Stripe webhook events."""
    if not stripe_signature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing Stripe signature header.",
        )

    payload = await request.body()

    try:
        event = stripe.Webhook.construct_event(
            payload=payload,
            sig_header=stripe_signature,
            secret=settings.STRIPE_WEBHOOK_SECRET,
        )
    except ValueError:
        logger.warning("Invalid Stripe webhook payload")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid payload.")
    except stripe.error.SignatureVerificationError:
        logger.warning("Invalid Stripe webhook signature")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid signature.")

    # In a thread, because this waits for Stripe: there is one API process, and
    # on its event loop nobody else's requests would be answered meanwhile.
    try:
        result = await run_in_threadpool(subscriptions.handle_event, db, event)
    except subscriptions.NotConfirmed:
        logger.error("Stripe event %s not finished: a cancellation not confirmed", event["id"])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Please send this again."
        ) from None
    except stripe.StripeError as e:
        # Not a 200, so that Stripe sends it again.
        logger.error("Stripe event %s not finished: %s", event["id"], subscriptions.describe(e))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Please send this again."
        ) from None
    return {"status": result}
