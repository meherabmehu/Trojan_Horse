"""Chapter 2 of the problem statement: House -> Van -> STS.

Covers pickup requests, the driver queue, weight logging with capacity and
trip guards, instant citizen notification, and STS reconciliation with
variance flagging.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.anomaly import detector, explain_anomaly
from app.core.config import settings
from app.core.errors import (
    Conflict,
    DuplicateRequest,
    InvalidStateTransition,
    NotFound,
)
from app.core.realtime import hub
from app.models.enums import (
    AnomalyType,
    CustodyStage,
    Priority,
    RequestStatus,
    Severity,
    TripStatus,
    UserRole,
    VanStatus,
    WasteCategory,
)
from app.models.house import House
from app.models.intelligence import Anomaly
from app.models.operations import Collection, PickupRequest, VanTrip
from app.models.sts import STS
from app.models.user import User
from app.models.van import Van
from app.optimization.geo import road_distance_km
from app.optimization.route import Stop, VanRouteOptimizer
from app.services import custody, notifications
from app.services.policies import CapacityGuard, TripPolicy, dec
from app.services.sql_compat import as_utc
from app.services.sts_ops import add_to_sts

route_optimizer = VanRouteOptimizer()

OPEN_REQUEST_STATES = (RequestStatus.PENDING, RequestStatus.CLAIMED)


# ---------------------------------------------------------------------------
# Pickup requests
# ---------------------------------------------------------------------------

async def _nearest_sts_id(db: AsyncSession, house: House) -> uuid.UUID | None:
    rows = (
        await db.execute(select(STS.id, STS.lat, STS.lng).where(STS.area_id == house.area_id))
    ).all()
    if not rows:
        return None
    return min(
        rows,
        key=lambda r: road_distance_km(float(house.lat), float(house.lng), float(r[1]), float(r[2])),
    )[0]


async def _auto_priority(db: AsyncSession, house: House) -> Priority:
    """Requests from households that have waited longest start higher."""
    last = (
        await db.execute(
            select(func.max(Collection.collected_at)).where(Collection.house_id == house.id)
        )
    ).scalar_one_or_none()
    if last is None:
        return Priority.NORMAL
    hours = (datetime.now(timezone.utc) - as_utc(last)).total_seconds() / 3600
    if hours > 72:
        return Priority.URGENT
    if hours > 36:
        return Priority.HIGH
    return Priority.NORMAL


async def create_request(
    db: AsyncSession,
    *,
    user: User,
    house_id: uuid.UUID | None,
    est_kg: float,
    category: WasteCategory,
    note: str | None,
) -> PickupRequest:
    if house_id is None:
        house_id = (
            await db.execute(select(House.id).where(House.owner_id == user.id).limit(1))
        ).scalar_one_or_none()
        if house_id is None:
            raise NotFound("No house is registered to your account")

    house = await db.get(House, house_id)
    if house is None:
        raise NotFound("House not found")
    if user.role == UserRole.HOUSE_OWNER and house.owner_id != user.id:
        raise Conflict("You can only request a pickup for your own house")

    existing = (
        await db.execute(
            select(PickupRequest.id).where(
                PickupRequest.house_id == house_id,
                PickupRequest.status.in_(OPEN_REQUEST_STATES),
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise DuplicateRequest(
            "This house already has an open pickup request",
            details={"request_id": str(existing)},
        )

    req = PickupRequest(
        house_id=house.id,
        area_id=house.area_id,
        sts_id=await _nearest_sts_id(db, house),
        est_kg=dec(est_kg or float(house.avg_daily_kg)),
        category=category,
        note=note,
        priority=await _auto_priority(db, house),
        status=RequestStatus.PENDING,
    )
    db.add(req)
    await db.flush()

    await custody.append_event(
        db,
        chain_id=req.id,
        stage=CustodyStage.HOUSE_REQUEST,
        entity_type="pickup_request",
        entity_id=req.id,
        actor_id=user.id,
        kg_delta=float(req.est_kg),
        lat=float(house.lat),
        lng=float(house.lng),
        payload={"house_code": house.house_code, "category": str(category)},
    )

    payload = {
        "id": str(req.id),
        "house_id": str(house.id),
        "house_code": house.house_code,
        "address": house.address,
        "lat": float(house.lat),
        "lng": float(house.lng),
        "est_kg": float(req.est_kg),
        "priority": str(req.priority),
        "status": str(req.status),
        "requested_at": req.requested_at,
    }
    # Every driver in the area sees the new request immediately.
    await hub.publish(f"area:{house.area_id}", "request.created", payload)
    if req.sts_id:
        await hub.publish(f"sts:{req.sts_id}", "request.created", payload)
    return req


async def cancel_request(db: AsyncSession, *, user: User, request_id: uuid.UUID) -> PickupRequest:
    req = await db.get(PickupRequest, request_id)
    if req is None:
        raise NotFound("Request not found")
    if req.status != RequestStatus.PENDING:
        raise InvalidStateTransition(
            f"Only pending requests can be cancelled (this one is {req.status})"
        )
    req.status = RequestStatus.CANCELLED
    await db.flush()
    await hub.publish(f"area:{req.area_id}", "request.cancelled", {"id": str(req.id)})
    return req


# ---------------------------------------------------------------------------
# Driver queue — AI-ordered
# ---------------------------------------------------------------------------

async def driver_queue(
    db: AsyncSession, *, van: Van, limit: int = 40
) -> tuple[list[dict], dict]:
    """Pending requests in the van's area, ordered by the route optimiser."""
    sts = await db.get(STS, van.sts_id)
    rows = (
        await db.execute(
            select(PickupRequest, House)
            .join(House, House.id == PickupRequest.house_id)
            .where(
                PickupRequest.status == RequestStatus.PENDING,
                House.area_id == (sts.area_id if sts else None),
            )
            .order_by(PickupRequest.requested_at.asc())
            .limit(limit)
        )
    ).all()

    if not rows:
        return [], {"total_km": 0.0, "total_minutes": 0, "improvement_pct": 0.0, "deferred": 0}

    now = datetime.now(timezone.utc)
    stops = [
        Stop(
            id=req.id,
            lat=float(house.lat),
            lng=float(house.lng),
            est_kg=float(req.est_kg),
            priority=str(req.priority),
            wait_hours=max(0.0, (now - as_utc(req.requested_at)).total_seconds() / 3600),
            house_code=house.house_code,
        )
        for req, house in rows
    ]

    origin = (
        (float(van.lat), float(van.lng))
        if van.lat is not None and van.lng is not None
        else (float(sts.lat), float(sts.lng))
    )
    plan = route_optimizer.plan(
        stops,
        origin_lat=origin[0],
        origin_lng=origin[1],
        remaining_capacity_kg=van.available_kg,
        avg_speed_kmph=van.avg_speed_kmph,
        at=now,
    )

    by_id = {req.id: (req, house) for req, house in rows}
    items: list[dict] = []
    for ps in plan.stops:
        req, house = by_id[ps.stop.id]
        items.append(
            {
                **{
                    "id": req.id,
                    "house_id": req.house_id,
                    "area_id": req.area_id,
                    "sts_id": req.sts_id,
                    "status": req.status,
                    "priority": req.priority,
                    "category": req.category,
                    "est_kg": float(req.est_kg),
                    "note": req.note,
                    "claimed_by_van_id": req.claimed_by_van_id,
                    "requested_at": req.requested_at,
                    "claimed_at": req.claimed_at,
                    "completed_at": req.completed_at,
                    "wait_hours": round(ps.stop.wait_hours, 2),
                },
                "house_code": house.house_code,
                "address": house.address,
                "lat": float(house.lat),
                "lng": float(house.lng),
                "distance_km": ps.leg_km,
                "eta_minutes": ps.eta_minutes,
                "sequence": ps.sequence,
                "score": ps.score,
                "reason": ps.reason,
            }
        )

    meta = {
        "total_km": plan.total_km,
        "total_minutes": plan.total_minutes,
        "total_kg": round(plan.total_kg, 2),
        "improvement_pct": plan.improvement_pct,
        "deferred": len(plan.deferred),
        "capacity_kg": float(van.capacity_kg),
        "available_kg": van.available_kg,
    }
    return items, meta


# ---------------------------------------------------------------------------
# Trips and collections
# ---------------------------------------------------------------------------

async def _locked_van(db: AsyncSession, van_id: uuid.UUID) -> Van:
    """Fetch the van with a row lock so concurrent writes cannot race."""
    stmt = select(Van).where(Van.id == van_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    van = (await db.execute(stmt)).scalar_one_or_none()
    if van is None:
        raise NotFound("Van not found")
    return van


async def resolve_driver_van(db: AsyncSession, user: User, van_id: uuid.UUID | None) -> Van:
    if van_id is not None:
        return await _locked_van(db, van_id)
    vid = (
        await db.execute(select(Van.id).where(Van.driver_id == user.id).limit(1))
    ).scalar_one_or_none()
    if vid is None:
        raise NotFound("No van is assigned to you. Contact your area head.")
    return await _locked_van(db, vid)


async def active_trip(db: AsyncSession, van_id: uuid.UUID) -> VanTrip | None:
    return (
        await db.execute(
            select(VanTrip)
            .where(
                VanTrip.van_id == van_id,
                VanTrip.status.in_([TripStatus.ACTIVE, TripStatus.RETURNING]),
            )
            .options(selectinload(VanTrip.collections))
            .order_by(VanTrip.started_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def start_trip(db: AsyncSession, *, user: User, van: Van) -> VanTrip:
    existing = await active_trip(db, van.id)
    if existing:
        return existing

    today = date.today()
    trip_number = TripPolicy.register_trip(van, today)  # raises if limit reached

    trip = VanTrip(
        van_id=van.id,
        driver_id=user.id,
        sts_id=van.sts_id,
        trip_number=trip_number,
        status=TripStatus.ACTIVE,
    )
    van.status = VanStatus.COLLECTING
    db.add(trip)
    await db.flush()

    await hub.publish(
        f"sts:{van.sts_id}",
        "van.trip_started",
        {
            "van_id": str(van.id),
            "reg_number": van.reg_number,
            "trip_id": str(trip.id),
            "trip_number": trip_number,
            "status": str(van.status),
        },
    )
    return trip


async def collect(
    db: AsyncSession,
    *,
    user: User,
    van: Van,
    trip: VanTrip,
    house_id: uuid.UUID,
    logged_kg: float,
    request_id: uuid.UUID | None,
    category: WasteCategory,
    lat: float | None,
    lng: float | None,
) -> tuple[Collection, dict]:
    """Log a house collection. Enforces capacity; notifies the owner instantly."""
    house = await db.get(House, house_id)
    if house is None:
        raise NotFound("House not found")

    # Hard rule: the van can never exceed its capacity.
    new_load = CapacityGuard.check_van(van, logged_kg)

    req: PickupRequest | None = None
    if request_id:
        req = await db.get(PickupRequest, request_id)
        if req is None:
            raise NotFound("Pickup request not found")
        if req.status == RequestStatus.COMPLETED:
            raise InvalidStateTransition("That request has already been completed")
    else:
        req = (
            await db.execute(
                select(PickupRequest)
                .where(
                    PickupRequest.house_id == house_id,
                    PickupRequest.status.in_(OPEN_REQUEST_STATES),
                )
                .order_by(PickupRequest.requested_at.asc())
                .limit(1)
            )
        ).scalar_one_or_none()

    collection = Collection(
        van_trip_id=trip.id,
        house_id=house.id,
        request_id=req.id if req else None,
        logged_kg=dec(logged_kg),
        category=category,
        lat=dec(lat) if lat is not None else house.lat,
        lng=dec(lng) if lng is not None else house.lng,
    )
    db.add(collection)

    van.current_load_kg = dec(new_load)
    van.lat = dec(lat) if lat is not None else house.lat
    van.lng = dec(lng) if lng is not None else house.lng
    trip.collected_kg = dec(float(trip.collected_kg) + logged_kg)

    if req:
        req.status = RequestStatus.COMPLETED
        req.completed_at = datetime.now(timezone.utc)
        req.claimed_by_van_id = van.id
        req.claimed_by_trip_id = trip.id
        if req.claimed_at is None:
            req.claimed_at = req.completed_at

    await db.flush()

    chain = req.id if req else collection.id
    await custody.append_event(
        db,
        chain_id=chain,
        stage=CustodyStage.VAN_COLLECT,
        entity_type="collection",
        entity_id=collection.id,
        actor_id=user.id,
        kg_delta=logged_kg,
        lat=float(collection.lat) if collection.lat is not None else None,
        lng=float(collection.lng) if collection.lng is not None else None,
        payload={
            "house_code": house.house_code,
            "van": van.reg_number,
            "trip_id": str(trip.id),
        },
    )

    # The house owner is told immediately — "simple and immediate".
    if house.owner_id:
        when = collection.collected_at or datetime.now(timezone.utc)
        await notifications.notify(
            db,
            user_id=house.owner_id,
            title="Waste collected",
            body=(
                f"{logged_kg:.1f} kg collected from {house.house_code} by van "
                f"{van.reg_number} at {when.strftime('%I:%M %p').lstrip('0')}."
            ),
            topic="pickup",
            severity=Severity.INFO,
            data={
                "collection_id": str(collection.id),
                "logged_kg": logged_kg,
                "van": van.reg_number,
                "house_code": house.house_code,
            },
        )
        await hub.publish(
            f"house:{house.id}",
            "pickup.confirmed",
            {"collection_id": str(collection.id), "logged_kg": logged_kg, "van": van.reg_number},
        )

    live = {
        "van_id": str(van.id),
        "reg_number": van.reg_number,
        "current_load_kg": float(van.current_load_kg),
        "capacity_kg": float(van.capacity_kg),
        "load_pct": van.load_pct,
        "trip_collected_kg": float(trip.collected_kg),
        "stops": len(trip.collections) if trip.collections else 0,
    }
    await hub.publish(f"sts:{van.sts_id}", "van.load_changed", live)
    await hub.publish(f"area:{house.area_id}", "request.completed", {"id": str(req.id) if req else None})

    # Background volume-anomaly check against this household's history.
    await _check_volume_anomaly(db, house=house, logged_kg=logged_kg, collection=collection, van=van)

    return collection, {
        "van_load_kg": float(van.current_load_kg),
        "van_capacity_kg": float(van.capacity_kg),
        "remaining_capacity_kg": van.available_kg,
        "trip_collected_kg": float(trip.collected_kg),
        "load_pct": van.load_pct,
    }


async def _check_volume_anomaly(
    db: AsyncSession, *, house: House, logged_kg: float, collection: Collection, van: Van
) -> None:
    history = [
        float(v)
        for v in (
            await db.execute(
                select(Collection.logged_kg)
                .where(Collection.house_id == house.id, Collection.id != collection.id)
                .order_by(Collection.collected_at.desc())
                .limit(30)
            )
        )
        .scalars()
        .all()
    ]
    if len(history) < 6:
        return

    verdict = detector.check_volume(logged_kg, history, label="Collection")
    if not verdict.is_anomaly:
        return

    explanation, recommendation, source = await explain_anomaly(
        verdict,
        AnomalyType.UNUSUAL_VOLUME,
        context=f"House {house.house_code}, collected by van {van.reg_number}",
    )
    anomaly = Anomaly(
        type=AnomalyType.UNUSUAL_VOLUME,
        severity=verdict.severity,
        entity_type="collection",
        entity_id=collection.id,
        area_id=house.area_id,
        title=verdict.title,
        detail=verdict.detail,
        expected_value=dec(verdict.expected),
        observed_value=dec(verdict.observed),
        z_score=verdict.z_score,
        ai_explanation=explanation,
        ai_recommendation=recommendation,
        ai_source=source,
    )
    db.add(anomaly)
    await db.flush()
    await hub.publish(
        f"area:{house.area_id}",
        "anomaly.detected",
        {
            "id": str(anomaly.id),
            "type": str(anomaly.type),
            "severity": str(anomaly.severity),
            "title": anomaly.title,
        },
    )


async def return_to_sts(db: AsyncSession, *, van: Van, trip: VanTrip) -> VanTrip:
    if trip.status not in (TripStatus.ACTIVE, TripStatus.RETURNING):
        raise InvalidStateTransition(f"Trip is {trip.status} and cannot be returned")

    sts = await db.get(STS, van.sts_id)
    if sts and van.lat is not None and van.lng is not None:
        trip.distance_km = round(
            trip.distance_km
            + road_distance_km(float(van.lat), float(van.lng), float(sts.lat), float(sts.lng)),
            3,
        )

    trip.status = TripStatus.AWAITING_CONFIRMATION
    trip.returned_at = datetime.now(timezone.utc)
    van.status = VanStatus.UNLOADING
    if sts:
        van.lat, van.lng = sts.lat, sts.lng
    await db.flush()

    await custody.append_event(
        db,
        chain_id=trip.id,
        stage=CustodyStage.VAN_ARRIVE_STS,
        entity_type="van_trip",
        entity_id=trip.id,
        actor_id=trip.driver_id,
        kg_delta=float(trip.collected_kg),
        payload={"van": van.reg_number, "sts_id": str(van.sts_id)},
    )

    await hub.publish(
        f"sts:{van.sts_id}",
        "van.returned",
        {
            "trip_id": str(trip.id),
            "van_id": str(van.id),
            "reg_number": van.reg_number,
            "declared_kg": float(trip.collected_kg),
            "stops": len(trip.collections) if trip.collections else 0,
            "status": str(trip.status),
        },
    )
    return trip


# ---------------------------------------------------------------------------
# STS reconciliation — "the manager can flag it"
# ---------------------------------------------------------------------------

async def confirm_trip(
    db: AsyncSession,
    *,
    manager: User,
    trip: VanTrip,
    confirmed_kg: float,
    manual_flag: bool,
    note: str | None,
) -> tuple[VanTrip, Anomaly | None]:
    if trip.status not in (TripStatus.AWAITING_CONFIRMATION, TripStatus.RETURNING):
        raise InvalidStateTransition(
            f"Only a returned trip can be confirmed (this one is {trip.status})"
        )

    van = await _locked_van(db, trip.van_id)
    sts = await db.get(STS, trip.sts_id)
    if sts is None:
        raise NotFound("Station not found")

    declared = float(trip.collected_kg)
    verdict = detector.check_variance(
        declared, confirmed_kg, tolerance_pct=settings.WEIGHT_VARIANCE_TOLERANCE_PCT
    )

    trip.confirmed_kg = dec(confirmed_kg)
    trip.variance_kg = dec(confirmed_kg - declared)
    trip.confirmed_at = datetime.now(timezone.utc)
    trip.is_flagged = bool(verdict.is_anomaly or manual_flag)
    trip.status = TripStatus.FLAGGED if trip.is_flagged else TripStatus.CONFIRMED
    if trip.is_flagged:
        trip.flag_reason = note or verdict.detail

    # The confirmed weight — not the declared one — enters the station.
    await add_to_sts(db, sts=sts, kg=confirmed_kg, source=f"van:{van.reg_number}")

    van.current_load_kg = dec(0)
    van.status = VanStatus.IDLE
    await db.flush()

    await custody.append_event(
        db,
        chain_id=trip.id,
        stage=CustodyStage.STS_CONFIRM,
        entity_type="van_trip",
        entity_id=trip.id,
        actor_id=manager.id,
        kg_delta=confirmed_kg,
        lat=float(sts.lat),
        lng=float(sts.lng),
        payload={
            "declared_kg": declared,
            "confirmed_kg": confirmed_kg,
            "variance_kg": round(confirmed_kg - declared, 2),
            "flagged": trip.is_flagged,
        },
    )

    anomaly: Anomaly | None = None
    if trip.is_flagged:
        explanation, recommendation, source = await explain_anomaly(
            verdict,
            AnomalyType.WEIGHT_VARIANCE,
            context=(
                f"Van {van.reg_number}, trip {trip.trip_number}, station {sts.code}"
                + (f". Manager note: {note}" if note else "")
            ),
        )
        anomaly = Anomaly(
            type=AnomalyType.WEIGHT_VARIANCE,
            severity=verdict.severity,
            entity_type="van_trip",
            entity_id=trip.id,
            related_user_id=trip.driver_id,
            area_id=sts.area_id,
            title=verdict.title,
            detail=verdict.detail,
            expected_value=dec(declared),
            observed_value=dec(confirmed_kg),
            z_score=verdict.z_score,
            ai_explanation=explanation,
            ai_recommendation=recommendation,
            ai_source=source,
        )
        db.add(anomaly)

        # Rolling trust score for the driver.
        if trip.driver_id:
            driver = await db.get(User, trip.driver_id)
            if driver:
                penalty = min(12.0, abs(verdict.deviation_pct) * 0.35)
                driver.trust_score = round(max(0.0, driver.trust_score - penalty), 2)

        await db.flush()
        await hub.publish_many(
            [f"area:{sts.area_id}", "admin"],
            "anomaly.detected",
            {
                "id": str(anomaly.id),
                "type": str(anomaly.type),
                "severity": str(anomaly.severity),
                "title": anomaly.title,
                "trip_id": str(trip.id),
            },
        )
    elif trip.driver_id:
        driver = await db.get(User, trip.driver_id)
        if driver and driver.trust_score < 100:
            driver.trust_score = round(min(100.0, driver.trust_score + 0.5), 2)

    await hub.publish(
        f"sts:{sts.id}",
        "trip.confirmed",
        {
            "trip_id": str(trip.id),
            "van_id": str(van.id),
            "reg_number": van.reg_number,
            "declared_kg": declared,
            "confirmed_kg": confirmed_kg,
            "variance_kg": round(confirmed_kg - declared, 2),
            "flagged": trip.is_flagged,
            "sts_load_kg": float(sts.current_load_kg),
            "sts_fill_pct": sts.fill_pct,
        },
    )
    return trip, anomaly
