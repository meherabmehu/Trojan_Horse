"""In-process WebSocket hub with topic pub/sub and role-filtered fan-out.

Topics follow the pattern `<scope>:<uuid>` e.g. `sts:123…`, `area:456…`,
`house:789…`, `landfill:abc…`, plus the broadcast topic `city`.

For a multi-worker deployment swap `_LocalBroker` for a Redis pub/sub
backplane — the public API of `hub` stays identical.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("nirmol.ws")


def _default(obj: Any) -> Any:
    import uuid as _uuid
    from decimal import Decimal

    if isinstance(obj, (datetime,)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, _uuid.UUID):
        return str(obj)
    return str(obj)


class Connection:
    __slots__ = ("ws", "user_id", "role", "topics")

    def __init__(self, ws: WebSocket, user_id: str, role: str, topics: set[str]):
        self.ws = ws
        self.user_id = user_id
        self.role = role
        self.topics = topics


class ConnectionHub:
    def __init__(self) -> None:
        self._by_topic: dict[str, set[Connection]] = defaultdict(set)
        self._all: set[Connection] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, user_id: str, role: str, topics: set[str]) -> Connection:
        await ws.accept()
        conn = Connection(ws, user_id, role, topics)
        async with self._lock:
            self._all.add(conn)
            for t in topics:
                self._by_topic[t].add(conn)
        logger.info("ws connect user=%s role=%s topics=%s", user_id, role, sorted(topics))
        await self.send_to(conn, "connection.ready", {"topics": sorted(topics)})
        return conn

    async def disconnect(self, conn: Connection) -> None:
        async with self._lock:
            self._all.discard(conn)
            for t in list(conn.topics):
                self._by_topic[t].discard(conn)
                if not self._by_topic[t]:
                    self._by_topic.pop(t, None)
        logger.info("ws disconnect user=%s", conn.user_id)

    async def subscribe(self, conn: Connection, topic: str) -> None:
        async with self._lock:
            conn.topics.add(topic)
            self._by_topic[topic].add(conn)

    async def unsubscribe(self, conn: Connection, topic: str) -> None:
        async with self._lock:
            conn.topics.discard(topic)
            self._by_topic[topic].discard(conn)

    @staticmethod
    def _envelope(event: str, data: Any, topic: str | None = None) -> str:
        return json.dumps(
            {
                "event": event,
                "topic": topic,
                "data": data,
                "ts": datetime.now(timezone.utc).isoformat(),
            },
            default=_default,
        )

    async def send_to(self, conn: Connection, event: str, data: Any) -> None:
        try:
            await conn.ws.send_text(self._envelope(event, data))
        except Exception:  # pragma: no cover - client vanished
            await self.disconnect(conn)

    async def publish(self, topic: str, event: str, data: Any) -> int:
        """Fan out to every connection subscribed to `topic`."""
        payload = self._envelope(event, data, topic)
        targets = list(self._by_topic.get(topic, ()))
        dead: list[Connection] = []
        for conn in targets:
            try:
                await conn.ws.send_text(payload)
            except Exception:
                dead.append(conn)
        for conn in dead:
            await self.disconnect(conn)
        return len(targets) - len(dead)

    async def publish_many(self, topics: list[str], event: str, data: Any) -> int:
        seen: set[int] = set()
        sent = 0
        for topic in topics:
            for conn in list(self._by_topic.get(topic, ())):
                if id(conn) in seen:
                    continue
                seen.add(id(conn))
                try:
                    await conn.ws.send_text(self._envelope(event, data, topic))
                    sent += 1
                except Exception:
                    await self.disconnect(conn)
        return sent

    async def broadcast(self, event: str, data: Any) -> int:
        return await self.publish("city", event, data)

    @property
    def stats(self) -> dict[str, int]:
        return {
            "connections": len(self._all),
            "topics": len(self._by_topic),
        }


hub = ConnectionHub()


def topics_for(user) -> set[str]:
    """The topics a given user is entitled to listen on."""
    from app.models.enums import UserRole

    topics: set[str] = {f"user:{user.id}"}
    role = user.role
    if role == UserRole.ADMIN:
        topics.add("city")
        topics.add("admin")
    elif role == UserRole.AREA_HEAD and user.area_id:
        topics.add(f"area:{user.area_id}")
    elif role == UserRole.STS_MANAGER and user.sts_id:
        topics.add(f"sts:{user.sts_id}")
        if user.area_id:
            topics.add(f"area:{user.area_id}")
    elif role == UserRole.LANDFILL_MANAGER and user.landfill_id:
        topics.add(f"landfill:{user.landfill_id}")
        topics.add("city")  # landfill managers see every STS in the city
    elif role == UserRole.VAN_DRIVER:
        if user.area_id:
            topics.add(f"area:{user.area_id}")
    return topics
