"""Persistent notifications + live WebSocket delivery."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.realtime import hub
from app.models.enums import Severity
from app.models.intelligence import Notification


async def notify(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    title: str,
    body: str | None = None,
    topic: str = "general",
    severity: Severity = Severity.INFO,
    data: dict[str, Any] | None = None,
    push: bool = True,
) -> Notification:
    """Store a notification and push it to the user's live socket."""
    n = Notification(
        user_id=user_id,
        title=title,
        body=body,
        topic=topic,
        severity=severity,
        data=data or {},
    )
    db.add(n)
    await db.flush()

    if push:
        await hub.publish(
            f"user:{user_id}",
            "notification.new",
            {
                "id": str(n.id),
                "title": title,
                "body": body,
                "topic": topic,
                "severity": str(severity),
                "data": data or {},
            },
        )
    return n


async def notify_many(
    db: AsyncSession,
    *,
    user_ids: Iterable[uuid.UUID],
    title: str,
    body: str | None = None,
    topic: str = "general",
    severity: Severity = Severity.INFO,
    data: dict[str, Any] | None = None,
) -> int:
    count = 0
    for uid in user_ids:
        await notify(
            db, user_id=uid, title=title, body=body, topic=topic, severity=severity, data=data
        )
        count += 1
    return count


async def unread_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    from sqlalchemy import func

    return int(
        (
            await db.execute(
                select(func.count(Notification.id)).where(
                    Notification.user_id == user_id, Notification.is_read.is_(False)
                )
            )
        ).scalar_one()
    )


async def mark_read(db: AsyncSession, user_id: uuid.UUID, ids: list[uuid.UUID] | None = None) -> int:
    stmt = update(Notification).where(
        Notification.user_id == user_id, Notification.is_read.is_(False)
    )
    if ids:
        stmt = stmt.where(Notification.id.in_(ids))
    result = await db.execute(stmt.values(is_read=True))
    return int(result.rowcount or 0)
