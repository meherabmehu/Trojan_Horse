"""The STS control room: live state, van board, waiting houses, forecast."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.ai.forecasting import narrate_forecast
from app.core.deps import CurrentUser, DbSession, require_roles
from app.core.errors import Forbidden, NotFound
from app.models.enums import UserRole
from app.models.sts import STS
from app.models.user import User
from app.schemas.registry import STSLive
from app.services import sts_ops

router = APIRouter(prefix="/sts", tags=["sts-control-room"])

Manager = Annotated[
    User,
    Depends(require_roles(UserRole.STS_MANAGER, UserRole.AREA_HEAD, UserRole.LANDFILL_MANAGER)),
]


async def _resolve(db: DbSession, user: User, sts_id: uuid.UUID | None) -> STS:
    if sts_id is None:
        sts_id = user.sts_id
    if sts_id is None:
        raise NotFound("No station is assigned to your account")
    sts = await db.get(STS, sts_id)
    if sts is None:
        raise NotFound("Station not found")
    if user.role == UserRole.STS_MANAGER and sts.id != user.sts_id:
        raise Forbidden("You can only view your own station")
    if user.role == UserRole.AREA_HEAD and sts.area_id != user.area_id:
        raise Forbidden("That station is outside your area")
    return sts


@router.get("/live", response_model=STSLive)
async def live(user: Manager, db: DbSession, sts_id: uuid.UUID | None = None) -> STSLive:
    """One payload with everything the control room shows."""
    sts = await _resolve(db, user, sts_id)
    return STSLive(**await sts_ops.live_state(db, sts))


@router.get("/vans", response_model=list[dict])
async def van_board(user: Manager, db: DbSession, sts_id: uuid.UUID | None = None) -> list[dict]:
    """Which vans are collecting, returning or idle — and how much each carries."""
    sts = await _resolve(db, user, sts_id)
    return await sts_ops.vans_board(db, sts.id)


@router.get("/waiting", response_model=list[dict])
async def waiting(user: Manager, db: DbSession, sts_id: uuid.UUID | None = None) -> list[dict]:
    """Which houses are waiting for pickup."""
    sts = await _resolve(db, user, sts_id)
    return await sts_ops.waiting_houses(db, sts)


@router.get("/forecast", response_model=dict)
async def forecast(
    user: Manager, db: DbSession, sts_id: uuid.UUID | None = None, narrate: bool = True
) -> dict:
    """Predict when this station will fill up."""
    sts = await _resolve(db, user, sts_id)
    f = await sts_ops.build_forecast(db, sts)
    narrative, source = (f.advice, "fallback")
    if narrate:
        narrative, source = await narrate_forecast(f, sts.name)
    return {
        "sts_id": str(sts.id),
        "code": sts.code,
        "name": sts.name,
        "current_load_kg": f.current_load_kg,
        "capacity_kg": f.capacity_kg,
        "fill_pct": f.fill_pct,
        "threshold_pct": sts.fill_threshold_pct,
        "inflow_rate_kg_h": f.inflow_rate_kg_h,
        "trend_kg_h2": f.trend_kg_h2,
        "minutes_to_full": f.minutes_to_full,
        "full_at": f.full_at,
        "minutes_to_threshold": f.minutes_to_threshold,
        "threshold_at": f.threshold_at,
        "confidence": f.confidence,
        "confidence_band_minutes": f.confidence_band_minutes,
        "method": f.method,
        "advice": f.advice,
        "horizon": f.horizon,
        "narrative": narrative,
        "ai_source": source,
    }


@router.get("/dashboard", response_model=dict)
async def dashboard(user: Manager, db: DbSession, sts_id: uuid.UUID | None = None) -> dict:
    """Composite endpoint — one round-trip for the whole control room."""
    sts = await _resolve(db, user, sts_id)
    state = await sts_ops.live_state(db, sts)
    return {
        "station": state,
        "vans": await sts_ops.vans_board(db, sts.id),
        "waiting": await sts_ops.waiting_houses(db, sts, limit=25),
    }


@router.get("/all", response_model=list[dict])
async def all_stations(user: CurrentUser, db: DbSession) -> list[dict]:
    """City-wide station board (admins, area heads, landfill managers)."""
    if user.role == UserRole.STS_MANAGER:
        sts = await db.get(STS, user.sts_id) if user.sts_id else None
        if sts is None:
            return []
        board = await sts_ops.city_sts_board(db)
        return [b for b in board if b["id"] == str(sts.id)]
    if user.role == UserRole.AREA_HEAD:
        area_sts = {
            str(i)
            for i in (
                await db.execute(select(STS.id).where(STS.area_id == user.area_id))
            ).scalars().all()
        }
        return [b for b in await sts_ops.city_sts_board(db) if b["id"] in area_sts]
    return await sts_ops.city_sts_board(db)
