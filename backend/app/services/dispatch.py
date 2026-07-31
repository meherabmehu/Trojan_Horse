"""Chapter 4: STS -> Landfill.

Truck requests, the constraint-aware recommender, dispatch, and the six
logging stages (arrival / loaded / departure at the STS; entry / received /
exit at the landfill).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.anomaly import detector, explain_anomaly
from app.core.errors import Conflict, InvalidStateTransition, NotFound
from app.core.realtime import hub
from app.models.enums import (
    AnomalyType,
    CustodyStage,
    Priority,
    RequestStatus,
    Severity,
    TruckStatus,
    TruckTripStatus,
)
from app.models.intelligence import Anomaly
from app.models.landfill import Landfill, Truck
from app.models.operations import TruckRequest, TruckTrip
from app.models.sts import STS
from app.models.user import User
from app.optimization.fuel import cost_bdt, leg_fuel_litres, round_trip_fuel
from app.optimization.geo import interpolate_position, road_distance_km, travel_time_hours
from app.optimization.truck_selector import TruckCandidate, TruckRecommender
from app.services import custody, notifications
from app.services.policies import CapacityGuard, HoursPolicy, dec
from app.services.sql_compat import as_utc
from app.services.sts_ops import remove_from_sts

recommender = TruckRecommender()

OPEN_STATES = (RequestStatus.PENDING, RequestStatus.CLAIMED)


# ---------------------------------------------------------------------------
# Truck requests
# ---------------------------------------------------------------------------

async def nearest_landfill(db: AsyncSession, sts: STS) -> Landfill:
    landfills = (await db.execute(select(Landfill))).scalars().all()
    if not landfills:
        raise NotFound("No landfill is configured for this city")
    return min(
        landfills,
        key=lambda lf: road_distance_km(
            float(sts.lat), float(sts.lng), float(lf.lat), float(lf.lng)
        ),
    )


async def create_truck_request(
    db: AsyncSession,
    *,
    user: User | None,
    sts: STS,
    landfill_id: uuid.UUID | None = None,
    pending_kg: float | None = None,
    priority: Priority | None = None,
    note: str | None = None,
    auto: bool = False,
) -> TruckRequest:
    existing = (
        await db.execute(
            select(TruckRequest).where(
                TruckRequest.sts_id == sts.id, TruckRequest.status.in_(OPEN_STATES)
            )
        )
    ).scalar_one_or_none()
    if existing:
        if auto:
            return existing
        raise Conflict(
            "This station already has an open truck request",
            details={"request_id": str(existing.id)},
        )

    landfill = (
        await db.get(Landfill, landfill_id) if landfill_id else await nearest_landfill(db, sts)
    )
    if landfill is None:
        raise NotFound("Landfill not found")

    kg = pending_kg if pending_kg is not None else float(sts.current_load_kg)
    if priority is None:
        priority = (
            Priority.URGENT
            if sts.fill_pct >= 95
            else Priority.HIGH
            if sts.fill_pct >= sts.fill_threshold_pct
            else Priority.NORMAL
        )

    req = TruckRequest(
        sts_id=sts.id,
        landfill_id=landfill.id,
        requested_by=user.id if user else None,
        pending_kg=dec(kg),
        sts_fill_pct=sts.fill_pct,
        priority=priority,
        auto_generated=auto,
        note=note,
        status=RequestStatus.PENDING,
    )
    db.add(req)
    await db.flush()

    await custody.append_event(
        db,
        chain_id=req.id,
        stage=CustodyStage.STS_REQUEST_TRUCK,
        entity_type="truck_request",
        entity_id=req.id,
        actor_id=user.id if user else None,
        kg_delta=kg,
        lat=float(sts.lat),
        lng=float(sts.lng),
        payload={"sts_code": sts.code, "fill_pct": sts.fill_pct, "auto": auto},
    )

    payload = {
        "id": str(req.id),
        "sts_id": str(sts.id),
        "sts_code": sts.code,
        "sts_name": sts.name,
        "landfill_id": str(landfill.id),
        "pending_kg": kg,
        "fill_pct": sts.fill_pct,
        "priority": str(priority),
        "auto_generated": auto,
        "requested_at": req.requested_at,
    }
    await hub.publish(f"landfill:{landfill.id}", "truck_request.created", payload)
    await hub.publish("city", "truck_request.created", payload)

    if landfill.manager_id:
        await notifications.notify(
            db,
            user_id=landfill.manager_id,
            title=f"Truck requested by {sts.code}",
            body=(
                f"{sts.name} is {sts.fill_pct:.0f}% full with {kg:.0f} kg awaiting haulage "
                f"({priority} priority)."
            ),
            topic="dispatch",
            severity=Severity.HIGH if priority in (Priority.HIGH, Priority.URGENT) else Severity.INFO,
            data={"request_id": str(req.id), "sts_id": str(sts.id)},
        )
    return req


# ---------------------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------------------

def _to_candidate(t: Truck, lf: Landfill) -> TruckCandidate:
    return TruckCandidate(
        id=t.id,
        reg_number=t.reg_number,
        capacity_kg=float(t.capacity_kg),
        current_load_kg=float(t.current_load_kg),
        hours_driven_today=t.hours_driven_today,
        hours_date=t.hours_date,
        status=str(t.status),
        fuel_per_km_empty=t.fuel_per_km_empty,
        fuel_per_km_full=t.fuel_per_km_full,
        avg_speed_kmph=t.avg_speed_kmph,
        lat=float(t.lat) if t.lat is not None else float(lf.lat),
        lng=float(t.lng) if t.lng is not None else float(lf.lng),
    )


async def recommend_trucks(
    db: AsyncSession,
    *,
    sts: STS,
    landfill: Landfill,
    pending_kg: float,
    top_n: int = 5,
) -> tuple[list[dict], list[dict]]:
    trucks = (
        (await db.execute(select(Truck).where(Truck.landfill_id == landfill.id)))
        .scalars()
        .all()
    )
    candidates = [_to_candidate(t, landfill) for t in trucks]
    ranked, rejected = recommender.recommend(
        candidates,
        sts_lat=float(sts.lat),
        sts_lng=float(sts.lng),
        pending_kg=pending_kg,
        today=date.today(),
        at=datetime.now(timezone.utc),
        top_n=top_n,
    )

    suggestions = [
        {
            "truck_id": e.truck.id,
            "reg_number": e.truck.reg_number,
            "capacity_kg": e.truck.capacity_kg,
            "current_load_kg": e.truck.current_load_kg,
            "hours_remaining": round(e.hours_remaining, 2),
            "distance_km": e.distance_km,
            "est_duration_hours": e.duration_hours,
            "est_fuel_litres": e.fuel_litres,
            "fuel_per_tonne": e.fuel_per_tonne,
            "payload_kg": e.payload_kg,
            "utilisation_pct": e.utilisation_pct,
            "score": e.score,
            "rank": e.rank,
            "recommended": e.rank == 1,
            "reasons": e.reasons,
        }
        for e in ranked
    ]
    rejections = [
        {
            "truck_id": str(e.truck.id),
            "reg_number": e.truck.reg_number,
            "reason": e.rejection,
            "hours_remaining": round(e.hours_remaining, 2),
            "capacity_kg": e.truck.capacity_kg,
        }
        for e in rejected
    ]
    return suggestions, rejections


async def narrate_recommendation(
    suggestions: list[dict], rejections: list[dict], sts_code: str, pending_kg: float
) -> tuple[str, str]:
    from app.ai.orchestrator import cache_key, orchestrator

    def _fallback() -> str:
        if not suggestions:
            return (
                f"No truck can currently serve {sts_code}: {len(rejections)} vehicle(s) were "
                "evaluated and all failed the payload, availability or driving-hour checks. "
                "Wait for a truck to return, or reduce the load to be hauled."
            )
        best = suggestions[0]
        line = (
            f"{best['reg_number']} is the best choice for {sts_code}: it carries the "
            f"{best['payload_kg']:.0f} kg in one run at {best['fuel_per_tonne']:.2f} L per tonne, "
            f"leaves the yard {best['utilisation_pct']:.0f}% loaded, and still has "
            f"{best['hours_remaining']:.1f} h of its 8-hour limit available."
        )
        if len(suggestions) > 1:
            second = suggestions[1]
            line += (
                f" {second['reg_number']} is the fallback at "
                f"{second['fuel_per_tonne']:.2f} L/tonne."
            )
        if rejections:
            line += f" {len(rejections)} truck(s) were excluded as ineligible."
        return line

    result = await orchestrator.generate(
        system=(
            "You advise a landfill dispatcher. In two or three sentences, recommend which "
            "truck to send and why, citing fuel per tonne, payload fit and remaining driving "
            "hours. Mention the runner-up briefly. Never invent trucks or numbers."
        ),
        prompt=(
            f"Station: {sts_code}\nWaste to haul: {pending_kg:.0f} kg\n"
            f"Ranked candidates: {suggestions[:3]}\n"
            f"Excluded: {rejections[:3]}"
        ),
        fallback=_fallback,
        temperature=0.25,
        cache=cache_key(
            "dispatch",
            sts_code,
            int(pending_kg),
            suggestions[0]["reg_number"] if suggestions else "none",
        ),
    )
    return result.content, result.source


# ---------------------------------------------------------------------------
# Dispatch + the six logging stages
# ---------------------------------------------------------------------------

async def _locked_truck(db: AsyncSession, truck_id: uuid.UUID) -> Truck:
    stmt = select(Truck).where(Truck.id == truck_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    truck = (await db.execute(stmt)).scalar_one_or_none()
    if truck is None:
        raise NotFound("Truck not found")
    return truck


async def dispatch_truck(
    db: AsyncSession,
    *,
    user: User,
    truck_id: uuid.UUID,
    sts: STS,
    request: TruckRequest | None,
) -> TruckTrip:
    """The landfill manager's explicit decision. The system never auto-dispatches."""
    truck = await _locked_truck(db, truck_id)
    landfill = await db.get(Landfill, truck.landfill_id)
    if landfill is None:
        raise NotFound("Landfill not found")

    if truck.status != TruckStatus.IDLE:
        raise InvalidStateTransition(
            f"Truck {truck.reg_number} is {truck.status} and cannot be dispatched"
        )

    origin = (
        (float(truck.lat), float(truck.lng))
        if truck.lat is not None
        else (float(landfill.lat), float(landfill.lng))
    )
    one_way = road_distance_km(origin[0], origin[1], float(sts.lat), float(sts.lng))
    payload = min(
        float(request.pending_kg) if request else float(sts.current_load_kg),
        float(truck.capacity_kg) - float(truck.current_load_kg),
    )

    out_h = travel_time_hours(one_way, truck.avg_speed_kmph, load_ratio=0.0)
    back_h = travel_time_hours(
        one_way,
        truck.avg_speed_kmph,
        load_ratio=payload / float(truck.capacity_kg) if truck.capacity_kg else 0,
    )
    est_hours = round(out_h + back_h + 0.45, 3)

    today = date.today()
    HoursPolicy.assert_can_drive(truck, est_hours, today)  # 8-hour rule

    rt = round_trip_fuel(
        one_way,
        payload,
        float(truck.capacity_kg),
        truck.fuel_per_km_empty,
        truck.fuel_per_km_full,
        start_load_kg=float(truck.current_load_kg),
    )

    trip = TruckTrip(
        truck_id=truck.id,
        truck_request_id=request.id if request else None,
        sts_id=sts.id,
        landfill_id=landfill.id,
        dispatched_by=user.id,
        status=TruckTripStatus.DISPATCHED,
        distance_km=rt.distance_km,
        predicted_fuel_litres=rt.total_litres,
        duration_hours=est_hours,
    )
    truck.status = TruckStatus.DISPATCHED
    if request:
        request.status = RequestStatus.CLAIMED
        request.dispatched_at = datetime.now(timezone.utc)
    db.add(trip)
    await db.flush()

    await custody.append_event(
        db,
        chain_id=request.id if request else trip.id,
        stage=CustodyStage.TRUCK_DISPATCH,
        entity_type="truck_trip",
        entity_id=trip.id,
        actor_id=user.id,
        kg_delta=0,
        lat=origin[0],
        lng=origin[1],
        payload={
            "truck": truck.reg_number,
            "sts_code": sts.code,
            "est_hours": est_hours,
            "est_fuel_litres": rt.total_litres,
            "est_fuel_cost_bdt": rt.total_cost_bdt,
        },
    )

    event = {
        "trip_id": str(trip.id),
        "truck_id": str(truck.id),
        "reg_number": truck.reg_number,
        "sts_id": str(sts.id),
        "sts_code": sts.code,
        "status": str(trip.status),
        "eta_minutes": int(out_h * 60),
        "est_fuel_litres": rt.total_litres,
    }
    await hub.publish(f"landfill:{landfill.id}", "truck.dispatched", event)
    await hub.publish(f"sts:{sts.id}", "truck.dispatched", event)

    if sts.manager_id:
        await notifications.notify(
            db,
            user_id=sts.manager_id,
            title=f"Truck {truck.reg_number} dispatched",
            body=f"Estimated arrival in about {int(out_h * 60)} minutes.",
            topic="dispatch",
            data={"trip_id": str(trip.id)},
        )
    return trip


async def _advance(
    db: AsyncSession,
    trip: TruckTrip,
    *,
    expected: tuple[TruckTripStatus, ...],
    new_status: TruckTripStatus,
) -> None:
    if trip.status not in expected:
        raise InvalidStateTransition(
            f"Trip is {trip.status}; expected one of {[str(e) for e in expected]}"
        )
    trip.status = new_status


async def log_arrival_at_sts(db: AsyncSession, *, user: User, trip: TruckTrip) -> TruckTrip:
    await _advance(db, trip, expected=(TruckTripStatus.DISPATCHED,), new_status=TruckTripStatus.AT_STS)
    trip.arrived_sts_at = datetime.now(timezone.utc)
    truck = await _locked_truck(db, trip.truck_id)
    sts = await db.get(STS, trip.sts_id)
    truck.status = TruckStatus.AT_STS
    if sts:
        truck.lat, truck.lng = sts.lat, sts.lng
    await db.flush()

    await custody.append_event(
        db,
        chain_id=trip.truck_request_id or trip.id,
        stage=CustodyStage.TRUCK_ARRIVE_STS,
        entity_type="truck_trip",
        entity_id=trip.id,
        actor_id=user.id,
        payload={"truck": truck.reg_number},
    )
    await _broadcast_trip(trip, truck, "truck.arrived_sts")
    return trip


async def log_loaded(
    db: AsyncSession, *, user: User, trip: TruckTrip, amount_kg: float
) -> TruckTrip:
    await _advance(
        db,
        trip,
        expected=(TruckTripStatus.AT_STS, TruckTripStatus.DISPATCHED),
        new_status=TruckTripStatus.LOADED,
    )
    truck = await _locked_truck(db, trip.truck_id)
    sts = await db.get(STS, trip.sts_id)
    if sts is None:
        raise NotFound("Station not found")

    new_load = CapacityGuard.check_truck(truck, amount_kg)  # payload limit
    truck.current_load_kg = dec(new_load)
    truck.status = TruckStatus.LOADING
    trip.loaded_kg = dec(float(trip.loaded_kg) + amount_kg)
    trip.loaded_at = datetime.now(timezone.utc)

    await remove_from_sts(db, sts=sts, kg=amount_kg)
    await db.flush()

    await custody.append_event(
        db,
        chain_id=trip.truck_request_id or trip.id,
        stage=CustodyStage.TRUCK_LOAD,
        entity_type="truck_trip",
        entity_id=trip.id,
        actor_id=user.id,
        kg_delta=amount_kg,
        lat=float(sts.lat),
        lng=float(sts.lng),
        payload={"truck": truck.reg_number, "sts_code": sts.code},
    )
    await _broadcast_trip(trip, truck, "truck.loaded", extra={"loaded_kg": float(trip.loaded_kg)})
    return trip


async def log_departure_from_sts(db: AsyncSession, *, user: User, trip: TruckTrip) -> TruckTrip:
    await _advance(
        db, trip, expected=(TruckTripStatus.LOADED,), new_status=TruckTripStatus.DEPARTED_STS
    )
    trip.departed_sts_at = datetime.now(timezone.utc)
    truck = await _locked_truck(db, trip.truck_id)
    truck.status = TruckStatus.MOVING
    await db.flush()

    await custody.append_event(
        db,
        chain_id=trip.truck_request_id or trip.id,
        stage=CustodyStage.TRUCK_DEPART_STS,
        entity_type="truck_trip",
        entity_id=trip.id,
        actor_id=user.id,
        kg_delta=0,
        payload={"truck": truck.reg_number, "carrying_kg": float(trip.loaded_kg)},
    )
    await _broadcast_trip(trip, truck, "truck.departed_sts")
    return trip


async def log_landfill_entry(db: AsyncSession, *, user: User, trip: TruckTrip) -> TruckTrip:
    await _advance(
        db,
        trip,
        expected=(TruckTripStatus.DEPARTED_STS, TruckTripStatus.LOADED),
        new_status=TruckTripStatus.AT_LANDFILL,
    )
    trip.entered_landfill_at = datetime.now(timezone.utc)
    truck = await _locked_truck(db, trip.truck_id)
    landfill = await db.get(Landfill, trip.landfill_id)
    truck.status = TruckStatus.AT_LANDFILL
    if landfill:
        truck.lat, truck.lng = landfill.lat, landfill.lng
    await db.flush()

    await custody.append_event(
        db,
        chain_id=trip.truck_request_id or trip.id,
        stage=CustodyStage.LANDFILL_ENTRY,
        entity_type="truck_trip",
        entity_id=trip.id,
        actor_id=user.id,
        payload={"truck": truck.reg_number},
    )
    await _broadcast_trip(trip, truck, "truck.entered_landfill")
    return trip


async def log_received(
    db: AsyncSession, *, user: User, trip: TruckTrip, amount_kg: float
) -> tuple[TruckTrip, Anomaly | None]:
    await _advance(
        db,
        trip,
        expected=(TruckTripStatus.AT_LANDFILL, TruckTripStatus.DEPARTED_STS),
        new_status=TruckTripStatus.RECEIVED,
    )
    truck = await _locked_truck(db, trip.truck_id)
    landfill = await db.get(Landfill, trip.landfill_id)
    if landfill is None:
        raise NotFound("Landfill not found")

    trip.received_kg = dec(amount_kg)
    trip.variance_kg = dec(amount_kg - float(trip.loaded_kg))
    trip.received_at = datetime.now(timezone.utc)
    landfill.current_tonnes = dec(float(landfill.current_tonnes) + amount_kg / 1000.0)
    await db.flush()

    await custody.append_event(
        db,
        chain_id=trip.truck_request_id or trip.id,
        stage=CustodyStage.LANDFILL_RECEIVE,
        entity_type="truck_trip",
        entity_id=trip.id,
        actor_id=user.id,
        kg_delta=amount_kg,
        lat=float(landfill.lat),
        lng=float(landfill.lng),
        payload={
            "truck": truck.reg_number,
            "loaded_kg": float(trip.loaded_kg),
            "received_kg": amount_kg,
        },
    )

    anomaly: Anomaly | None = None
    verdict = detector.check_ghost_trip(float(trip.loaded_kg), amount_kg)
    if verdict.is_anomaly:
        trip.is_flagged = True
        sts = await db.get(STS, trip.sts_id)
        explanation, recommendation, source = await explain_anomaly(
            verdict,
            AnomalyType.GHOST_TRIP,
            context=f"Truck {truck.reg_number} hauling from {sts.code if sts else 'STS'}",
        )
        anomaly = Anomaly(
            type=AnomalyType.GHOST_TRIP,
            severity=verdict.severity,
            entity_type="truck_trip",
            entity_id=trip.id,
            area_id=sts.area_id if sts else None,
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
        await hub.publish_many(
            [f"landfill:{landfill.id}", "admin"],
            "anomaly.detected",
            {
                "id": str(anomaly.id),
                "type": str(anomaly.type),
                "severity": str(anomaly.severity),
                "title": anomaly.title,
            },
        )

    await _broadcast_trip(trip, truck, "truck.received", extra={"received_kg": amount_kg})
    return trip, anomaly


async def log_exit(db: AsyncSession, *, user: User, trip: TruckTrip) -> TruckTrip:
    await _advance(
        db, trip, expected=(TruckTripStatus.RECEIVED,), new_status=TruckTripStatus.COMPLETED
    )
    now = datetime.now(timezone.utc)
    trip.exited_landfill_at = now

    truck = await _locked_truck(db, trip.truck_id)
    actual_hours = (
        (now - as_utc(trip.dispatched_at)).total_seconds() / 3600.0
        if trip.dispatched_at
        else trip.duration_hours
    )
    # Book the driving hours actually consumed against the 8-hour limit.
    booked = min(actual_hours, HoursPolicy.remaining(truck, date.today()))
    HoursPolicy.book_hours(truck, booked, date.today())
    trip.duration_hours = round(actual_hours, 3)

    half = trip.distance_km / 2 if trip.distance_km else 0.0
    trip.fuel_litres = round(
        leg_fuel_litres(half, 0, float(truck.capacity_kg), truck.fuel_per_km_empty, truck.fuel_per_km_full)
        + leg_fuel_litres(
            half,
            float(trip.loaded_kg),
            float(truck.capacity_kg),
            truck.fuel_per_km_empty,
            truck.fuel_per_km_full,
        ),
        4,
    )

    truck.current_load_kg = dec(0)
    truck.status = TruckStatus.IDLE
    if trip.truck_request_id:
        req = await db.get(TruckRequest, trip.truck_request_id)
        if req:
            req.status = RequestStatus.COMPLETED

    await db.flush()
    await custody.append_event(
        db,
        chain_id=trip.truck_request_id or trip.id,
        stage=CustodyStage.LANDFILL_EXIT,
        entity_type="truck_trip",
        entity_id=trip.id,
        actor_id=user.id,
        payload={
            "truck": truck.reg_number,
            "duration_hours": trip.duration_hours,
            "fuel_litres": trip.fuel_litres,
            "fuel_cost_bdt": cost_bdt(trip.fuel_litres),
        },
    )
    await _broadcast_trip(
        trip,
        truck,
        "truck.completed",
        extra={
            "duration_hours": trip.duration_hours,
            "fuel_litres": trip.fuel_litres,
            "hours_driven_today": truck.hours_driven_today,
        },
    )
    return trip


async def _broadcast_trip(
    trip: TruckTrip, truck: Truck, event: str, extra: dict | None = None
) -> None:
    payload = {
        "trip_id": str(trip.id),
        "truck_id": str(truck.id),
        "reg_number": truck.reg_number,
        "sts_id": str(trip.sts_id),
        "status": str(trip.status),
        "truck_status": str(truck.status),
        "loaded_kg": float(trip.loaded_kg),
        **(extra or {}),
    }
    await hub.publish(f"landfill:{trip.landfill_id}", event, payload)
    await hub.publish(f"sts:{trip.sts_id}", event, payload)


# ---------------------------------------------------------------------------
# Live map — estimated truck positions
# ---------------------------------------------------------------------------

_PROGRESS = {
    TruckTripStatus.DISPATCHED: 0.35,
    TruckTripStatus.AT_STS: 1.0,
    TruckTripStatus.LOADED: 1.0,
    TruckTripStatus.DEPARTED_STS: 0.55,
    TruckTripStatus.AT_LANDFILL: 0.0,
    TruckTripStatus.RECEIVED: 0.0,
    TruckTripStatus.COMPLETED: 0.0,
}


def estimate_position(trip: TruckTrip, sts: STS, landfill: Landfill) -> tuple[float, float, float]:
    """Dead-reckon a truck's position for the live map. Returns (lat, lng, progress)."""
    lf = (float(landfill.lat), float(landfill.lng))
    st = (float(sts.lat), float(sts.lng))
    now = datetime.now(timezone.utc)

    if trip.status == TruckTripStatus.DISPATCHED and trip.dispatched_at:
        elapsed = (now - as_utc(trip.dispatched_at)).total_seconds() / 3600.0
        leg = max(trip.duration_hours / 2 if trip.duration_hours else 0.5, 1e-6)
        p = min(0.98, elapsed / leg)
        lat, lng = interpolate_position(lf, st, p)
        return lat, lng, round(p * 0.4, 3)

    if trip.status == TruckTripStatus.DEPARTED_STS and trip.departed_sts_at:
        elapsed = (now - as_utc(trip.departed_sts_at)).total_seconds() / 3600.0
        leg = max(trip.duration_hours / 2 if trip.duration_hours else 0.5, 1e-6)
        p = min(0.98, elapsed / leg)
        lat, lng = interpolate_position(st, lf, p)
        return lat, lng, round(0.6 + p * 0.35, 3)

    if trip.status in (TruckTripStatus.AT_STS, TruckTripStatus.LOADED):
        return st[0], st[1], 0.5

    return lf[0], lf[1], 1.0


async def fleet_board(db: AsyncSession, landfill_id: uuid.UUID) -> list[dict]:
    """Every truck: state, load, hours driven today — the landfill dashboard."""
    today = date.today()
    rows = (
        await db.execute(
            select(Truck, User.full_name)
            .outerjoin(User, User.id == Truck.driver_id)
            .where(Truck.landfill_id == landfill_id)
            .order_by(Truck.reg_number)
        )
    ).all()

    active = {
        t.truck_id: t
        for t in (
            await db.execute(
                select(TruckTrip).where(
                    TruckTrip.landfill_id == landfill_id,
                    TruckTrip.status.notin_(
                        [TruckTripStatus.COMPLETED, TruckTripStatus.CANCELLED]
                    ),
                )
            )
        )
        .scalars()
        .all()
    }

    board: list[dict] = []
    for truck, driver_name in rows:
        trip = active.get(truck.id)
        board.append(
            {
                "id": str(truck.id),
                "reg_number": truck.reg_number,
                "landfill_id": str(truck.landfill_id),
                "driver_id": str(truck.driver_id) if truck.driver_id else None,
                "driver_name": driver_name,
                "capacity_kg": float(truck.capacity_kg),
                "current_load_kg": float(truck.current_load_kg),
                "load_pct": truck.load_pct,
                "status": str(truck.status),
                "hours_driven_today": (
                    truck.hours_driven_today if truck.hours_date == today else 0.0
                ),
                "hours_remaining": truck.hours_remaining(today),
                "fuel_per_km_empty": truck.fuel_per_km_empty,
                "fuel_per_km_full": truck.fuel_per_km_full,
                "avg_speed_kmph": truck.avg_speed_kmph,
                "lat": float(truck.lat) if truck.lat is not None else None,
                "lng": float(truck.lng) if truck.lng is not None else None,
                "active_trip_id": str(trip.id) if trip else None,
                "active_sts_id": str(trip.sts_id) if trip else None,
            }
        )
    return board
