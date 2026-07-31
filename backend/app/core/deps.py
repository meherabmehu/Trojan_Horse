"""Authentication + authorisation dependencies.

`visibility_filter` is the heart of the permission fabric: instead of
fetching rows and then checking them, we narrow the SQL query itself, so a
user literally cannot construct a request that returns another scope's data.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from typing import Annotated, Any

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import Forbidden, OutOfScope, Unauthorized
from app.core.security import decode_token
from app.models.enums import UserRole
from app.models.user import User

bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    request: Request,
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None,
) -> User:
    token = creds.credentials if creds else None
    if not token:
        # Fall back to a cookie so the WebSocket handshake and SSR can auth too.
        token = request.cookies.get("nirmol_access")
    if not token:
        raise Unauthorized("Authentication required") from None

    try:
        payload = decode_token(token, expected_type="access")
    except jwt.ExpiredSignatureError:
        raise Unauthorized("Token expired") from None
    except jwt.PyJWTError:
        raise Unauthorized("Invalid token") from None

    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        raise Unauthorized("Malformed token subject") from None

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Account not found or deactivated") from None

    request.state.user_id = str(user.id)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: UserRole) -> Callable[..., Any]:
    """Route guard: allow only the listed roles (ADMIN always passes)."""
    allowed = set(roles)

    async def _guard(user: CurrentUser) -> User:
        if user.role == UserRole.ADMIN or user.role in allowed:
            return user
        raise Forbidden(
            "Your role does not have access to this resource",
            details={"required": sorted(str(r) for r in allowed), "actual": str(user.role)},
        )

    return _guard


RequireAdmin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
RequireAreaHead = Annotated[User, Depends(require_roles(UserRole.AREA_HEAD))]
RequireStsManager = Annotated[User, Depends(require_roles(UserRole.STS_MANAGER))]
RequireLandfillManager = Annotated[User, Depends(require_roles(UserRole.LANDFILL_MANAGER))]
RequireDriver = Annotated[User, Depends(require_roles(UserRole.VAN_DRIVER))]
RequireHouseOwner = Annotated[User, Depends(require_roles(UserRole.HOUSE_OWNER))]


# ---------------------------------------------------------------------------
# Scope narrowing
# ---------------------------------------------------------------------------

def visibility_filter(stmt: Select, user: User, model: Any) -> Select:
    """Narrow `stmt` to the rows `user` is permitted to see.

    The mapping below encodes the problem statement's visibility rules:
      * ADMIN            -> everything
      * AREA_HEAD        -> their area's STS, vans, houses, requests
      * STS_MANAGER      -> their station only
      * LANDFILL_MANAGER -> their landfill + trucks (and read-only city STS)
      * VAN_DRIVER       -> their van / their area's pending requests
      * HOUSE_OWNER      -> their own houses only
    """
    if user.role == UserRole.ADMIN:
        return stmt

    role = user.role
    cols = {c.key for c in model.__table__.columns}

    if role == UserRole.AREA_HEAD:
        if "area_id" in cols:
            return stmt.where(model.area_id == user.area_id)
        if "sts_id" in cols:
            from app.models.sts import STS

            return stmt.where(
                model.sts_id.in_(select(STS.id).where(STS.area_id == user.area_id))
            )
        return stmt

    if role == UserRole.STS_MANAGER:
        if "sts_id" in cols:
            return stmt.where(model.sts_id == user.sts_id)
        if model.__tablename__ == "sts":
            return stmt.where(model.id == user.sts_id)
        if "area_id" in cols:
            return stmt.where(model.area_id == user.area_id)
        return stmt

    if role == UserRole.LANDFILL_MANAGER:
        if "landfill_id" in cols:
            return stmt.where(model.landfill_id == user.landfill_id)
        if model.__tablename__ == "landfills":
            return stmt.where(model.id == user.landfill_id)
        # STS fill levels across the city are intentionally readable.
        return stmt

    if role == UserRole.VAN_DRIVER:
        if model.__tablename__ == "vans":
            return stmt.where(model.driver_id == user.id)
        if "area_id" in cols:
            return stmt.where(model.area_id == user.area_id)
        if "driver_id" in cols:
            return stmt.where(model.driver_id == user.id)
        return stmt

    if role == UserRole.HOUSE_OWNER:
        if model.__tablename__ == "houses":
            return stmt.where(model.owner_id == user.id)
        if "house_id" in cols:
            from app.models.house import House

            return stmt.where(
                model.house_id.in_(select(House.id).where(House.owner_id == user.id))
            )
        if "user_id" in cols:
            return stmt.where(model.user_id == user.id)
        return stmt.where(False)

    return stmt.where(False)


def assert_can_access(user: User, *, area_id=None, sts_id=None, landfill_id=None, owner_id=None):
    """Object-level authorisation check for single-resource operations."""
    if user.role == UserRole.ADMIN:
        return
    role = user.role
    if role == UserRole.AREA_HEAD and area_id is not None and user.area_id == area_id:
        return
    if role == UserRole.STS_MANAGER and sts_id is not None and user.sts_id == sts_id:
        return
    if (
        role == UserRole.LANDFILL_MANAGER
        and landfill_id is not None
        and user.landfill_id == landfill_id
    ):
        return
    if role == UserRole.VAN_DRIVER and area_id is not None and user.area_id == area_id:
        return
    if role == UserRole.HOUSE_OWNER and owner_id is not None and user.id == owner_id:
        return
    raise OutOfScope("This resource is outside your assigned scope")


def roles_csv(roles: Sequence[UserRole]) -> str:  # pragma: no cover - helper
    return ",".join(str(r) for r in roles)
