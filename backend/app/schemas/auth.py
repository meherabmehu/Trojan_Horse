"""Authentication contracts."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.enums import UserRole
from app.schemas.common import ORMModel


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    role: UserRole = UserRole.HOUSE_OWNER
    area_id: uuid.UUID | None = None
    sts_id: uuid.UUID | None = None
    landfill_id: uuid.UUID | None = None

    @field_validator("password")
    @classmethod
    def _strength(cls, v: str) -> str:
        if v.isalpha() or v.isdigit():
            raise ValueError("Password must mix letters and numbers")
        return v


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(ORMModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    phone: str | None = None
    role: UserRole
    area_id: uuid.UUID | None = None
    sts_id: uuid.UUID | None = None
    landfill_id: uuid.UUID | None = None
    is_active: bool
    trust_score: float
    language: str = "en"


class AuthResult(BaseModel):
    user: UserOut
    tokens: TokenPair


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    language: str | None = Field(default=None, max_length=8)
    is_active: bool | None = None
    role: UserRole | None = None
    area_id: uuid.UUID | None = None
    sts_id: uuid.UUID | None = None
    landfill_id: uuid.UUID | None = None
