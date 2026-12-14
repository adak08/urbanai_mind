"""Accounts application logic."""

from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, EmailStr, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")]


Password = Annotated[str, StringConstraints(min_length=15, max_length=128)]


OldPassword = Annotated[str, StringConstraints(max_length=128)]


Token = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{43}$")]


class Input(BaseModel, extra="forbid"):
    pass


class EmailInput(Input):
    email: EmailStr


class Register(EmailInput):
    name: Name


class Login(EmailInput):
    password: OldPassword


class CompletePassword(Input):
    token: Token
    password: Password


class Rotate(Input):
    refresh_token: Annotated[str, StringConstraints(pattern=r"^umr_[A-Za-z0-9_-]{43}$")]


class ChangePassword(Input):
    current_password: OldPassword
    password: Password


class ProfileChange(Input):
    name: Name


class MFAInput(Input):
    token: Token
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class Invite(Register):
    role: Literal["citizen", "official"]
    existing_account_id: UUID | None = None


class Suspension(Input):
    suspended: bool


class RoleChange(Input):
    role: Literal["citizen", "official"]
    approved: Literal[True]
