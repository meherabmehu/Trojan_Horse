"""Background jobs: fill snapshots, proactive alerts, SLA sweeps, auto-requests."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select, update

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.realtime import hub
from app.models.enums import AnomalyType, Priority, RequestStatus, Severity
from app.models.intelligence import Anomaly
from app.models.operations import PickupRequest
from app.models.sts import STS
from app.models.user import User
from app.services.sql_compat import as_utc

logger = logging.getLogger("nirmol.scheduler")
scheduler = AsyncIOScheduler(timezone="UTC")


async def snapshot_and_forecast() -> None:
    """Record fill levels and warn stations that are trending towards full."""
    from app.services import notifications, sts_ops

    async with SessionLocal() as db:
        stations = (await db.execute(select(STS))).scalars().all()
        for sts in stations:
            await sts_ops.snapshot(db, sts)
            forecast = await sts_ops.build_forecast(db, sts)

            # Proactive alert: dispatch before it becomes urgent.
            urgent = (
                forecast.minutes_to_full is not None and forecast.minutes_to_full <= 120
            ) or sts.fill_pct >= sts.fill_threshold_pct

            if urgent:
                payload = {
                    "sts_id": str(sts.id),
                    "code": sts.code,
                    "fill_pct": sts.fill_pct,
                    "minutes_to_full": forecast.minutes_to_full,
                    "advice": forecast.advice,
                    "inflow_rate_kg_h": forecast.inflow_rate_kg_h,
                }
                await hub.publish_many(
                    [f"sts:{sts.id}", f"area:{sts.area_id}", "city"],
                    "sts.forecast_alert",
                    payload,
                )
                if sts.manager_id:
                    await notifications.notify(
                        db,
                        user_id=sts.manager_id,
                        title=f"{sts.code} approaching capacity",
                        body=forecast.advice,
                        topic="forecast",
                        severity=Severity.HIGH,
                        data=payload,
                    )
        await db.commit()
    logger.debug("fill snapshot cycle complete")


async def sweep_overdue_requests() -> None:
    """Flag pickups that have breached the service-level target."""
    from app.ai.anomaly import detector

    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.PICKUP_SLA_HOURS)
    async with SessionLocal() as db:
        overdue = (
            await db.execute(
                select(PickupRequest).where(
                    PickupRequest.status == RequestStatus.PENDING,
                    PickupRequest.requested_at < cutoff,
                    PickupRequest.priority != Priority.URGENT,
                )
            )
        ).scalars().all()

        for req in overdue:
            wait_hours = (
                datetime.now(timezone.utc) - as_utc(req.requested_at)
            ).total_seconds() / 3600
            req.priority = Priority.URGENT

            already = (
                await db.execute(
                    select(Anomaly.id).where(
                        Anomaly.entity_id == req.id,
                        Anomaly.type == AnomalyType.MISSED_SLA,
                        Anomaly.is_resolved.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if already:
                continue

            verdict = detector.check_sla(wait_hours, sla_hours=settings.PICKUP_SLA_HOURS)
            db.add(
                Anomaly(
                    type=AnomalyType.MISSED_SLA,
                    severity=verdict.severity,
                    entity_type="pickup_request",
                    entity_id=req.id,
                    area_id=req.area_id,
                    title=verdict.title,
                    detail=verdict.detail,
                    expected_value=None,
                    observed_value=None,
                    z_score=verdict.z_score,
                    ai_explanation=verdict.detail,
                    ai_recommendation=(
                        "Assign the nearest available van on its next trip and notify the "
                        "resident with a revised window."
                    ),
                    ai_source="fallback",
                )
            )
            await hub.publish(
                f"area:{req.area_id}",
                "request.escalated",
                {"id": str(req.id), "wait_hours": round(wait_hours, 1)},
            )
        await db.commit()
        if overdue:
            logger.info("escalated %s overdue pickup requests", len(overdue))


async def reset_daily_counters() -> None:
    """Roll the per-day trip and driving-hour counters at midnight."""
    from datetime import date

    from app.models.landfill import Truck
    from app.models.van import Van

    today = date.today()
    async with SessionLocal() as db:
        await db.execute(
            update(Van).where(Van.trips_date != today).values(trips_today=0, trips_date=today)
        )
        await db.execute(
            update(Truck)
            .where(Truck.hours_date != today)
            .values(hours_driven_today=0.0, hours_date=today)
        )
        await db.commit()
    logger.info("daily counters reset")


def start() -> None:
    if not settings.SCHEDULER_ENABLED or scheduler.running:
        return
    scheduler.add_job(
        snapshot_and_forecast,
        "interval",
        minutes=settings.FORECAST_INTERVAL_MINUTES,
        id="fill_forecast",
        replace_existing=True,
        max_instances=1,
    )
    scheduler.add_job(
        sweep_overdue_requests,
        "interval",
        minutes=settings.ANOMALY_SCAN_INTERVAL_MINUTES,
        id="sla_sweep",
        replace_existing=True,
        max_instances=1,
    )
    scheduler.add_job(
        reset_daily_counters,
        "cron",
        hour=0,
        minute=1,
        id="daily_reset",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("scheduler started with %s jobs", len(scheduler.get_jobs()))


def shutdown() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
