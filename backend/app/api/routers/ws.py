"""WebSocket endpoint — the reason nobody has to press refresh."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.database import SessionLocal
from app.core.realtime import hub, topics_for
from app.core.security import decode_token
from app.models.user import User

logger = logging.getLogger("nirmol.ws")
router = APIRouter()

HEARTBEAT_SECONDS = 25


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str = Query(default="")) -> None:
    """Authenticate, subscribe to the caller's permitted topics, then stream."""
    if not token:
        token = ws.cookies.get("nirmol_access", "")
    if not token:
        await ws.close(code=4401, reason="Authentication required")
        return

    try:
        claims = decode_token(token, expected_type="access")
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        await ws.close(code=4401, reason="Invalid token")
        return

    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        if user is None or not user.is_active:
            await ws.close(code=4403, reason="Account unavailable")
            return
        topics = topics_for(user)
        # A house owner also listens on each of their own houses.
        if str(user.role) == "HOUSE_OWNER":
            from sqlalchemy import select

            from app.models.house import House

            house_ids = (
                await db.execute(select(House.id).where(House.owner_id == user.id))
            ).scalars().all()
            topics.update(f"house:{h}" for h in house_ids)

    conn = await hub.connect(ws, str(user.id), str(user.role), topics)

    async def _heartbeat() -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await hub.send_to(conn, "ping", {"stats": hub.stats})

    beat = asyncio.create_task(_heartbeat())
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            action = msg.get("action")
            topic = msg.get("topic", "")

            if action == "pong":
                continue
            if action == "subscribe" and _may_subscribe(user, topic):
                await hub.subscribe(conn, topic)
                await hub.send_to(conn, "subscribed", {"topic": topic})
            elif action == "unsubscribe":
                await hub.unsubscribe(conn, topic)
                await hub.send_to(conn, "unsubscribed", {"topic": topic})
            elif action == "ping":
                await hub.send_to(conn, "pong", {})
    except WebSocketDisconnect:
        pass
    except Exception:  # pragma: no cover - defensive
        logger.exception("websocket error")
    finally:
        beat.cancel()
        await hub.disconnect(conn)


def _may_subscribe(user: User, topic: str) -> bool:
    """A client may only widen its subscriptions within its own scope."""
    from app.models.enums import UserRole

    if not topic or ":" not in topic and topic not in ("city", "admin"):
        return False
    if user.role == UserRole.ADMIN:
        return True
    allowed = topics_for(user)
    if topic in allowed:
        return True
    # Landfill managers may follow any station's live fill level.
    if user.role == UserRole.LANDFILL_MANAGER and topic.startswith("sts:"):
        return True
    return False
