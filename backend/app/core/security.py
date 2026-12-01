"""
Security utilities: password hashing, JWT creation/verification,
and token generation for password reset & email verification.
"""

import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from .config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── Password hashing ──────────────────────────────────────────

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain text password against its hash."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash a plain text password."""
    return pwd_context.hash(password)


# ── JWT tokens ────────────────────────────────────────────────

def create_access_token(
    data: dict, expires_delta: Optional[timedelta] = None
) -> str:
    """Create a JWT access token with an expiration claim."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta
        or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(data: dict) -> str:
    """Create a long-lived refresh token."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def _decode(token: str, claim: str, expected: str) -> dict:
    """
    Every kind of token is signed with the same key, so a good signature does
    not say what one is for. Without this check, a refresh token or an emailed
    link's token worked as a login.
    """
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    if payload.get(claim) != expected:
        raise JWTError(f"Not a token of the expected {claim}.")
    return payload


def decode_access_token(token: str) -> dict:
    """Decode and validate an access token. Raises JWTError on failure."""
    return _decode(token, "type", "access")


def decode_refresh_token(token: str) -> dict:
    """Decode and validate a refresh token. Raises JWTError on failure."""
    return _decode(token, "type", "refresh")


def token_version(payload: dict) -> int:
    """
    The account's `token_version` when the token was made.

    Tokens from before there was one count as 0, where every account starts.
    """
    return payload.get("ver", 0)


# ── Emailed links (password reset, email verification) ────────

def generate_timed_token(
    email: str, purpose: str, expires_minutes: int = 60, *, version: int = 0
) -> str:
    """
    Generate a signed, time-limited token for an emailed link.

    A reset link needs the account's `token_version`, which makes it work only
    once. A verification link does not: using it again changes nothing.
    """
    expire = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
    payload = {"sub": email, "purpose": purpose, "exp": expire, "ver": version}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verify_timed_token(token: str, expected_purpose: str) -> Optional[dict]:
    """Verify a timed token and return what it holds if valid, else None."""
    try:
        payload = _decode(token, "purpose", expected_purpose)
    except JWTError:
        return None
    return payload if payload.get("sub") else None
