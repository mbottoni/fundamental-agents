import logging
import tempfile
from collections.abc import Iterator
from typing import IO

import stripe
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordRequestForm
from jose import JWTError
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.core import security, email as email_service
from app.core.config import settings
from app.core.db import get_db
from app.api.deps import get_current_user
from app.services import deletion, deletion_record, export, subscriptions

logger = logging.getLogger("stock_analyzer.api.auth")

router = APIRouter()


def _require_email_delivery() -> None:
    """
    Refuse a request whose only result is an email this site cannot send.

    Call it before looking anything up: the answer must be the same whether or
    not the account exists.
    """
    if not email_service.can_deliver():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "This site can't send email yet, so nothing was sent. "
                "Please contact the person who runs it."
            ),
        )


# ── Registration ──────────────────────────────────────────────


def _invited(email: str) -> bool:
    allowlist = {e.strip().lower() for e in settings.REGISTRATION_ALLOWLIST.split(",") if e.strip()}
    return email.strip().lower() in allowlist


@router.get("/registration")
def registration_status():
    """
    Whether new accounts can be created, so the sign-up page can say so
    before someone fills in the form.
    """
    return {"mode": settings.REGISTRATION_MODE}


@router.post("/register", response_model=schemas.User, status_code=status.HTTP_201_CREATED)
def register(user: schemas.UserCreate, db: Session = Depends(get_db)):
    """Register a new user account and send a verification email."""
    if settings.REGISTRATION_MODE == "closed":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is closed for now.",
        )
    if settings.REGISTRATION_MODE == "invite" and not _invited(user.email):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is by invitation for now, and this address has not been invited.",
        )

    existing_user = crud.get_user_by_email(db, email=user.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    new_user = crud.create_user(db=db, user=user)

    # Send verification email
    token = security.generate_timed_token(user.email, "email_verify", expires_minutes=1440)
    email_service.send_email_verification(user.email, token)

    return new_user


# ── Login ─────────────────────────────────────────────────────


def _tokens(user: models.User, version: int, session_id: str, turn: int) -> schemas.Token:
    """
    `version` is the one that was checked. Do not read it from `user` here:
    saving the session makes that read the account again, and a reset since
    the check would then let these tokens live on.
    """
    data = {"sub": user.email, "ver": version, "sid": session_id}
    return schemas.Token(
        access_token=security.create_access_token(data),
        refresh_token=security.create_refresh_token({**data, "turn": turn}),
    )


def _start_session(db: Session, user: models.User, version: int) -> schemas.Token:
    session = crud.start_session(db, user.id)
    return _tokens(user, version, session.id, session.turn)


@router.post("/login", response_model=schemas.Token)
def login(
    db: Session = Depends(get_db),
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    """Authenticate a user and return access + refresh tokens."""
    user = crud.get_user_by_email(db, email=form_data.username)
    if not user or not security.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _start_session(db, user, user.token_version)  # read with the password


# ── Refresh Token ─────────────────────────────────────────────


@router.post("/refresh", response_model=schemas.Token)
def refresh_token(body: schemas.RefreshTokenRequest, db: Session = Depends(get_db)):
    """
    Exchange a refresh token for a new access and refresh token.

    Each works once, apart from a repeat soon after. One used again later ends
    its session.
    """
    try:
        payload = security.decode_refresh_token(body.refresh_token)
        email = payload.get("sub")
        if not email:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token.")
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired or invalid."
        )

    user = crud.get_user_by_email(db, email=email)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")
    version = security.token_version(payload)
    if version != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired or invalid."
        )

    session_id = payload.get("sid")
    if not session_id:
        # From before there were sessions, so nobody is signed out by the deploy.
        return _start_session(db, user, version)
    turn = crud.renew_session(db, session_id, user.id, payload["turn"])
    if turn is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired or invalid."
        )
    return _tokens(user, version, session_id, turn)


# ── Log Out ───────────────────────────────────────────────────


@router.post("/log-out", status_code=status.HTTP_204_NO_CONTENT)
def log_out(body: schemas.RefreshTokenRequest, db: Session = Depends(get_db)):
    """
    End the session a refresh token belongs to, and no other.

    It needs no access token, which may have run out. The answer is the same
    for any token, so it shows nothing about one. Any turn will do: the browser
    may have missed a newer one, and using an old one again ends it anyway.
    """
    try:
        payload = security.decode_refresh_token(body.refresh_token)
    except JWTError:
        return
    user = crud.get_user_by_email(db, email=payload.get("sub") or "")
    # One from before there were sessions has none to end.
    if user and payload.get("sid"):
        crud.end_session(db, payload["sid"], user.id)


# ── Current User ──────────────────────────────────────────────


@router.get("/me", response_model=schemas.User)
def read_current_user(current_user: models.User = Depends(get_current_user)):
    """Return the currently authenticated user's profile."""
    return current_user


# ── Email Verification ────────────────────────────────────────


@router.post("/verify-email")
def verify_email(body: schemas.EmailVerifyRequest, db: Session = Depends(get_db)):
    """Verify a user's email with a signed token."""
    link = security.verify_timed_token(body.token, "email_verify")
    if not link:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification link."
        )

    user = crud.verify_user_email(db, link["sub"])
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    return {"message": "Email verified successfully."}


@router.post("/resend-verification")
def resend_verification(current_user: models.User = Depends(get_current_user)):
    """Resend the email verification link."""
    if current_user.is_verified:
        return {"message": "Email is already verified."}

    _require_email_delivery()
    token = security.generate_timed_token(current_user.email, "email_verify", expires_minutes=1440)
    email_service.send_email_verification(current_user.email, token)
    return {"message": "Verification email sent."}


# ── Password Reset ────────────────────────────────────────────


@router.post("/forgot-password")
def forgot_password(
    body: schemas.PasswordResetRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Send a password reset link.

    The answer never depends on whether the account exists: 200, or 503 when
    the site cannot send email. Nor does how long it takes: the email is sent
    after the answer.
    """
    _require_email_delivery()
    user = crud.get_user_by_email(db, email=body.email)
    if user:
        token = security.generate_timed_token(
            user.email, "password_reset", expires_minutes=60, version=user.token_version
        )
        background.add_task(email_service.send_password_reset_email, user.email, token)
        logger.info("Password reset requested for user %d", user.id)
    # Always return success to prevent email enumeration
    return {"message": "If an account exists with this email, a reset link has been sent."}


@router.post("/reset-password")
def reset_password(body: schemas.PasswordResetConfirm, db: Session = Depends(get_db)):
    """Reset a user's password with a link that works once, and end every session."""
    refused = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This reset link is invalid, has expired or has already been used.",
    )
    link = security.verify_timed_token(body.token, "password_reset")
    if not link:
        raise refused

    hashed = security.get_password_hash(body.new_password)
    user = crud.reset_user_password(
        db, link["sub"], hashed, token_version=security.token_version(link)
    )
    if not user:
        raise refused

    return {"message": "Password reset successfully. You can now log in with your new password."}


# ── Account ───────────────────────────────────────────────────


@router.post("/change-password", response_model=schemas.Token)
def change_password(
    body: schemas.PasswordChange,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Change the password and end every other session.

    The answer has new tokens, which keep this session signed in.
    """
    version = current_user.token_version
    if not security.verify_password(body.current_password, current_user.hashed_password):
        # Not a 401 or 403: the website would take those as being signed out.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your current password is not correct.",
        )

    hashed = security.get_password_hash(body.new_password)
    if not crud.set_user_password(db, current_user, hashed, token_version=version):
        # Something else ended this session in the meantime.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    logger.info("Password changed by user %d", current_user.id)
    return _start_session(db, current_user, version + 1)  # as just set


@router.post("/sign-out-everywhere", status_code=status.HTTP_204_NO_CONTENT)
def sign_out_everywhere(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """End every session, including this one, and cancel every reset link."""
    crud.end_user_sessions(db, current_user)


def _send(file: IO[bytes]) -> Iterator[bytes]:
    with file:  # closing it deletes it
        while chunk := file.read(64 * 1024):
            yield chunk


@router.get("/export", response_class=StreamingResponse)
def export_data(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Everything stored about the user, as a JSON file.

    It is written to a temporary file first. So it needs little memory, a slow
    download holds no database connection, and an error is a 500 rather than a
    file that stops part of the way through.
    """
    user_id = current_user.id
    file = tempfile.TemporaryFile()
    try:
        export.write(db, user_id, file)
        db.close()
        size = file.tell()
        file.seek(0)
    except BaseException:
        file.close()
        raise
    logger.info("Data exported by user %d (%d bytes)", user_id, size)
    return StreamingResponse(
        _send(file),
        media_type="application/json",
        headers={
            "Content-Length": str(size),
            "Content-Disposition": 'attachment; filename="stockanalyzer-data.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/delete-account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    body: schemas.AccountDeletion,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Cancel the user's subscriptions, then delete everything stored about them.

    Nothing is deleted unless Stripe confirms every cancellation.
    """
    user_id, version = current_user.id, current_user.token_version
    hashed = current_user.hashed_password
    if not security.verify_password(body.password, hashed):
        # Not a 401 or 403: the website would take those as being signed out.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Your password is not correct."
        )
    try:
        deletion.delete_account(db, user_id, hashed, version)
    except deletion.AccountChanged:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except deletion_record.RecordUnavailable as e:
        db.rollback()
        logger.error("Account of user %d not deleted: no record (%s)", user_id, e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "This site could not write its record of deleted accounts, so your account was "
                "not deleted. Any subscription that was already cancelled stays cancelled. "
                "Please contact the person who runs this site."
            ),
        ) from None
    except (stripe.StripeError, subscriptions.NotConfirmed) as e:
        db.rollback()
        reason = subscriptions.describe(e) if isinstance(e, stripe.StripeError) else "not confirmed"
        logger.error("Account of user %d not deleted: %s", user_id, reason)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "Stripe did not confirm that nothing more can be charged, so your account was "
                "not deleted. Any subscription that was already cancelled stays cancelled. "
                "Please try again. If it keeps happening, contact the person who runs this site."
            ),
        ) from None
