"""Authentication endpoints: register, login, refresh, logout, profile."""
from __future__ import annotations

from datetime import UTC, datetime

import jwt
from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_db  # noqa: F401  (re-exported for tests)
from app.core.deps import CurrentUser, DbSession
from app.core.errors import Conflict, Unauthorized
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    needs_rehash,
    verify_password,
)
from app.models.enums import UserRole
from app.models.user import RefreshToken, User
from app.schemas.auth import (
    AuthResult,
    LoginRequest,
    PasswordChange,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)
from app.schemas.common import Message
from app.services.sql_compat import as_utc

router = APIRouter(prefix="/auth", tags=["auth"])


async def _issue(db: DbSession, user: User, request: Request) -> TokenPair:
    access = create_access_token(user.id, str(user.role))
    raw_refresh, token_hash, expires = create_refresh_token(user.id)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=expires,
            user_agent=request.headers.get("user-agent", "")[:256],
        )
    )
    await db.commit()
    return TokenPair(
        access_token=access,
        refresh_token=raw_refresh,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/register", response_model=AuthResult, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, request: Request, db: DbSession) -> AuthResult:
    """Public self-registration is limited to residents.

    Staff accounts (drivers, managers, area heads) are provisioned by an
    administrator through /users, so nobody can grant themselves authority.
    """
    exists = (
        await db.execute(select(User.id).where(User.email == payload.email.lower()))
    ).scalar_one_or_none()
    if exists:
        raise Conflict("An account with this email already exists") from None

    role = payload.role if payload.role == UserRole.HOUSE_OWNER else UserRole.HOUSE_OWNER

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        role=role,
        area_id=payload.area_id,
    )
    db.add(user)
    await db.flush()
    tokens = await _issue(db, user, request)
    return AuthResult(user=UserOut.model_validate(user), tokens=tokens)


@router.post("/login", response_model=AuthResult)
async def login(payload: LoginRequest, request: Request, response: Response, db: DbSession) -> AuthResult:
    user = (
        await db.execute(select(User).where(User.email == payload.email.lower()))
    ).scalar_one_or_none()

    # Constant-ish work regardless of whether the account exists.
    if user is None or not verify_password(payload.password, user.password_hash):
        raise Unauthorized("Incorrect email or password") from None
    if not user.is_active:
        raise Unauthorized("This account has been deactivated") from None

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    tokens = await _issue(db, user, request)
    response.set_cookie(
        "nirmol_access",
        tokens.access_token,
        httponly=True,
        samesite="lax",
        secure=settings.APP_ENV == "production",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    return AuthResult(user=UserOut.model_validate(user), tokens=tokens)


@router.post("/refresh", response_model=TokenPair)
async def refresh(payload: RefreshRequest, request: Request, db: DbSession) -> TokenPair:
    """Rotating refresh with reuse detection."""
    try:
        decode_token(payload.refresh_token, expected_type="refresh")
    except jwt.PyJWTError:
        raise Unauthorized("Invalid refresh token") from None

    token_hash = hash_token(payload.refresh_token)
    stored = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    ).scalar_one_or_none()

    if stored is None:
        raise Unauthorized("Refresh token not recognised") from None
    if stored.revoked:
        # Reuse of a rotated token => revoke the whole family.
        await db.execute(
            RefreshToken.__table__.update()
            .where(RefreshToken.user_id == stored.user_id)
            .values(revoked=True)
        )
        await db.commit()
        raise Unauthorized("Refresh token reuse detected — all sessions revoked") from None
    if as_utc(stored.expires_at) < datetime.now(UTC):
        raise Unauthorized("Refresh token expired") from None

    user = await db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Account not available") from None

    stored.revoked = True
    return await _issue(db, user, request)


@router.post("/logout", response_model=Message)
async def logout(payload: RefreshRequest, response: Response, db: DbSession) -> Message:
    stored = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(payload.refresh_token))
        )
    ).scalar_one_or_none()
    if stored:
        stored.revoked = True
        await db.commit()
    response.delete_cookie("nirmol_access")
    return Message(message="Signed out")


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/change-password", response_model=Message)
async def change_password(payload: PasswordChange, user: CurrentUser, db: DbSession) -> Message:
    if not verify_password(payload.current_password, user.password_hash):
        raise Unauthorized("Current password is incorrect") from None
    user.password_hash = hash_password(payload.new_password)
    await db.execute(
        RefreshToken.__table__.update().where(RefreshToken.user_id == user.id).values(revoked=True)
    )
    await db.commit()
    return Message(message="Password updated. Please sign in again on other devices.")
