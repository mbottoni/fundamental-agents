from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.core.budget import PREMIUM
from app.core.config import settings
from app.core.db import get_db
from app.core.security import decode_access_token, token_version

reusable_oauth2 = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def premium_emails() -> set[str]:
    """The addresses configured to always have premium, lower-cased."""
    return {e.strip().lower() for e in settings.PREMIUM_EMAILS.split(",") if e.strip()}


def premium_by_address(user: models.User) -> bool:
    """
    Whether the configured addresses give this account premium.

    Only once its address is verified. Registration does not prove ownership,
    so without this, typing a listed address into the sign-up form before its
    owner does would be enough to be given premium.
    """
    return bool(user.is_verified) and user.email.lower() in premium_emails()


def get_current_user(
    db: Session = Depends(get_db),
    token: str = Depends(reusable_oauth2),
) -> models.User:
    """Dependency that extracts and validates the current user from the JWT token."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
        token_data = schemas.TokenData(email=email)
    except (JWTError, ValidationError):
        raise credentials_exception

    user = crud.get_user_by_email(db, email=token_data.email)
    if user is None or token_version(payload) != user.token_version:
        raise credentials_exception
    # Tokens from before there were sessions have none, and run out by themselves.
    session_id = payload.get("sid")
    if session_id and not crud.session_exists(db, session_id, user.id):
        raise credentials_exception

    # Grant permanent premium access to configured addresses.
    if user.subscription_status != "active" and premium_by_address(user):
        user.subscription_status = "active"
        db.commit()
        db.refresh(user)

    return user


async def note_premium(current_user: models.User = Depends(get_current_user)) -> None:
    """
    Record whose request this is, for the provider budget (core/budget.py).

    On every router that can reach the provider. It has to be `async`: FastAPI
    runs a sync dependency in a thread with its own copy of the context, so
    what it sets never reaches the endpoint. It is set for free accounts too,
    so that nothing can be carried over from an earlier request.
    """
    PREMIUM.set(current_user.subscription_status == "active")
