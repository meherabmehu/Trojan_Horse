"""House -> Van -> STS endpoints: requests, driver queue, trips, reconciliation."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentUser, DbSession, require_roles
from app.core.errors import Conflict, Forbidden, NotFound
from app.models.enums import RequestStatus, TripStatus, UserRole
from app.models.house import House
from app.models.operations import Collection, PickupRequest, VanTrip
from app.models.sts import STS
from app.models.user import User
from app.models.van import Van
from app.schemas.common import Message
from app.schemas.operations import (
    CollectionOut,
    CollectRequest,
    CollectResult,
    PickupRequestCreate,
    PickupRequestOut,
    QueueItem,
    TripConfirm,
    VanTripOut,
    VanTripStart,
)
from app.services import collection as svc
from app.services.policies import TripPolicy
from app.services.sql_compat import as_utc, hours_between

router = APIRouter(tags=["collection"])

Driver = Annotated[User, Depends(require_roles(UserRole.VAN_DRIVER))]
StsManager = Annotated[User, Depends(require_roles(UserRole.STS_MANAGER, UserRole.AREA_HEAD))]


def _req_out(req: PickupRequest) -> PickupRequestOut:
    now = datetime.now(timezone.utc)
    end = as_utc(req.completed_at) or now
    return PickupRequestOut(
        **{
            k: getattr(req, k)
            for k in (
                "id", "house_id", "area_id", "sts_id", "status", "priority", "category",
                "note", "claimed_by_van_id", "requested_at", "claimed_at", "completed_at",
            )
        },
        est_kg=float(req.est_kg),
        wait_hours=round((end - as_utc(req.requested_at)).total_seconds() / 3600, 2),
    )


# =============================================== Pickup requests (citizen)

@router.post(
    "/pickup-requests", response_model=PickupRequestOut, status_code=status.HTTP_201_CREATED
)
async def create_pickup_request(
    payload: PickupRequestCreate, user: CurrentUser, db: DbSession
) -> PickupRequestOut:
    """A house owner signals that waste is ready for collection."""
    req = await svc.create_request(
        db,
        user=user,
        house_id=payload.house_id,
        est_kg=payload.est_kg,
        category=payload.category,
        note=payload.note,
    )
    await db.commit()
    await db.refresh(req)
    return _req_out(req)


@router.get("/pickup-requests", response_model=list[PickupRequestOut])
async def list_pickup_requests(
    user: CurrentUser,
    db: DbSession,
    status_filter: RequestStatus | None = Query(default=None, alias="status"),
    area_id: uuid.UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[PickupRequestOut]:
    stmt = select(PickupRequest)

    if user.role == UserRole.HOUSE_OWNER:
        stmt = stmt.where(
            PickupRequest.house_id.in_(select(House.id).where(House.owner_id == user.id))
        )
    elif user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(PickupRequest.area_id == user.area_id)
    elif user.role == UserRole.STS_MANAGER:
        sts = await db.get(STS, user.sts_id) if user.sts_id else None
        if sts:
            stmt = stmt.where(PickupRequest.area_id == sts.area_id)
    elif user.role == UserRole.VAN_DRIVER:
        van_sts = (
            await db.execute(select(Van.sts_id).where(Van.driver_id == user.id).limit(1))
        ).scalar_one_or_none()
        if van_sts:
            area = (
                await db.execute(select(STS.area_id).where(STS.id == van_sts))
            ).scalar_one_or_none()
            stmt = stmt.where(PickupRequest.area_id == area)

    if status_filter:
        stmt = stmt.where(PickupRequest.status == status_filter)
    if area_id:
        stmt = stmt.where(PickupRequest.area_id == area_id)

    rows = (
        await db.execute(stmt.order_by(PickupRequest.requested_at.desc()).limit(limit))
    ).scalars().all()
    return [_req_out(r) for r in rows]


@router.get("/pickup-requests/mine", response_model=list[PickupRequestOut])
async def my_requests(user: CurrentUser, db: DbSession, limit: int = 30) -> list[PickupRequestOut]:
    rows = (
        await db.execute(
            select(PickupRequest)
            .where(PickupRequest.house_id.in_(select(House.id).where(House.owner_id == user.id)))
            .order_by(PickupRequest.requested_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [_req_out(r) for r in rows]


@router.post("/pickup-requests/{request_id}/cancel", response_model=PickupRequestOut)
async def cancel_pickup_request(
    request_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> PickupRequestOut:
    req = await db.get(PickupRequest, request_id)
    if req is None:
        raise NotFound("Request not found")
    if user.role == UserRole.HOUSE_OWNER:
        house = await db.get(House, req.house_id)
        if house is None or house.owner_id != user.id:
            raise Forbidden("You can only cancel your own requests")
    req = await svc.cancel_request(db, user=user, request_id=request_id)
    await db.commit()
    return _req_out(req)


# =============================================== Driver queue & trips

@router.get("/driver/queue", response_model=dict)
async def driver_queue(user: Driver, db: DbSession) -> dict:
    """Pending requests in the driver's area, ordered by the route optimiser."""
    van = await svc.resolve_driver_van(db, user, None)
    items, meta = await svc.driver_queue(db, van=van)
    return {
        "items": [QueueItem(**i).model_dump() for i in items],
        "meta": meta,
        "van": {
            "id": str(van.id),
            "reg_number": van.reg_number,
            "capacity_kg": float(van.capacity_kg),
            "current_load_kg": float(van.current_load_kg),
            "available_kg": van.available_kg,
            "load_pct": van.load_pct,
            "status": str(van.status),
            "trips_today": van.trips_today if van.trips_date == date.today() else 0,
            "trips_remaining": TripPolicy.remaining(van, date.today()),
        },
    }


@router.get("/driver/current-trip", response_model=VanTripOut | None)
async def current_trip(user: Driver, db: DbSession) -> VanTripOut | None:
    van = await svc.resolve_driver_van(db, user, None)
    trip = await svc.active_trip(db, van.id)
    if trip is None:
        return None
    return _trip_out(trip, van)


def _trip_out(trip: VanTrip, van: Van | None = None, driver_name: str | None = None) -> VanTripOut:
    return VanTripOut(
        id=trip.id,
        van_id=trip.van_id,
        driver_id=trip.driver_id,
        sts_id=trip.sts_id,
        trip_number=trip.trip_number,
        status=trip.status,
        collected_kg=float(trip.collected_kg),
        confirmed_kg=float(trip.confirmed_kg) if trip.confirmed_kg is not None else None,
        variance_kg=float(trip.variance_kg) if trip.variance_kg is not None else None,
        is_flagged=trip.is_flagged,
        flag_reason=trip.flag_reason,
        distance_km=trip.distance_km,
        fuel_litres=trip.fuel_litres,
        started_at=trip.started_at,
        returned_at=trip.returned_at,
        confirmed_at=trip.confirmed_at,
        van_reg=van.reg_number if van else None,
        driver_name=driver_name,
        stops=len(trip.collections) if trip.collections is not None else 0,
    )


@router.post("/van-trips/start", response_model=VanTripOut, status_code=status.HTTP_201_CREATED)
async def start_trip(payload: VanTripStart, user: Driver, db: DbSession) -> VanTripOut:
    """Begin a run. Rejected once the van has used its two daily trips."""
    van = await svc.resolve_driver_van(db, user, payload.van_id)
    trip = await svc.start_trip(db, user=user, van=van)
    await db.commit()
    await db.refresh(trip)
    return _trip_out(trip, van)


@router.post("/van-trips/{trip_id}/collect", response_model=CollectResult)
async def collect_waste(
    trip_id: uuid.UUID, payload: CollectRequest, user: Driver, db: DbSession
) -> CollectResult:
    """Log a collection at a house. Enforces van capacity; notifies the owner."""
    trip = (
        await db.execute(
            select(VanTrip).where(VanTrip.id == trip_id).options(selectinload(VanTrip.collections))
        )
    ).scalar_one_or_none()
    if trip is None:
        raise NotFound("Trip not found")
    if trip.driver_id != user.id:
        raise Forbidden("This trip belongs to another driver")
    if trip.status != TripStatus.ACTIVE:
        raise Conflict(f"Trip is {trip.status} and cannot accept collections")

    van = await svc.resolve_driver_van(db, user, trip.van_id)
    coll, totals = await svc.collect(
        db,
        user=user,
        van=van,
        trip=trip,
        house_id=payload.house_id,
        logged_kg=payload.logged_kg,
        request_id=payload.request_id,
        category=payload.category,
        lat=payload.lat,
        lng=payload.lng,
    )
    house = await db.get(House, payload.house_id)
    await db.commit()
    await db.refresh(coll)

    return CollectResult(
        collection=CollectionOut(
            id=coll.id,
            van_trip_id=coll.van_trip_id,
            house_id=coll.house_id,
            request_id=coll.request_id,
            logged_kg=float(coll.logged_kg),
            category=coll.category,
            collected_at=coll.collected_at,
            house_code=house.house_code if house else None,
        ),
        **totals,
    )


@router.post("/van-trips/{trip_id}/return", response_model=VanTripOut)
async def return_trip(trip_id: uuid.UUID, user: Driver, db: DbSession) -> VanTripOut:
    trip = (
        await db.execute(
            select(VanTrip).where(VanTrip.id == trip_id).options(selectinload(VanTrip.collections))
        )
    ).scalar_one_or_none()
    if trip is None:
        raise NotFound("Trip not found")
    if trip.driver_id != user.id:
        raise Forbidden("This trip belongs to another driver")
    van = await svc.resolve_driver_van(db, user, trip.van_id)
    trip = await svc.return_to_sts(db, van=van, trip=trip)
    await db.commit()
    return _trip_out(trip, van)


# =============================================== STS reconciliation

@router.get("/van-trips", response_model=list[VanTripOut])
async def list_trips(
    user: CurrentUser,
    db: DbSession,
    sts_id: uuid.UUID | None = None,
    status_filter: TripStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[VanTripOut]:
    stmt = (
        select(VanTrip, Van, User.full_name)
        .join(Van, Van.id == VanTrip.van_id)
        .outerjoin(User, User.id == VanTrip.driver_id)
        .options(selectinload(VanTrip.collections))
    )
    if user.role == UserRole.STS_MANAGER and user.sts_id:
        stmt = stmt.where(VanTrip.sts_id == user.sts_id)
    elif user.role == UserRole.VAN_DRIVER:
        stmt = stmt.where(VanTrip.driver_id == user.id)
    elif user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(VanTrip.sts_id.in_(select(STS.id).where(STS.area_id == user.area_id)))
    if sts_id:
        stmt = stmt.where(VanTrip.sts_id == sts_id)
    if status_filter:
        stmt = stmt.where(VanTrip.status == status_filter)

    rows = (await db.execute(stmt.order_by(VanTrip.started_at.desc()).limit(limit))).all()
    return [_trip_out(t, v, name) for t, v, name in rows]


@router.get("/van-trips/awaiting", response_model=list[VanTripOut])
async def awaiting_confirmation(user: StsManager, db: DbSession) -> list[VanTripOut]:
    """Vans back at the station, waiting for the manager to weigh their load."""
    stmt = (
        select(VanTrip, Van, User.full_name)
        .join(Van, Van.id == VanTrip.van_id)
        .outerjoin(User, User.id == VanTrip.driver_id)
        .where(VanTrip.status == TripStatus.AWAITING_CONFIRMATION)
        .options(selectinload(VanTrip.collections))
    )
    if user.role == UserRole.STS_MANAGER and user.sts_id:
        stmt = stmt.where(VanTrip.sts_id == user.sts_id)
    elif user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(VanTrip.sts_id.in_(select(STS.id).where(STS.area_id == user.area_id)))
    rows = (await db.execute(stmt.order_by(VanTrip.returned_at.asc()))).all()
    return [_trip_out(t, v, name) for t, v, name in rows]


@router.post("/van-trips/{trip_id}/confirm", response_model=dict)
async def confirm_trip(
    trip_id: uuid.UUID, payload: TripConfirm, user: StsManager, db: DbSession
) -> dict:
    """The STS manager confirms the weight actually received, and may flag it."""
    trip = (
        await db.execute(
            select(VanTrip).where(VanTrip.id == trip_id).options(selectinload(VanTrip.collections))
        )
    ).scalar_one_or_none()
    if trip is None:
        raise NotFound("Trip not found")
    if user.role == UserRole.STS_MANAGER and trip.sts_id != user.sts_id:
        raise Forbidden("This trip belongs to another station")

    trip, anomaly = await svc.confirm_trip(
        db,
        manager=user,
        trip=trip,
        confirmed_kg=payload.confirmed_kg,
        manual_flag=payload.flag,
        note=payload.note,
    )
    await db.commit()
    await db.refresh(trip)
    van = await db.get(Van, trip.van_id)
    return {
        "trip": _trip_out(trip, van).model_dump(),
        "anomaly_id": str(anomaly.id) if anomaly else None,
        "flagged": trip.is_flagged,
    }


@router.get("/collections", response_model=list[CollectionOut])
async def list_collections(
    user: CurrentUser,
    db: DbSession,
    house_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[CollectionOut]:
    stmt = select(Collection, House.house_code).join(House, House.id == Collection.house_id)
    if user.role == UserRole.HOUSE_OWNER:
        stmt = stmt.where(House.owner_id == user.id)
    elif user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(House.area_id == user.area_id)
    if house_id:
        stmt = stmt.where(Collection.house_id == house_id)
    rows = (await db.execute(stmt.order_by(Collection.collected_at.desc()).limit(limit))).all()
    return [
        CollectionOut(
            id=c.id,
            van_trip_id=c.van_trip_id,
            house_id=c.house_id,
            request_id=c.request_id,
            logged_kg=float(c.logged_kg),
            category=c.category,
            collected_at=c.collected_at,
            house_code=code,
        )
        for c, code in rows
    ]


@router.get("/houses/mine/summary", response_model=dict)
async def my_house_summary(user: CurrentUser, db: DbSession) -> dict:
    """Everything the citizen dashboard needs in a single call."""
    houses = (
        await db.execute(select(House).where(House.owner_id == user.id))
    ).scalars().all()
    if not houses:
        return {"houses": [], "active_request": None, "recent": [], "stats": {}}

    house_ids = [h.id for h in houses]
    active = (
        await db.execute(
            select(PickupRequest)
            .where(
                PickupRequest.house_id.in_(house_ids),
                PickupRequest.status.in_([RequestStatus.PENDING, RequestStatus.CLAIMED]),
            )
            .order_by(PickupRequest.requested_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    recent = (
        await db.execute(
            select(Collection)
            .where(Collection.house_id.in_(house_ids))
            .order_by(Collection.collected_at.desc())
            .limit(12)
        )
    ).scalars().all()

    total_kg, count = (
        await db.execute(
            select(func.coalesce(func.sum(Collection.logged_kg), 0), func.count(Collection.id))
            .where(Collection.house_id.in_(house_ids))
        )
    ).one()

    avg_wait = (
        await db.execute(
            select(
                func.avg(hours_between(db, PickupRequest.completed_at, PickupRequest.requested_at))
            ).where(
                PickupRequest.house_id.in_(house_ids), PickupRequest.completed_at.is_not(None)
            )
        )
    ).scalar_one_or_none()

    return {
        "houses": [
            {
                "id": str(h.id),
                "house_code": h.house_code,
                "address": h.address,
                "lat": float(h.lat),
                "lng": float(h.lng),
                "area_id": str(h.area_id),
                "avg_daily_kg": float(h.avg_daily_kg),
            }
            for h in houses
        ],
        "active_request": _req_out(active).model_dump() if active else None,
        "recent": [
            {
                "id": str(c.id),
                "logged_kg": float(c.logged_kg),
                "category": str(c.category),
                "collected_at": c.collected_at,
            }
            for c in recent
        ],
        "stats": {
            "total_kg": round(float(total_kg or 0), 2),
            "collections": int(count or 0),
            "avg_wait_hours": round(float(avg_wait or 0), 2),
        },
    }
