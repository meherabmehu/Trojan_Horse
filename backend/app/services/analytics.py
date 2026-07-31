"""KPI aggregation and the compiler behind natural-language analytics.

Every metric here is computed from real rows — nothing is mocked.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Select, and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.nl_analytics import METRIC_LABELS, QueryIntent
from app.core.config import settings
from app.models.area import Area
from app.models.enums import (
    RequestStatus,
    TripStatus,
    TruckTripStatus,
    VanStatus,
)
from app.models.house import House
from app.models.intelligence import Anomaly, Complaint
from app.models.landfill import Truck
from app.models.operations import (
    Collection,
    PickupRequest,
    TruckRequest,
    TruckTrip,
    VanTrip,
)
from app.models.sts import STS
from app.models.user import User
from app.models.van import Van
from app.optimization.fuel import cost_bdt
from app.services.sql_compat import day_of, hour_of, hours_between


def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


# ---------------------------------------------------------------------------
# Executive KPI summary
# ---------------------------------------------------------------------------

async def kpi_summary(
    db: AsyncSession, *, days: int = 30, area_id: uuid.UUID | None = None
) -> dict[str, Any]:
    since = _since(days)

    coll_stmt = select(
        func.coalesce(func.sum(Collection.logged_kg), 0),
        func.count(Collection.id),
    ).where(Collection.collected_at >= since)
    if area_id:
        coll_stmt = coll_stmt.join(House, House.id == Collection.house_id).where(
            House.area_id == area_id
        )
    total_kg, collection_count = (await db.execute(coll_stmt)).one()

    wait_stmt = select(
        func.avg(hours_between(db, PickupRequest.completed_at, PickupRequest.requested_at))
    ).where(
        PickupRequest.completed_at.is_not(None),
        PickupRequest.requested_at >= since,
    )
    if area_id:
        wait_stmt = wait_stmt.where(PickupRequest.area_id == area_id)
    avg_wait = (await db.execute(wait_stmt)).scalar_one_or_none() or 0.0

    pending_stmt = select(func.count(PickupRequest.id)).where(
        PickupRequest.status == RequestStatus.PENDING
    )
    if area_id:
        pending_stmt = pending_stmt.where(PickupRequest.area_id == area_id)
    pending = (await db.execute(pending_stmt)).scalar_one()

    overdue_stmt = select(func.count(PickupRequest.id)).where(
        PickupRequest.status == RequestStatus.PENDING,
        PickupRequest.requested_at
        < datetime.now(timezone.utc) - timedelta(hours=settings.PICKUP_SLA_HOURS),
    )
    if area_id:
        overdue_stmt = overdue_stmt.where(PickupRequest.area_id == area_id)
    overdue = (await db.execute(overdue_stmt)).scalar_one()

    trips_fuel = (
        await db.execute(
            select(
                func.coalesce(func.sum(TruckTrip.fuel_litres), 0),
                func.count(TruckTrip.id),
                func.coalesce(func.sum(TruckTrip.loaded_kg), 0),
                func.coalesce(func.sum(TruckTrip.received_kg), 0),
                func.coalesce(func.avg(TruckTrip.duration_hours), 0),
            ).where(
                TruckTrip.dispatched_at >= since,
                TruckTrip.status == TruckTripStatus.COMPLETED,
            )
        )
    ).one()
    fuel_litres, truck_trips, hauled_kg, received_kg, avg_duration = trips_fuel

    van_fuel = (
        await db.execute(
            select(func.coalesce(func.sum(VanTrip.fuel_litres), 0)).where(
                VanTrip.started_at >= since
            )
        )
    ).scalar_one()

    flagged = (
        await db.execute(
            select(func.count(VanTrip.id)).where(
                VanTrip.started_at >= since, VanTrip.is_flagged.is_(True)
            )
        )
    ).scalar_one()

    open_anomalies = (
        await db.execute(
            select(func.count(Anomaly.id)).where(Anomaly.is_resolved.is_(False))
        )
    ).scalar_one()

    active_vans = (
        await db.execute(
            select(func.count(Van.id)).where(
                Van.status.in_([VanStatus.COLLECTING, VanStatus.RETURNING, VanStatus.UNLOADING])
            )
        )
    ).scalar_one()

    truck_util = (
        await db.execute(
            select(
                func.coalesce(
                    func.avg(
                        case(
                            (Truck.capacity_kg > 0, TruckTrip.loaded_kg * 100.0 / Truck.capacity_kg),
                            else_=0,
                        )
                    ),
                    0,
                )
            )
            .select_from(TruckTrip)
            .join(Truck, Truck.id == TruckTrip.truck_id)
            .where(TruckTrip.dispatched_at >= since, TruckTrip.status == TruckTripStatus.COMPLETED)
        )
    ).scalar_one()

    stations = (await db.execute(select(STS))).scalars().all()
    near_full = sum(1 for s in stations if s.fill_pct >= s.fill_threshold_pct)
    avg_fill = round(sum(s.fill_pct for s in stations) / len(stations), 2) if stations else 0.0

    total_fuel = float(fuel_litres or 0) + float(van_fuel or 0)
    leakage = max(0.0, float(hauled_kg or 0) - float(received_kg or 0))

    return {
        "window_days": days,
        "total_waste_kg": round(float(total_kg or 0), 2),
        "total_waste_tonnes": round(float(total_kg or 0) / 1000, 2),
        "collections": int(collection_count or 0),
        "avg_wait_hours": round(float(avg_wait or 0), 2),
        "pending_requests": int(pending or 0),
        "overdue_requests": int(overdue or 0),
        "truck_trips": int(truck_trips or 0),
        "hauled_kg": round(float(hauled_kg or 0), 2),
        "received_kg": round(float(received_kg or 0), 2),
        "leakage_kg": round(leakage, 2),
        "leakage_pct": round(leakage / float(hauled_kg) * 100, 2) if hauled_kg else 0.0,
        "fuel_litres": round(total_fuel, 2),
        "fuel_cost_bdt": cost_bdt(total_fuel),
        "fuel_per_tonne": (
            round(total_fuel / (float(total_kg or 0) / 1000), 3) if total_kg else 0.0
        ),
        "avg_trip_hours": round(float(avg_duration or 0), 2),
        "truck_utilisation_pct": round(float(truck_util or 0), 2),
        "flagged_trips": int(flagged or 0),
        "open_anomalies": int(open_anomalies or 0),
        "active_vans": int(active_vans or 0),
        "stations": len(stations),
        "stations_near_full": near_full,
        "avg_sts_fill_pct": avg_fill,
    }


async def timeseries(
    db: AsyncSession, *, days: int = 30, area_id: uuid.UUID | None = None
) -> list[dict]:
    """Daily collected weight, collection count and average wait."""
    since = _since(days)
    day = day_of(db, Collection.collected_at).label("day")
    stmt = (
        select(day, func.sum(Collection.logged_kg), func.count(Collection.id))
        .where(Collection.collected_at >= since)
        .group_by(day)
        .order_by(day)
    )
    if area_id:
        stmt = stmt.join(House, House.id == Collection.house_id).where(House.area_id == area_id)
    rows = (await db.execute(stmt)).all()

    wday = day_of(db, PickupRequest.completed_at).label("day")
    wstmt = (
        select(
            wday,
            func.avg(hours_between(db, PickupRequest.completed_at, PickupRequest.requested_at)),
        )
        .where(PickupRequest.completed_at.is_not(None), PickupRequest.completed_at >= since)
        .group_by(wday)
    )
    if area_id:
        wstmt = wstmt.where(PickupRequest.area_id == area_id)
    waits = {str(r[0]): round(float(r[1] or 0), 2) for r in (await db.execute(wstmt)).all()}

    return [
        {
            "day": str(r[0]),
            "kg": round(float(r[1] or 0), 2),
            "collections": int(r[2] or 0),
            "avg_wait_hours": waits.get(str(r[0]), 0.0),
        }
        for r in rows
    ]


async def area_breakdown(db: AsyncSession, *, days: int = 30) -> list[dict]:
    since = _since(days)
    rows = (
        await db.execute(
            select(
                Area.id,
                Area.name,
                Area.code,
                func.coalesce(func.sum(Collection.logged_kg), 0),
                func.count(Collection.id),
            )
            .select_from(Area)
            .outerjoin(House, House.area_id == Area.id)
            .outerjoin(
                Collection,
                and_(Collection.house_id == House.id, Collection.collected_at >= since),
            )
            .group_by(Area.id, Area.name, Area.code)
            .order_by(func.coalesce(func.sum(Collection.logged_kg), 0).desc())
        )
    ).all()
    return [
        {
            "area_id": str(r[0]),
            "name": r[1],
            "code": r[2],
            "kg": round(float(r[3] or 0), 2),
            "collections": int(r[4] or 0),
        }
        for r in rows
    ]


async def hourly_pattern(db: AsyncSession, *, days: int = 14) -> list[dict]:
    since = _since(days)
    hour = hour_of(db, Collection.collected_at).label("hour")
    rows = (
        await db.execute(
            select(hour, func.count(Collection.id), func.coalesce(func.sum(Collection.logged_kg), 0))
            .where(Collection.collected_at >= since)
            .group_by(hour)
            .order_by(hour)
        )
    ).all()
    by_hour = {int(r[0]): (int(r[1]), float(r[2] or 0)) for r in rows}
    return [
        {"hour": h, "collections": by_hour.get(h, (0, 0.0))[0], "kg": round(by_hour.get(h, (0, 0.0))[1], 2)}
        for h in range(24)
    ]


# ---------------------------------------------------------------------------
# Intent compiler — the *only* place NL questions become SQL
# ---------------------------------------------------------------------------

async def run_intent(db: AsyncSession, intent: QueryIntent) -> list[dict]:
    """Compile a validated intent into a parameterised query and execute it.

    The language model never supplies SQL; it only chooses from the fixed
    metric/dimension vocabulary handled below.
    """
    since = _since(intent.days)
    metric, dim = intent.metric, intent.dimension

    # ---- metric expression + base table -------------------------------
    if metric in ("total_waste_kg", "collection_count"):
        agg = (
            func.coalesce(func.sum(Collection.logged_kg), 0)
            if metric == "total_waste_kg"
            else func.count(Collection.id)
        )
        stmt = select(agg.label("value")).where(Collection.collected_at >= since)
        stmt = _group_collections(db, stmt, dim)

    elif metric == "avg_wait_hours":
        agg = func.coalesce(
            func.avg(hours_between(db, PickupRequest.completed_at, PickupRequest.requested_at)), 0
        )
        stmt = select(agg.label("value")).where(
            PickupRequest.completed_at.is_not(None), PickupRequest.requested_at >= since
        )
        stmt = _group_requests(db, stmt, dim)

    elif metric == "missed_pickups":
        stmt = select(func.count(PickupRequest.id).label("value")).where(
            PickupRequest.requested_at >= since,
            PickupRequest.status.in_([RequestStatus.EXPIRED, RequestStatus.CANCELLED]),
        )
        stmt = _group_requests(db, stmt, dim)

    elif metric in ("fuel_litres", "fuel_cost_bdt"):
        stmt = select(func.coalesce(func.sum(TruckTrip.fuel_litres), 0).label("value")).where(
            TruckTrip.dispatched_at >= since
        )
        stmt = _group_truck_trips(db, stmt, dim)

    elif metric == "truck_utilisation_pct":
        stmt = (
            select(
                func.coalesce(
                    func.avg(
                        case(
                            (Truck.capacity_kg > 0, TruckTrip.loaded_kg * 100.0 / Truck.capacity_kg),
                            else_=0,
                        )
                    ),
                    0,
                ).label("value")
            )
            .select_from(TruckTrip)
            .join(Truck, Truck.id == TruckTrip.truck_id)
            .where(TruckTrip.dispatched_at >= since)
        )
        stmt = _group_truck_trips(db, stmt, dim, joined=True)

    elif metric == "trips_completed":
        stmt = select(func.count(TruckTrip.id).label("value")).where(
            TruckTrip.dispatched_at >= since, TruckTrip.status == TruckTripStatus.COMPLETED
        )
        stmt = _group_truck_trips(db, stmt, dim)

    elif metric == "leakage_kg":
        stmt = select(
            func.coalesce(
                func.sum(TruckTrip.loaded_kg - func.coalesce(TruckTrip.received_kg, 0)), 0
            ).label("value")
        ).where(TruckTrip.dispatched_at >= since, TruckTrip.received_kg.is_not(None))
        stmt = _group_truck_trips(db, stmt, dim)

    elif metric == "anomaly_count":
        stmt = select(func.count(Anomaly.id).label("value")).where(Anomaly.detected_at >= since)
        if dim == "area":
            stmt = stmt.join(Area, Area.id == Anomaly.area_id).add_columns(
                Area.name.label("label")
            ).group_by(Area.name)
        elif dim == "day":
            d = day_of(db, Anomaly.detected_at)
            stmt = stmt.add_columns(d.label("label")).group_by(d)

    elif metric == "sts_overflow_events":
        stmt = select(func.count(TruckRequest.id).label("value")).where(
            TruckRequest.requested_at >= since, TruckRequest.sts_fill_pct >= 95
        )
        if dim in ("sts", "area"):
            stmt = stmt.join(STS, STS.id == TruckRequest.sts_id)
            if dim == "sts":
                stmt = stmt.add_columns(STS.code.label("label")).group_by(STS.code)
            else:
                stmt = (
                    stmt.join(Area, Area.id == STS.area_id)
                    .add_columns(Area.name.label("label"))
                    .group_by(Area.name)
                )
        elif dim == "day":
            d = day_of(db, TruckRequest.requested_at)
            stmt = stmt.add_columns(d.label("label")).group_by(d)

    elif metric == "active_vans":
        stmt = select(func.count(Van.id).label("value")).where(
            Van.status.in_([VanStatus.COLLECTING, VanStatus.RETURNING])
        )
        if dim == "sts":
            stmt = (
                stmt.join(STS, STS.id == Van.sts_id)
                .add_columns(STS.code.label("label"))
                .group_by(STS.code)
            )
    else:  # pragma: no cover - guarded by QueryIntent.sanitised()
        return []

    # ---- ordering -------------------------------------------------------
    if dim in ("day", "hour"):
        stmt = stmt.order_by("label")
    elif dim != "none":
        stmt = stmt.order_by(
            func.coalesce(*[]) if False else (
                stmt.selected_columns.value.asc()
                if intent.order == "asc"
                else stmt.selected_columns.value.desc()
            )
        )
    stmt = stmt.limit(intent.limit if dim != "none" else 1)

    rows = (await db.execute(stmt)).all()
    out: list[dict] = []
    for r in rows:
        mapping = r._mapping
        value = float(mapping.get("value") or 0)
        if metric == "fuel_cost_bdt":
            value = cost_bdt(value)
        out.append(
            {
                "label": str(mapping.get("label", METRIC_LABELS[metric]))
                if dim != "none"
                else "Total",
                "value": round(value, 2),
            }
        )
    return out


def _group_collections(db: AsyncSession, stmt: Select, dim: str) -> Select:
    if dim == "area":
        return (
            stmt.join(House, House.id == Collection.house_id)
            .join(Area, Area.id == House.area_id)
            .add_columns(Area.name.label("label"))
            .group_by(Area.name)
        )
    if dim == "sts":
        return (
            stmt.join(VanTrip, VanTrip.id == Collection.van_trip_id)
            .join(STS, STS.id == VanTrip.sts_id)
            .add_columns(STS.code.label("label"))
            .group_by(STS.code)
        )
    if dim == "van":
        return (
            stmt.join(VanTrip, VanTrip.id == Collection.van_trip_id)
            .join(Van, Van.id == VanTrip.van_id)
            .add_columns(Van.reg_number.label("label"))
            .group_by(Van.reg_number)
        )
    if dim == "day":
        d = day_of(db, Collection.collected_at)
        return stmt.add_columns(d.label("label")).group_by(d)
    if dim == "hour":
        h = hour_of(db, Collection.collected_at)
        return stmt.add_columns(h.label("label")).group_by(h)
    if dim == "waste_category":
        return stmt.add_columns(Collection.category.label("label")).group_by(Collection.category)
    return stmt


def _group_requests(db: AsyncSession, stmt: Select, dim: str) -> Select:
    if dim == "area":
        return (
            stmt.join(Area, Area.id == PickupRequest.area_id)
            .add_columns(Area.name.label("label"))
            .group_by(Area.name)
        )
    if dim == "sts":
        return (
            stmt.join(STS, STS.id == PickupRequest.sts_id)
            .add_columns(STS.code.label("label"))
            .group_by(STS.code)
        )
    if dim == "day":
        d = day_of(db, PickupRequest.requested_at)
        return stmt.add_columns(d.label("label")).group_by(d)
    if dim == "hour":
        h = hour_of(db, PickupRequest.requested_at)
        return stmt.add_columns(h.label("label")).group_by(h)
    return stmt


def _group_truck_trips(db: AsyncSession, stmt: Select, dim: str, joined: bool = False) -> Select:
    if dim == "truck":
        if not joined:
            stmt = stmt.join(Truck, Truck.id == TruckTrip.truck_id)
        return stmt.add_columns(Truck.reg_number.label("label")).group_by(Truck.reg_number)
    if dim == "sts":
        return (
            stmt.join(STS, STS.id == TruckTrip.sts_id)
            .add_columns(STS.code.label("label"))
            .group_by(STS.code)
        )
    if dim == "area":
        return (
            stmt.join(STS, STS.id == TruckTrip.sts_id)
            .join(Area, Area.id == STS.area_id)
            .add_columns(Area.name.label("label"))
            .group_by(Area.name)
        )
    if dim == "day":
        d = day_of(db, TruckTrip.dispatched_at)
        return stmt.add_columns(d.label("label")).group_by(d)
    return stmt


# ---------------------------------------------------------------------------
# Leaderboards
# ---------------------------------------------------------------------------

async def driver_leaderboard(db: AsyncSession, *, days: int = 30, limit: int = 10) -> list[dict]:
    since = _since(days)
    rows = (
        await db.execute(
            select(
                User.id,
                User.full_name,
                User.trust_score,
                func.count(VanTrip.id),
                func.coalesce(func.sum(VanTrip.confirmed_kg), 0),
                func.sum(case((VanTrip.is_flagged.is_(True), 1), else_=0)),
            )
            .select_from(VanTrip)
            .join(User, User.id == VanTrip.driver_id)
            .where(VanTrip.started_at >= since)
            .group_by(User.id, User.full_name, User.trust_score)
            .order_by(func.coalesce(func.sum(VanTrip.confirmed_kg), 0).desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "driver_id": str(r[0]),
            "name": r[1],
            "trust_score": round(float(r[2]), 1),
            "trips": int(r[3]),
            "kg": round(float(r[4] or 0), 2),
            "flagged": int(r[5] or 0),
        }
        for r in rows
    ]


async def complaint_stats(db: AsyncSession, *, days: int = 30) -> dict[str, Any]:
    since = _since(days)
    by_cat = (
        await db.execute(
            select(Complaint.category, func.count(Complaint.id))
            .where(Complaint.created_at >= since)
            .group_by(Complaint.category)
        )
    ).all()
    by_status = (
        await db.execute(
            select(Complaint.status, func.count(Complaint.id))
            .where(Complaint.created_at >= since)
            .group_by(Complaint.status)
        )
    ).all()
    return {
        "by_category": [{"label": str(c), "value": int(n)} for c, n in by_cat],
        "by_status": [{"label": str(s), "value": int(n)} for s, n in by_status],
        "total": sum(int(n) for _, n in by_cat),
    }
