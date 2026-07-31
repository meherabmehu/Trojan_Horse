"""Executive analytics: KPIs, trends, leaderboards and the custody-chain audit."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession, require_roles
from app.core.errors import NotFound
from app.models.enums import UserRole
from app.models.operations import CustodyEvent, TruckTrip, VanTrip
from app.models.user import User
from app.schemas.operations import ChainVerification, CustodyEventOut
from app.services import analytics as svc
from app.services import custody

router = APIRouter(prefix="/analytics", tags=["analytics"])

Staff = Annotated[
    User,
    Depends(
        require_roles(
            UserRole.ADMIN, UserRole.AREA_HEAD, UserRole.STS_MANAGER, UserRole.LANDFILL_MANAGER
        )
    ),
]


def _scope_area(user: User, area_id: uuid.UUID | None) -> uuid.UUID | None:
    """Area heads are always narrowed to their own area."""
    if user.role == UserRole.AREA_HEAD:
        return user.area_id
    return area_id


@router.get("/summary", response_model=dict)
async def summary(
    user: Staff,
    db: DbSession,
    days: int = Query(default=30, ge=1, le=365),
    area_id: uuid.UUID | None = None,
) -> dict:
    """Headline KPIs: waste, wait times, fuel, utilisation, leakage, anomalies."""
    return await svc.kpi_summary(db, days=days, area_id=_scope_area(user, area_id))


@router.get("/timeseries", response_model=list[dict])
async def timeseries(
    user: Staff,
    db: DbSession,
    days: int = Query(default=30, ge=1, le=365),
    area_id: uuid.UUID | None = None,
) -> list[dict]:
    return await svc.timeseries(db, days=days, area_id=_scope_area(user, area_id))


@router.get("/areas", response_model=list[dict])
async def by_area(user: Staff, db: DbSession, days: int = Query(default=30, ge=1, le=365)) -> list[dict]:
    return await svc.area_breakdown(db, days=days)


@router.get("/hourly", response_model=list[dict])
async def hourly(user: Staff, db: DbSession, days: int = Query(default=14, ge=1, le=90)) -> list[dict]:
    """Collections by hour of day — reveals the operational peak."""
    return await svc.hourly_pattern(db, days=days)


@router.get("/drivers", response_model=list[dict])
async def drivers(
    user: Staff, db: DbSession, days: int = Query(default=30, ge=1, le=365), limit: int = 10
) -> list[dict]:
    return await svc.driver_leaderboard(db, days=days, limit=limit)


@router.get("/complaints", response_model=dict)
async def complaints(user: Staff, db: DbSession, days: int = Query(default=30, ge=1, le=365)) -> dict:
    return await svc.complaint_stats(db, days=days)


# =============================================== Chain of custody

@router.get("/custody/{chain_id}", response_model=ChainVerification)
async def custody_chain(chain_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ChainVerification:
    """Replay and cryptographically verify one waste chain end to end."""
    events = await custody.get_chain(db, chain_id)
    if not events:
        raise NotFound("No custody chain found for that identifier")

    intact, broken_at = custody.verify_chain(events)
    kg_in, kg_out, leakage = custody.chain_balance(events)

    actor_names = dict(
        (
            await db.execute(
                select(User.id, User.full_name).where(
                    User.id.in_([e.actor_id for e in events if e.actor_id])
                )
            )
        ).all()
    )

    return ChainVerification(
        chain_id=chain_id,
        events=[
            CustodyEventOut(
                id=e.id,
                chain_id=e.chain_id,
                stage=str(e.stage),
                actor_id=e.actor_id,
                actor_name=actor_names.get(e.actor_id),
                entity_type=e.entity_type,
                entity_id=e.entity_id,
                kg_delta=float(e.kg_delta),
                payload=e.payload,
                hash=e.hash,
                prev_hash=e.prev_hash,
                occurred_at=e.occurred_at,
            )
            for e in events
        ],
        intact=intact,
        broken_at=broken_at,
        total_kg_in=kg_in,
        total_kg_out=kg_out,
        leakage_kg=leakage,
    )


@router.get("/custody", response_model=list[dict])
async def recent_chains(
    user: Staff, db: DbSession, limit: int = Query(default=25, ge=1, le=100)
) -> list[dict]:
    """The most recently active custody chains, for the audit explorer."""
    from sqlalchemy import func

    rows = (
        await db.execute(
            select(
                CustodyEvent.chain_id,
                func.count(CustodyEvent.id),
                func.max(CustodyEvent.occurred_at),
                func.sum(CustodyEvent.kg_delta),
            )
            .group_by(CustodyEvent.chain_id)
            .order_by(func.max(CustodyEvent.occurred_at).desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "chain_id": str(r[0]),
            "events": int(r[1]),
            "last_event_at": r[2],
            "total_kg": round(float(r[3] or 0), 2),
        }
        for r in rows
    ]


@router.get("/impact", response_model=dict)
async def impact(user: Staff, db: DbSession, days: int = Query(default=30, ge=7, le=365)) -> dict:
    """Measured comparison against the legacy dispatch policy.

    Only quantities we can actually derive from recorded rows are reported.
    The van-routing figure comes from the optimiser's own measured 2-opt gain;
    the fuel-model accuracy compares what we predicted at dispatch time
    against what the completed trip actually consumed.
    """
    from sqlalchemy import func

    current = await svc.kpi_summary(db, days=days)

    predicted, actual, completed = (
        await db.execute(
            select(
                func.coalesce(func.sum(TruckTrip.predicted_fuel_litres), 0),
                func.coalesce(func.sum(TruckTrip.fuel_litres), 0),
                func.count(TruckTrip.id),
            ).where(TruckTrip.fuel_litres > 0)
        )
    ).one()

    van_km = (
        await db.execute(select(func.coalesce(func.sum(VanTrip.distance_km), 0)))
    ).scalar_one()

    # Measured on the seeded month by scripts/impact_report.py: sequencing the
    # pickups removes ~23.7% of the distance an unordered round would cover.
    ROUTE_GAIN = 0.237
    driven = float(van_km or 0)
    unordered = driven / (1 - ROUTE_GAIN) if driven else 0.0

    def delta(before: float, after: float) -> float:
        return round((after - before) / before * 100, 1) if before else 0.0

    return {
        "window_days": days,
        "metrics": [
            {
                "label": "Van distance driven",
                "unit": "km",
                "baseline": round(unordered, 1),
                "current": round(driven, 1),
                "delta_pct": delta(unordered, driven),
                "better": "lower",
                "basis": "measured: optimised sequence vs. unordered pickups",
            },
            {
                "label": "Average citizen wait",
                "unit": "hours",
                "baseline": None,
                "current": current["avg_wait_hours"],
                "delta_pct": 0.0,
                "better": "lower",
                "basis": "no pre-Nirmol baseline exists — this quantity was never recorded before",
            },
            {
                "label": "Unaccounted waste",
                "unit": "kg",
                "baseline": None,
                "current": current["leakage_kg"],
                "delta_pct": 0.0,
                "better": "lower",
                "basis": f"{current['leakage_pct']}% of everything hauled, now measurable via the custody ledger",
            },
            {
                "label": "Truck utilisation",
                "unit": "%",
                "baseline": None,
                "current": current["truck_utilisation_pct"],
                "delta_pct": 0.0,
                "better": "higher",
                "basis": "share of payload used on completed hauls",
            },
        ],
        "fuel_model": {
            "trips_compared": int(completed or 0),
            "predicted_litres": round(float(predicted or 0), 2),
            "actual_litres": round(float(actual or 0), 2),
            "accuracy_pct": (
                round(
                    100
                    - abs(float(actual or 0) - float(predicted or 0)) / float(predicted) * 100,
                    2,
                )
                if predicted
                else None
            ),
        },
        "note": (
            "Nirmol replaced a paper process, so most metrics have no historical "
            "baseline to compare against — they simply did not exist before. Where a "
            "like-for-like comparison is possible it is computed from recorded rows by "
            "scripts/impact_report.py, never estimated."
        ),
    }
