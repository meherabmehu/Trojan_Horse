"""STS -> Landfill endpoints: truck requests, recommendation, dispatch, logging."""
from __future__ import annotations

import uuid
from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession, require_roles
from app.core.errors import Forbidden, NotFound
from app.models.enums import RequestStatus, TruckTripStatus, UserRole
from app.models.landfill import Landfill, Truck
from app.models.operations import TruckRequest, TruckTrip
from app.models.sts import STS
from app.models.user import User
from app.schemas.operations import (
    DispatchRequest,
    LogAmount,
    TruckRequestCreate,
    TruckRequestOut,
    TruckSuggestion,
    TruckSuggestionResponse,
    TruckTripOut,
)
from app.services import dispatch as svc
from app.services import sts_ops
from app.services.sql_compat import as_utc

router = APIRouter(tags=["dispatch"])

StsSide = Annotated[
    User, Depends(require_roles(UserRole.STS_MANAGER, UserRole.AREA_HEAD))
]
LandfillSide = Annotated[User, Depends(require_roles(UserRole.LANDFILL_MANAGER))]
EitherSide = Annotated[
    User,
    Depends(
        require_roles(
            UserRole.STS_MANAGER, UserRole.AREA_HEAD, UserRole.LANDFILL_MANAGER
        )
    ),
]


def _req_out(req: TruckRequest, sts: STS | None = None) -> TruckRequestOut:
    from datetime import datetime

    waiting = int((datetime.now(UTC) - as_utc(req.requested_at)).total_seconds() / 60)
    return TruckRequestOut(
        id=req.id,
        sts_id=req.sts_id,
        landfill_id=req.landfill_id,
        requested_by=req.requested_by,
        pending_kg=float(req.pending_kg),
        sts_fill_pct=req.sts_fill_pct,
        status=req.status,
        priority=req.priority,
        auto_generated=req.auto_generated,
        note=req.note,
        requested_at=req.requested_at,
        dispatched_at=req.dispatched_at,
        sts_name=sts.name if sts else None,
        sts_code=sts.code if sts else None,
        waiting_minutes=max(0, waiting),
    )


def _trip_out(trip: TruckTrip, truck: Truck | None = None, sts: STS | None = None,
              est: tuple[float, float, float] | None = None) -> TruckTripOut:
    return TruckTripOut(
        id=trip.id,
        truck_id=trip.truck_id,
        truck_request_id=trip.truck_request_id,
        sts_id=trip.sts_id,
        landfill_id=trip.landfill_id,
        status=trip.status,
        loaded_kg=float(trip.loaded_kg),
        received_kg=float(trip.received_kg) if trip.received_kg is not None else None,
        variance_kg=float(trip.variance_kg) if trip.variance_kg is not None else None,
        is_flagged=trip.is_flagged,
        distance_km=trip.distance_km,
        fuel_litres=trip.fuel_litres,
        predicted_fuel_litres=trip.predicted_fuel_litres,
        duration_hours=trip.duration_hours,
        dispatched_at=trip.dispatched_at,
        arrived_sts_at=trip.arrived_sts_at,
        loaded_at=trip.loaded_at,
        departed_sts_at=trip.departed_sts_at,
        entered_landfill_at=trip.entered_landfill_at,
        received_at=trip.received_at,
        exited_landfill_at=trip.exited_landfill_at,
        truck_reg=truck.reg_number if truck else None,
        sts_code=sts.code if sts else None,
        progress_pct=round((est[2] if est else 0.0) * 100, 1),
        est_lat=est[0] if est else None,
        est_lng=est[1] if est else None,
    )


# =============================================== Truck requests

@router.post("/truck-requests", response_model=TruckRequestOut, status_code=status.HTTP_201_CREATED)
async def create_truck_request(
    payload: TruckRequestCreate, user: StsSide, db: DbSession
) -> TruckRequestOut:
    """An STS manager asks the landfill for a truck."""
    sts_id = payload.sts_id or user.sts_id
    if sts_id is None:
        raise NotFound("No station is assigned to your account")
    sts = await db.get(STS, sts_id)
    if sts is None:
        raise NotFound("Station not found")
    if user.role == UserRole.STS_MANAGER and sts.id != user.sts_id:
        raise Forbidden("You can only raise requests for your own station")

    req = await svc.create_truck_request(
        db,
        user=user,
        sts=sts,
        landfill_id=payload.landfill_id,
        pending_kg=payload.pending_kg,
        priority=payload.priority,
        note=payload.note,
    )
    await db.commit()
    await db.refresh(req)
    return _req_out(req, sts)


@router.get("/truck-requests", response_model=list[TruckRequestOut])
async def list_truck_requests(
    user: CurrentUser,
    db: DbSession,
    status_filter: RequestStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=300),
) -> list[TruckRequestOut]:
    stmt = select(TruckRequest, STS).join(STS, STS.id == TruckRequest.sts_id)
    if user.role == UserRole.LANDFILL_MANAGER and user.landfill_id:
        stmt = stmt.where(TruckRequest.landfill_id == user.landfill_id)
    elif user.role == UserRole.STS_MANAGER and user.sts_id:
        stmt = stmt.where(TruckRequest.sts_id == user.sts_id)
    elif user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(STS.area_id == user.area_id)
    if status_filter:
        stmt = stmt.where(TruckRequest.status == status_filter)
    rows = (
        await db.execute(
            stmt.order_by(TruckRequest.priority.desc(), TruckRequest.requested_at.asc()).limit(limit)
        )
    ).all()
    return [_req_out(r, s) for r, s in rows]


@router.post("/truck-requests/{request_id}/cancel", response_model=TruckRequestOut)
async def cancel_truck_request(request_id: uuid.UUID, user: EitherSide, db: DbSession) -> TruckRequestOut:
    req = await db.get(TruckRequest, request_id)
    if req is None:
        raise NotFound("Request not found")
    req.status = RequestStatus.CANCELLED
    await db.commit()
    sts = await db.get(STS, req.sts_id)
    return _req_out(req, sts)


# =============================================== Recommendation

@router.get("/dispatch/suggest", response_model=TruckSuggestionResponse)
async def suggest_truck(
    user: LandfillSide,
    db: DbSession,
    sts_id: uuid.UUID | None = None,
    request_id: uuid.UUID | None = None,
    pending_kg: float | None = None,
    explain: bool = True,
) -> TruckSuggestionResponse:
    """Rank every eligible truck for a haul.

    Hard filters: payload capacity, remaining driving hours (8h/day), availability.
    Ranking: fuel per tonne, payload utilisation, hours headroom, proximity.
    The manager still makes the final decision.
    """
    request: TruckRequest | None = None
    if request_id:
        request = await db.get(TruckRequest, request_id)
        if request is None:
            raise NotFound("Request not found")
        sts_id = request.sts_id
    if sts_id is None:
        raise NotFound("Specify a station or a request")

    sts = await db.get(STS, sts_id)
    if sts is None:
        raise NotFound("Station not found")

    landfill = (
        await db.get(Landfill, user.landfill_id)
        if user.landfill_id
        else await svc.nearest_landfill(db, sts)
    )
    if landfill is None:
        raise NotFound("Landfill not found")

    kg = (
        pending_kg
        if pending_kg is not None
        else float(request.pending_kg) if request else float(sts.current_load_kg)
    )

    suggestions, rejections = await svc.recommend_trucks(
        db, sts=sts, landfill=landfill, pending_kg=kg
    )

    narrative, ai_source = (None, "fallback")
    if explain:
        narrative, ai_source = await svc.narrate_recommendation(
            suggestions, rejections, sts.code, kg
        )

    return TruckSuggestionResponse(
        request_id=request.id if request else None,
        sts_id=sts.id,
        pending_kg=round(kg, 2),
        candidates=[TruckSuggestion(**s) for s in suggestions],
        rejected=rejections,
        narrative=narrative,
        ai_source=ai_source,
    )


# =============================================== Dispatch + logging

@router.post("/dispatch", response_model=TruckTripOut, status_code=status.HTTP_201_CREATED)
async def dispatch(payload: DispatchRequest, user: LandfillSide, db: DbSession) -> TruckTripOut:
    """The landfill manager's final decision — dispatch the chosen truck."""
    request: TruckRequest | None = None
    sts_id = payload.sts_id
    if payload.truck_request_id:
        request = await db.get(TruckRequest, payload.truck_request_id)
        if request is None:
            raise NotFound("Request not found")
        sts_id = request.sts_id
    if sts_id is None:
        raise NotFound("Specify a station or a request")

    sts = await db.get(STS, sts_id)
    if sts is None:
        raise NotFound("Station not found")

    trip = await svc.dispatch_truck(
        db, user=user, truck_id=payload.truck_id, sts=sts, request=request
    )
    await db.commit()
    await db.refresh(trip)
    truck = await db.get(Truck, trip.truck_id)
    return _trip_out(trip, truck, sts)


async def _load_trip(db: DbSession, trip_id: uuid.UUID, user: User) -> TruckTrip:
    trip = await db.get(TruckTrip, trip_id)
    if trip is None:
        raise NotFound("Trip not found")
    if user.role == UserRole.LANDFILL_MANAGER and trip.landfill_id != user.landfill_id:
        raise Forbidden("This trip belongs to another landfill")
    if user.role == UserRole.STS_MANAGER and trip.sts_id != user.sts_id:
        raise Forbidden("This trip belongs to another station")
    return trip


@router.post("/truck-trips/{trip_id}/arrive-sts", response_model=TruckTripOut)
async def arrive_at_sts(trip_id: uuid.UUID, user: EitherSide, db: DbSession) -> TruckTripOut:
    """STS log: truck arrival."""
    trip = await _load_trip(db, trip_id, user)
    trip = await svc.log_arrival_at_sts(db, user=user, trip=trip)
    await db.commit()
    return _trip_out(trip, await db.get(Truck, trip.truck_id), await db.get(STS, trip.sts_id))


@router.post("/truck-trips/{trip_id}/load", response_model=TruckTripOut)
async def log_loaded(
    trip_id: uuid.UUID, payload: LogAmount, user: EitherSide, db: DbSession
) -> TruckTripOut:
    """STS log: amount loaded onto the truck."""
    trip = await _load_trip(db, trip_id, user)
    trip = await svc.log_loaded(db, user=user, trip=trip, amount_kg=payload.amount_kg)
    await db.commit()
    return _trip_out(trip, await db.get(Truck, trip.truck_id), await db.get(STS, trip.sts_id))


@router.post("/truck-trips/{trip_id}/depart-sts", response_model=TruckTripOut)
async def depart_sts(trip_id: uuid.UUID, user: EitherSide, db: DbSession) -> TruckTripOut:
    """STS log: truck departure."""
    trip = await _load_trip(db, trip_id, user)
    trip = await svc.log_departure_from_sts(db, user=user, trip=trip)
    await db.commit()
    return _trip_out(trip, await db.get(Truck, trip.truck_id), await db.get(STS, trip.sts_id))


@router.post("/truck-trips/{trip_id}/landfill-entry", response_model=TruckTripOut)
async def landfill_entry(trip_id: uuid.UUID, user: LandfillSide, db: DbSession) -> TruckTripOut:
    """Landfill log: entry."""
    trip = await _load_trip(db, trip_id, user)
    trip = await svc.log_landfill_entry(db, user=user, trip=trip)
    await db.commit()
    return _trip_out(trip, await db.get(Truck, trip.truck_id), await db.get(STS, trip.sts_id))


@router.post("/truck-trips/{trip_id}/receive", response_model=dict)
async def landfill_receive(
    trip_id: uuid.UUID, payload: LogAmount, user: LandfillSide, db: DbSession
) -> dict:
    """Landfill log: amount received (reconciled against the amount loaded)."""
    trip = await _load_trip(db, trip_id, user)
    trip, anomaly = await svc.log_received(db, user=user, trip=trip, amount_kg=payload.amount_kg)
    await db.commit()
    out = _trip_out(trip, await db.get(Truck, trip.truck_id), await db.get(STS, trip.sts_id))
    return {"trip": out.model_dump(), "anomaly_id": str(anomaly.id) if anomaly else None}


@router.post("/truck-trips/{trip_id}/exit", response_model=TruckTripOut)
async def landfill_exit(trip_id: uuid.UUID, user: LandfillSide, db: DbSession) -> TruckTripOut:
    """Landfill log: exit. Closes the chain and books fuel + driving hours."""
    trip = await _load_trip(db, trip_id, user)
    trip = await svc.log_exit(db, user=user, trip=trip)
    await db.commit()
    return _trip_out(trip, await db.get(Truck, trip.truck_id), await db.get(STS, trip.sts_id))


@router.get("/truck-trips", response_model=list[TruckTripOut])
async def list_truck_trips(
    user: CurrentUser,
    db: DbSession,
    active_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[TruckTripOut]:
    stmt = select(TruckTrip, Truck, STS).join(Truck, Truck.id == TruckTrip.truck_id).join(
        STS, STS.id == TruckTrip.sts_id
    )
    if user.role == UserRole.LANDFILL_MANAGER and user.landfill_id:
        stmt = stmt.where(TruckTrip.landfill_id == user.landfill_id)
    elif user.role == UserRole.STS_MANAGER and user.sts_id:
        stmt = stmt.where(TruckTrip.sts_id == user.sts_id)
    if active_only:
        stmt = stmt.where(
            TruckTrip.status.notin_([TruckTripStatus.COMPLETED, TruckTripStatus.CANCELLED])
        )
    rows = (await db.execute(stmt.order_by(TruckTrip.dispatched_at.desc()).limit(limit))).all()

    out: list[TruckTripOut] = []
    for trip, truck, sts in rows:
        landfill = await db.get(Landfill, trip.landfill_id)
        est = svc.estimate_position(trip, sts, landfill) if landfill else None
        out.append(_trip_out(trip, truck, sts, est))
    return out


# =============================================== Landfill dashboards

@router.get("/landfill/fleet", response_model=list[dict])
async def fleet_board(user: LandfillSide, db: DbSession) -> list[dict]:
    """Every truck: idle / moving / loading / returning, load, hours driven today."""
    if not user.landfill_id:
        raise NotFound("No landfill is assigned to your account")
    return await svc.fleet_board(db, user.landfill_id)


@router.get("/landfill/stations", response_model=list[dict])
async def city_stations(user: CurrentUser, db: DbSession) -> list[dict]:
    """Every STS in the city ranked by urgency — fill %, last emptied, pending request."""
    if user.role not in (UserRole.LANDFILL_MANAGER, UserRole.ADMIN, UserRole.AREA_HEAD):
        raise Forbidden("Only landfill managers and administrators can see the city board")
    return await sts_ops.city_sts_board(db)


@router.get("/landfill/map", response_model=dict)
async def live_map(user: CurrentUser, db: DbSession) -> dict:
    """Estimated truck positions plus station and landfill markers."""
    stations = (await db.execute(select(STS))).scalars().all()
    landfills = (await db.execute(select(Landfill))).scalars().all()
    lf_by_id = {lf.id: lf for lf in landfills}
    sts_by_id = {s.id: s for s in stations}

    trips = (
        (
            await db.execute(
                select(TruckTrip, Truck)
                .join(Truck, Truck.id == TruckTrip.truck_id)
                .where(
                    TruckTrip.status.notin_(
                        [TruckTripStatus.COMPLETED, TruckTripStatus.CANCELLED]
                    )
                )
            )
        )
        .all()
    )

    vehicles = []
    for trip, truck in trips:
        sts = sts_by_id.get(trip.sts_id)
        lf = lf_by_id.get(trip.landfill_id)
        if not sts or not lf:
            continue
        lat, lng, progress = svc.estimate_position(trip, sts, lf)
        vehicles.append(
            {
                "trip_id": str(trip.id),
                "truck_id": str(truck.id),
                "reg_number": truck.reg_number,
                "status": str(trip.status),
                "lat": lat,
                "lng": lng,
                "progress": progress,
                "loaded_kg": float(trip.loaded_kg),
                "capacity_kg": float(truck.capacity_kg),
                "sts_code": sts.code,
                "destination": "STS" if progress < 0.5 else "Landfill",
            }
        )

    return {
        "trucks": vehicles,
        "stations": [
            {
                "id": str(s.id),
                "code": s.code,
                "name": s.name,
                "lat": float(s.lat),
                "lng": float(s.lng),
                "fill_pct": s.fill_pct,
            }
            for s in stations
        ],
        "landfills": [
            {
                "id": str(lf.id),
                "code": lf.code,
                "name": lf.name,
                "lat": float(lf.lat),
                "lng": float(lf.lng),
                "fill_pct": lf.fill_pct,
            }
            for lf in landfills
        ],
    }
