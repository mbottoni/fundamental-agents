import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr


def _strong(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit.")
    return password


# Any password being set. Not one being checked: it may be from before a rule.
NewPassword = Annotated[str, AfterValidator(_strong)]


class UserBase(BaseModel):
    email: EmailStr


class UserCreate(UserBase):
    password: NewPassword


class User(UserBase):
    id: int
    subscription_status: str
    is_verified: bool = False

    model_config = {"from_attributes": True}


# --- Password Reset / Email Verification ---


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: NewPassword


class PasswordChange(BaseModel):
    current_password: str
    new_password: NewPassword


class AccountDeletion(BaseModel):
    password: str


class EmailVerifyRequest(BaseModel):
    token: str
