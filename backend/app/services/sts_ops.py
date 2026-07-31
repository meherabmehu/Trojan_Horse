"""STS state management: load accounting, fill snapshots and live dashboard data."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.forecasting import Forecast, Observation, forecaster
from app.core.config import settings
from app.core.realtime import hub
from app.models.enums import (
    RequestStatus,
    Severity,
    TripStatus,
    VanStatus,
)
from app.models.house import House
from app.models.operations import PickupRequest, TruckRequest, VanTrip
from app.models.sts import STS, STSFillSnapshot
from app.models.van import Van
from app.services.policies import CapacityGuard, dec
from app.services.sql_compat import as_utc


async def snapshot(db: AsyncSession, sts: STS, inflow_rate: float = 0.0) -> STSFillSnapshot:
    snap = STSFillSnapshot(
        sts_id=sts.id,
        load_kg=sts.current_load_kg,
        fill_pct=sts.fill_pct,
        inflow_rate_kg_h=inflow_rate,
    )
    db.add(snap)
    return snap


async def add_to_sts(db: AsyncSession, *, sts: STS, kg: float, source: str = "") -> float:
    """Add confirmed waste to a station, guarding its capacity."""
    new_load = CapacityGuard.check_sts(sts, kg)
    sts.current_load_kg = dec(new_load)
    await snapshot(db, sts)
    await db.flush()

    payload = {
        "sts_id": str(sts.id),
        "code": sts.code,
        "current_load_kg": new_load,
        "capacity_kg": float(sts.capacity_kg),
        "fill_pct": sts.fill_pct,
        "source": source,
    }
    await hub.publish(f"sts:{sts.id}", "sts.load_changed", payload)
    await hub.publish("city", "sts.load_changed", payload)

    if sts.fill_pct >= sts.fill_threshold_pct:
        await hub.publish_many(
            [f"sts:{sts.id}", f"area:{sts.area_id}", "city"],
            "sts.threshold_reached",
            {**payload, "threshold_pct": sts.fill_threshold_pct},
        )
    return new_load


async def remove_from_sts(db: AsyncSession, *, sts: STS, kg: float) -> float:
    new_load = max(0.0, float(sts.current_load_kg) - kg)
    sts.current_load_kg = dec(new_load)
    sts.last_emptied_at = datetime.now(timezone.utc)
    await snapshot(db, sts)
    await db.flush()

    payload = {
        "sts_id": str(sts.id),
        "code": sts.code,
        "current_load_kg": new_load,
        "capacity_kg": float(sts.capacity_kg),
        "fill_pct": sts.fill_pct,
    }
    await hub.publish(f"sts:{sts.id}", "sts.load_changed", payload)
    await hub.publish("city", "sts.load_changed", payload)
    return new_load


async def build_forecast(db: AsyncSession, sts: STS, *, hours_back: int = 24) -> Forecast:
    since = datetime.now(timezone.utc) - timedelta(hours=hours_back)
    rows = (
        await db.execute(
            select(STSFillSnapshot.captured_at, STSFillSnapshot.load_kg)
            .where(STSFillSnapshot.sts_id == sts.id, STSFillSnapshot.captured_at >= since)
            .order_by(STSFillSnapshot.captured_at.asc())
        )
    ).all()
    observations = [Observation(at=as_utc(r[0]), load_kg=float(r[1])) for r in rows]
    return forecaster.forecast(
        observations,
        capacity_kg=float(sts.capacity_kg),
        current_load_kg=float(sts.current_load_kg),
        threshold_pct=sts.fill_threshold_pct,
    )


async def live_state(db: AsyncSession, sts: STS) -> dict:
    """Everything the STS control room shows, computed in one round-trip each."""
    waiting = (
        await db.execute(
            select(func.count(PickupRequest.id))
            .join(House, House.id == PickupRequest.house_id)
            .where(
                House.area_id == sts.area_id,
                PickupRequest.status == RequestStatus.PENDING,
            )
        )
    ).scalar_one()

    van_counts = dict(
        (
            await db.execute(
                select(Van.status, func.count(Van.id))
                .where(Van.sts_id == sts.id)
                .group_by(Van.status)
            )
        ).all()
    )

    incoming = (
        await db.execute(
            select(func.coalesce(func.sum(VanTrip.collected_kg), 0)).where(
                VanTrip.sts_id == sts.id,
                VanTrip.status.in_([TripStatus.ACTIVE, TripStatus.RETURNING,
                                    TripStatus.AWAITING_CONFIRMATION]),
            )
        )
    ).scalar_one()

    open_request = (
        await db.execute(
            select(func.count(TruckRequest.id)).where(
                TruckRequest.sts_id == sts.id,
                TruckRequest.status.in_([RequestStatus.PENDING, RequestStatus.CLAIMED]),
            )
        )
    ).scalar_one()

    forecast = await build_forecast(db, sts)

    return {
        "id": sts.id,
        "name": sts.name,
        "code": sts.code,
        "area_id": sts.area_id,
        "manager_id": sts.manager_id,
        "capacity_kg": float(sts.capacity_kg),
        "current_load_kg": float(sts.current_load_kg),
        "fill_pct": sts.fill_pct,
        "available_kg": sts.available_kg,
        "lat": float(sts.lat),
        "lng": float(sts.lng),
        "fill_threshold_pct": sts.fill_threshold_pct,
        "last_emptied_at": sts.last_emptied_at,
        "waiting_houses": int(waiting or 0),
        "vans_collecting": int(van_counts.get(VanStatus.COLLECTING, 0)),
        "vans_returning": int(van_counts.get(VanStatus.RETURNING, 0))
        + int(van_counts.get(VanStatus.UNLOADING, 0)),
        "vans_idle": int(van_counts.get(VanStatus.IDLE, 0)),
        "incoming_kg": float(incoming or 0),
        "open_truck_request": bool(open_request),
        "projected_full_at": forecast.full_at,
        "projected_minutes": forecast.minutes_to_full,
    }


async def vans_board(db: AsyncSession, sts_id: uuid.UUID) -> list[dict]:
    """Live van board: who is out, who is coming back, how much they carry."""
    from app.models.user import User

    rows = (
        await db.execute(
            select(Van, User.full_name)
            .outerjoin(User, User.id == Van.driver_id)
            .where(Van.sts_id == sts_id)
            .order_by(Van.reg_number)
        )
    ).all()

    trip_rows = dict(
        (
            await db.execute(
                select(VanTrip.van_id, func.coalesce(func.sum(VanTrip.collected_kg), 0))
                .where(
                    VanTrip.sts_id == sts_id,
                    VanTrip.status.in_([TripStatus.ACTIVE, TripStatus.RETURNING]),
                )
                .group_by(VanTrip.van_id)
            )
        ).all()
    )

    from datetime import date as _date

    today = _date.today()
    return [
        {
            "id": van.id,
            "reg_number": van.reg_number,
            "sts_id": van.sts_id,
            "driver_id": van.driver_id,
            "driver_name": name,
            "capacity_kg": float(van.capacity_kg),
            "current_load_kg": float(van.current_load_kg),
            "load_pct": van.load_pct,
            "available_kg": van.available_kg,
            "status": van.status,
            "trips_today": van.trips_today if van.trips_date == today else 0,
            "trips_remaining": van.trips_remaining(today),
            "fuel_per_km_empty": van.fuel_per_km_empty,
            "fuel_per_km_full": van.fuel_per_km_full,
            "lat": float(van.lat) if van.lat is not None else None,
            "lng": float(van.lng) if van.lng is not None else None,
            "trip_collected_kg": float(trip_rows.get(van.id, 0) or 0),
        }
        for van, name in rows
    ]


async def waiting_houses(db: AsyncSession, sts: STS, limit: int = 50) -> list[dict]:
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(PickupRequest, House)
            .join(House, House.id == PickupRequest.house_id)
            .where(
                House.area_id == sts.area_id,
                PickupRequest.status.in_([RequestStatus.PENDING, RequestStatus.CLAIMED]),
            )
            .order_by(PickupRequest.requested_at.asc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "request_id": str(req.id),
            "house_id": str(house.id),
            "house_code": house.house_code,
            "address": house.address,
            "lat": float(house.lat),
            "lng": float(house.lng),
            "est_kg": float(req.est_kg),
            "priority": str(req.priority),
            "status": str(req.status),
            "wait_hours": round((now - as_utc(req.requested_at)).total_seconds() / 3600, 2),
            "overdue": (now - as_utc(req.requested_at)).total_seconds() / 3600
            > settings.PICKUP_SLA_HOURS,
        }
        for req, house in rows
    ]


async def city_sts_board(db: AsyncSession) -> list[dict]:
    """Every STS in the city, ranked by urgency — the landfill manager's view."""
    stations = (await db.execute(select(STS).order_by(STS.code))).scalars().all()
    open_reqs = dict(
        (
            await db.execute(
                select(TruckRequest.sts_id, func.count(TruckRequest.id))
                .where(TruckRequest.status.in_([RequestStatus.PENDING, RequestStatus.CLAIMED]))
                .group_by(TruckRequest.sts_id)
            )
        ).all()
    )

    board: list[dict] = []
    for sts in stations:
        forecast = await build_forecast(db, sts)
        urgency = sts.fill_pct
        if forecast.minutes_to_full is not None:
            urgency += max(0.0, 60.0 - forecast.minutes_to_full / 10.0)
        if open_reqs.get(sts.id):
            urgency += 25
        board.append(
            {
                "id": str(sts.id),
                "name": sts.name,
                "code": sts.code,
                "area_id": str(sts.area_id),
                "capacity_kg": float(sts.capacity_kg),
                "current_load_kg": float(sts.current_load_kg),
                "fill_pct": sts.fill_pct,
                "fill_threshold_pct": sts.fill_threshold_pct,
                "lat": float(sts.lat),
                "lng": float(sts.lng),
                "last_emptied_at": sts.last_emptied_at,
                "pending_request": bool(open_reqs.get(sts.id)),
                "inflow_rate_kg_h": forecast.inflow_rate_kg_h,
                "projected_minutes": forecast.minutes_to_full,
                "projected_full_at": forecast.full_at,
                "advice": forecast.advice,
                "urgency": round(urgency, 2),
                "severity": _severity_for(sts.fill_pct, forecast.minutes_to_full),
            }
        )
    board.sort(key=lambda s: -s["urgency"])
    return board


def _severity_for(fill_pct: float, minutes_to_full: int | None) -> str:
    if fill_pct >= 95 or (minutes_to_full is not None and minutes_to_full <= 45):
        return str(Severity.CRITICAL)
    if fill_pct >= 80 or (minutes_to_full is not None and minutes_to_full <= 120):
        return str(Severity.HIGH)
    if fill_pct >= 60:
        return str(Severity.MEDIUM)
    return str(Severity.LOW)
