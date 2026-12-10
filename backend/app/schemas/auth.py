from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORM


def valid_email(v: str) -> str:
    v = v.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
        raise ValueError("invalid email")
    return v


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(max_length=320)
    password: str = Field(min_length=10, max_length=256)
    organization_name: str | None = Field(None, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return valid_email(v)

    @field_validator("password")
    @classmethod
    def _strength(cls, v: str) -> str:
        if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
            raise ValueError("password must contain letters and digits")
        return v


class LoginIn(BaseModel):
    email: str
    password: str


class RefreshIn(BaseModel):
    refresh_token: str | None = None  # browsers use the httpOnly cookie instead


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(ORM):
    id: str
    name: str
    email: str
    role: str
    is_active: bool


class MeOut(BaseModel):
    user: UserOut
    organization_id: str
    organization_name: str
    role: str


class InviteIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str
    password: str = Field(min_length=10)
    role: str = Field("viewer", pattern="^(admin|operator|viewer)$")

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return valid_email(v)


