"""The chain-of-custody ledger.

Every physical hand-off appends one immutable, hash-linked row. This is what
turns "we think the truck came" into "here is the signed chain, and it is intact".
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import chain_hash
from app.models.enums import CustodyStage
from app.models.operations import CustodyEvent


async def append_event(
    db: AsyncSession,
    *,
    chain_id: uuid.UUID,
    stage: CustodyStage,
    entity_type: str,
    entity_id: uuid.UUID,
    actor_id: uuid.UUID | None = None,
    kg_delta: float | Decimal = 0,
    lat: float | None = None,
    lng: float | None = None,
    payload: dict[str, Any] | None = None,
) -> CustodyEvent:
    """Append one link to the chain, hashed against its predecessor."""
    prev = (
        await db.execute(
            select(CustodyEvent.hash)
            .where(CustodyEvent.chain_id == chain_id)
            .order_by(CustodyEvent.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    body = json.dumps(
        {
            "chain": str(chain_id),
            "stage": str(stage),
            "entity": f"{entity_type}:{entity_id}",
            "actor": str(actor_id) if actor_id else None,
            "kg": float(kg_delta),
            "payload": payload or {},
        },
        sort_keys=True,
        default=str,
    )

    event = CustodyEvent(
        chain_id=chain_id,
        stage=stage,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        kg_delta=Decimal(str(round(float(kg_delta), 2))),
        lat=Decimal(str(lat)) if lat is not None else None,
        lng=Decimal(str(lng)) if lng is not None else None,
        payload=payload,
        prev_hash=prev,
        hash=chain_hash(prev, body),
    )
    db.add(event)
    await db.flush()
    return event


async def get_chain(db: AsyncSession, chain_id: uuid.UUID) -> list[CustodyEvent]:
    result = await db.execute(
        select(CustodyEvent)
        .where(CustodyEvent.chain_id == chain_id)
        .order_by(CustodyEvent.id.asc())
    )
    return list(result.scalars().all())


def verify_chain(events: list[CustodyEvent]) -> tuple[bool, int | None]:
    """Recompute every hash link. Returns (intact, first_broken_event_id)."""
    prev_hash: str | None = None
    for e in events:
        body = json.dumps(
            {
                "chain": str(e.chain_id),
                "stage": str(e.stage),
                "entity": f"{e.entity_type}:{e.entity_id}",
                "actor": str(e.actor_id) if e.actor_id else None,
                "kg": float(e.kg_delta),
                "payload": e.payload or {},
            },
            sort_keys=True,
            default=str,
        )
        if e.prev_hash != prev_hash or e.hash != chain_hash(prev_hash, body):
            return False, e.id
        prev_hash = e.hash
    return True, None


# Stages that add waste to the chain vs. stages that discharge it.
_INBOUND = {CustodyStage.VAN_COLLECT, CustodyStage.STS_CONFIRM, CustodyStage.TRUCK_LOAD}
_OUTBOUND = {CustodyStage.LANDFILL_RECEIVE}


def chain_balance(events: list[CustodyEvent]) -> tuple[float, float, float]:
    """Returns (kg_collected_at_source, kg_delivered_to_landfill, leakage_kg)."""
    collected = sum(
        float(e.kg_delta) for e in events if e.stage == CustodyStage.VAN_COLLECT
    )
    delivered = sum(
        float(e.kg_delta) for e in events if e.stage == CustodyStage.LANDFILL_RECEIVE
    )
    return round(collected, 2), round(delivered, 2), round(collected - delivered, 2)
