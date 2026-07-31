"""AI-facing endpoints: assistant, NL analytics, anomalies, complaints, briefing."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.ai import assistant as ai_assistant
from app.ai import nl_analytics
from app.ai.orchestrator import orchestrator
from app.core.deps import CurrentUser, DbSession, require_roles
from app.core.errors import Forbidden, NotFound
from app.core.realtime import hub
from app.models.enums import (
    ComplaintStatus,
    RequestStatus,
    Severity,
    TruckStatus,
    UserRole,
    VanStatus,
)
from app.models.house import House
from app.models.intelligence import Anomaly, Complaint, Notification
from app.models.landfill import Truck
from app.models.operations import PickupRequest, TruckRequest
from app.models.sts import STS
from app.models.user import User
from app.models.van import Van
from app.schemas.common import Message
from app.schemas.operations import (
    AnomalyOut,
    AnomalyResolve,
    ComplaintCreate,
    ComplaintOut,
    ComplaintUpdate,
    NotificationOut,
)
from app.services import analytics, notifications
from app.services.sql_compat import as_utc

router = APIRouter(tags=["intelligence"])

Staff = Annotated[
    User,
    Depends(
        require_roles(
            UserRole.ADMIN, UserRole.AREA_HEAD, UserRole.STS_MANAGER, UserRole.LANDFILL_MANAGER
        )
    ),
]


# =============================================== Assistant

class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)


@router.post("/ai/assistant", response_model=dict)
async def ask_assistant(payload: AskRequest, user: CurrentUser, db: DbSession) -> dict:
    """Role-aware assistant grounded in the user's own live data."""
    context = await _build_context(db, user)
    reply = await ai_assistant.answer(payload.question, role=str(user.role), context=context)
    return {
        "answer": reply.answer,
        "source": reply.source,
        "suggestions": reply.suggestions,
        "context_keys": sorted(context.keys()),
    }


@router.get("/ai/suggestions", response_model=dict)
async def suggestions(user: CurrentUser) -> dict:
    return {
        "role": str(user.role),
        "suggestions": ai_assistant.SUGGESTIONS_BY_ROLE.get(str(user.role), []),
    }


async def _build_context(db: DbSession, user: User) -> dict:
    """Only ever includes data this user is already authorised to see."""
    ctx: dict = {"role": str(user.role), "name": user.full_name}

    if user.role == UserRole.HOUSE_OWNER:
        house = (
            await db.execute(select(House).where(House.owner_id == user.id).limit(1))
        ).scalar_one_or_none()
        if house:
            ctx["house_code"] = house.house_code
            active = (
                await db.execute(
                    select(PickupRequest)
                    .where(
                        PickupRequest.house_id == house.id,
                        PickupRequest.status.in_(
                            [RequestStatus.PENDING, RequestStatus.CLAIMED]
                        ),
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if active:
                hours = (
                    datetime.now(timezone.utc) - as_utc(active.requested_at)
                ).total_seconds() / 3600
                ctx["active_request"] = (
                    f"{active.status}, raised {hours:.1f} hours ago, "
                    f"{float(active.est_kg):.0f} kg estimated"
                )

    elif user.role == UserRole.VAN_DRIVER:
        van = (
            await db.execute(select(Van).where(Van.driver_id == user.id).limit(1))
        ).scalar_one_or_none()
        if van:
            ctx.update(
                van=van.reg_number,
                van_load_kg=float(van.current_load_kg),
                remaining_capacity_kg=van.available_kg,
                trips_remaining=van.trips_remaining(date.today()),
                status=str(van.status),
            )
            pending = (
                await db.execute(
                    select(func.count(PickupRequest.id))
                    .join(House, House.id == PickupRequest.house_id)
                    .join(STS, STS.id == van.sts_id)
                    .where(
                        House.area_id == STS.area_id,
                        PickupRequest.status == RequestStatus.PENDING,
                    )
                )
            ).scalar_one()
            ctx["pending_requests_in_area"] = int(pending or 0)

    elif user.role == UserRole.STS_MANAGER and user.sts_id:
        sts = await db.get(STS, user.sts_id)
        if sts:
            from app.services import sts_ops

            f = await sts_ops.build_forecast(db, sts)
            ctx.update(
                station=sts.code,
                fill_pct=sts.fill_pct,
                capacity_kg=float(sts.capacity_kg),
                current_load_kg=float(sts.current_load_kg),
                inflow_rate_kg_h=f.inflow_rate_kg_h,
                minutes_to_full=f.minutes_to_full,
            )

    elif user.role == UserRole.LANDFILL_MANAGER and user.landfill_id:
        idle = (
            await db.execute(
                select(func.count(Truck.id)).where(
                    Truck.landfill_id == user.landfill_id, Truck.status == TruckStatus.IDLE
                )
            )
        ).scalar_one()
        open_reqs = (
            await db.execute(
                select(func.count(TruckRequest.id)).where(
                    TruckRequest.landfill_id == user.landfill_id,
                    TruckRequest.status == RequestStatus.PENDING,
                )
            )
        ).scalar_one()
        ctx.update(idle_trucks=int(idle or 0), open_requests=int(open_reqs or 0))

    elif user.role in (UserRole.ADMIN, UserRole.AREA_HEAD):
        ctx.update(
            await analytics.kpi_summary(
                db, days=7, area_id=user.area_id if user.role == UserRole.AREA_HEAD else None
            )
        )
    return ctx


# =============================================== NL analytics

class DataQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=400)


@router.post("/ai/ask-data", response_model=dict)
async def ask_data(payload: DataQuestion, user: Staff, db: DbSession) -> dict:
    """Natural language -> validated intent -> parameterised SQL -> chart + answer.

    The model never authors SQL; it only selects from a fixed vocabulary.
    """
    intent = await nl_analytics.parse_question(payload.question)
    rows = await analytics.run_intent(db, intent)
    narrative, source = await nl_analytics.narrate_result(payload.question, intent, rows)
    return {
        "question": payload.question,
        "intent": {
            "metric": intent.metric,
            "metric_label": nl_analytics.METRIC_LABELS[intent.metric],
            "dimension": intent.dimension,
            "dimension_label": nl_analytics.DIMENSION_LABELS[intent.dimension],
            "days": intent.days,
            "limit": intent.limit,
            "order": intent.order,
            "chart": intent.chart,
            "title": intent.title,
            "confidence": intent.confidence,
            "parsed_by": intent.source,
        },
        "rows": rows,
        "narrative": narrative,
        "ai_source": source,
    }


@router.get("/ai/ask-data/examples", response_model=list[str])
async def data_examples() -> list[str]:
    return nl_analytics.SUGGESTED_QUESTIONS


@router.get("/ai/briefing", response_model=dict)
async def briefing(user: Staff, db: DbSession) -> dict:
    """Morning operations digest."""
    area_id = user.area_id if user.role == UserRole.AREA_HEAD else None
    stats = await analytics.kpi_summary(db, days=1, area_id=area_id)
    scope = "your area" if area_id else "the city"
    text, source = await ai_assistant.daily_briefing(stats, scope)
    return {"briefing": text, "ai_source": source, "stats": stats}


@router.get("/ai/status", response_model=dict)
async def ai_status(user: CurrentUser) -> dict:
    """Transparency panel: which provider is live, or whether we are on fallback."""
    return orchestrator.stats


# =============================================== Anomalies

@router.get("/anomalies", response_model=list[AnomalyOut])
async def list_anomalies(
    user: Staff,
    db: DbSession,
    resolved: bool | None = None,
    severity: Severity | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AnomalyOut]:
    stmt = select(Anomaly)
    if user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(Anomaly.area_id == user.area_id)
    elif user.role == UserRole.STS_MANAGER and user.sts_id:
        sts = await db.get(STS, user.sts_id)
        if sts:
            stmt = stmt.where(Anomaly.area_id == sts.area_id)
    if resolved is not None:
        stmt = stmt.where(Anomaly.is_resolved.is_(resolved))
    if severity:
        stmt = stmt.where(Anomaly.severity == severity)
    rows = (await db.execute(stmt.order_by(Anomaly.detected_at.desc()).limit(limit))).scalars().all()
    return [_anomaly_out(a) for a in rows]


def _anomaly_out(a: Anomaly) -> AnomalyOut:
    return AnomalyOut(
        id=a.id,
        type=a.type,
        severity=a.severity,
        entity_type=a.entity_type,
        entity_id=a.entity_id,
        related_user_id=a.related_user_id,
        area_id=a.area_id,
        title=a.title,
        detail=a.detail,
        expected_value=float(a.expected_value) if a.expected_value is not None else None,
        observed_value=float(a.observed_value) if a.observed_value is not None else None,
        z_score=a.z_score,
        ai_explanation=a.ai_explanation,
        ai_recommendation=a.ai_recommendation,
        ai_source=a.ai_source,
        is_resolved=a.is_resolved,
        resolution_note=a.resolution_note,
        detected_at=a.detected_at,
    )


@router.post("/anomalies/{anomaly_id}/resolve", response_model=AnomalyOut)
async def resolve_anomaly(
    anomaly_id: uuid.UUID, payload: AnomalyResolve, user: Staff, db: DbSession
) -> AnomalyOut:
    a = await db.get(Anomaly, anomaly_id)
    if a is None:
        raise NotFound("Anomaly not found")
    a.is_resolved = True
    a.resolved_by = user.id
    a.resolution_note = payload.resolution_note
    a.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(a)
    await hub.publish("admin", "anomaly.resolved", {"id": str(a.id)})
    return _anomaly_out(a)


@router.get("/anomalies/stats", response_model=dict)
async def anomaly_stats(user: Staff, db: DbSession) -> dict:
    by_type = (
        await db.execute(
            select(Anomaly.type, func.count(Anomaly.id))
            .where(Anomaly.is_resolved.is_(False))
            .group_by(Anomaly.type)
        )
    ).all()
    by_sev = (
        await db.execute(
            select(Anomaly.severity, func.count(Anomaly.id))
            .where(Anomaly.is_resolved.is_(False))
            .group_by(Anomaly.severity)
        )
    ).all()
    return {
        "by_type": [{"label": str(t), "value": int(n)} for t, n in by_type],
        "by_severity": [{"label": str(s), "value": int(n)} for s, n in by_sev],
        "open_total": sum(int(n) for _, n in by_type),
    }


# =============================================== Complaints

@router.post("/complaints", response_model=ComplaintOut, status_code=status.HTTP_201_CREATED)
async def create_complaint(
    payload: ComplaintCreate, user: CurrentUser, db: DbSession
) -> ComplaintOut:
    """Citizen report — auto-classified and routed by the AI triage layer."""
    house_id = payload.house_id
    area_id = user.area_id
    if house_id is None:
        house = (
            await db.execute(select(House).where(House.owner_id == user.id).limit(1))
        ).scalar_one_or_none()
        if house:
            house_id, area_id = house.id, house.area_id
    else:
        house = await db.get(House, house_id)
        if house:
            area_id = house.area_id

    triage = await ai_assistant.triage_complaint(payload.body)

    complaint = Complaint(
        house_id=house_id,
        area_id=area_id,
        raised_by=user.id,
        category=payload.category or triage.category,
        priority=triage.priority,
        body=payload.body,
        ai_summary=triage.summary,
        ai_confidence=triage.confidence,
        ai_source=triage.source,
        status=ComplaintStatus.TRIAGED,
    )
    db.add(complaint)
    await db.flush()

    # Route it to the area head automatically.
    if area_id:
        head = (
            await db.execute(
                select(User.id).where(
                    User.role == UserRole.AREA_HEAD, User.area_id == area_id
                ).limit(1)
            )
        ).scalar_one_or_none()
        if head:
            complaint.assigned_to = head
            await notifications.notify(
                db,
                user_id=head,
                title=f"New {str(complaint.category).replace('_', ' ').lower()} report",
                body=triage.summary,
                topic="complaint",
                severity=Severity.HIGH if str(triage.priority) in ("HIGH", "URGENT") else Severity.INFO,
                data={"complaint_id": str(complaint.id)},
            )
    await db.commit()
    await db.refresh(complaint)
    return ComplaintOut.model_validate(complaint)


@router.get("/complaints", response_model=list[ComplaintOut])
async def list_complaints(
    user: CurrentUser,
    db: DbSession,
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ComplaintOut]:
    stmt = select(Complaint)
    if user.role == UserRole.HOUSE_OWNER:
        stmt = stmt.where(Complaint.raised_by == user.id)
    elif user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(Complaint.area_id == user.area_id)
    elif user.role not in (UserRole.ADMIN,):
        stmt = stmt.where(Complaint.raised_by == user.id)
    if status_filter:
        stmt = stmt.where(Complaint.status == status_filter)
    rows = (
        await db.execute(stmt.order_by(Complaint.created_at.desc()).limit(limit))
    ).scalars().all()
    return [ComplaintOut.model_validate(c) for c in rows]


@router.patch("/complaints/{complaint_id}", response_model=ComplaintOut)
async def update_complaint(
    complaint_id: uuid.UUID, payload: ComplaintUpdate, user: Staff, db: DbSession
) -> ComplaintOut:
    c = await db.get(Complaint, complaint_id)
    if c is None:
        raise NotFound("Complaint not found")
    if user.role == UserRole.AREA_HEAD and c.area_id != user.area_id:
        raise Forbidden("That report is outside your area")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(c, field, value)
    if payload.status in (ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED):
        c.resolved_at = datetime.now(timezone.utc)
        if c.raised_by:
            await notifications.notify(
                db,
                user_id=c.raised_by,
                title="Your report has been resolved",
                body=payload.resolution_note or "Thank you for helping keep the city clean.",
                topic="complaint",
            )
    await db.commit()
    await db.refresh(c)
    return ComplaintOut.model_validate(c)


# =============================================== Notifications

@router.get("/notifications", response_model=list[NotificationOut])
async def list_notifications(
    user: CurrentUser, db: DbSession, unread_only: bool = False, limit: int = 50
) -> list[NotificationOut]:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = (
        await db.execute(stmt.order_by(Notification.created_at.desc()).limit(limit))
    ).scalars().all()
    return [NotificationOut.model_validate(n) for n in rows]


@router.get("/notifications/unread-count", response_model=dict)
async def unread(user: CurrentUser, db: DbSession) -> dict:
    return {"count": await notifications.unread_count(db, user.id)}


@router.post("/notifications/read", response_model=Message)
async def mark_read(
    user: CurrentUser, db: DbSession, ids: list[uuid.UUID] | None = Body(default=None)
) -> Message:
    n = await notifications.mark_read(db, user.id, ids)
    await db.commit()
    return Message(message=f"{n} notification(s) marked as read")
