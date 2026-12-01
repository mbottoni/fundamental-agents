import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import JWTError
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.core import security, email as email_service
from app.core.config import settings
from app.core.db import get_db
from app.api.deps import get_current_user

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

def _new_tokens(user: models.User) -> schemas.Token:
    data = {"sub": user.email, "ver": user.token_version}
    return schemas.Token(
        access_token=security.create_access_token(data),
        refresh_token=security.create_refresh_token(data),
    )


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
    return _new_tokens(user)


# ── Refresh Token ─────────────────────────────────────────────

@router.post("/refresh", response_model=schemas.Token)
def refresh_token(body: schemas.RefreshTokenRequest, db: Session = Depends(get_db)):
    """Exchange a valid refresh token for a new access + refresh token pair."""
    try:
        payload = security.decode_refresh_token(body.refresh_token)
        email = payload.get("sub")
        if not email:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token.")
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired or invalid.")

    user = crud.get_user_by_email(db, email=email)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")
    if security.token_version(payload) != user.token_version:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired or invalid.")

    return _new_tokens(user)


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
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification link.")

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
    if not security.verify_password(body.current_password, current_user.hashed_password):
        # Not a 401 or 403: the website would take those as being signed out.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your current password is not correct.",
        )

    hashed = security.get_password_hash(body.new_password)
    if not crud.set_user_password(
        db, current_user, hashed, token_version=current_user.token_version
    ):
        # Something else ended this session in the meantime.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    logger.info("Password changed by user %d", current_user.id)
    return _new_tokens(current_user)


@router.post("/sign-out-everywhere", status_code=status.HTTP_204_NO_CONTENT)
def sign_out_everywhere(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """End every session, including this one, and cancel every reset link."""
    crud.end_user_sessions(db, current_user)
