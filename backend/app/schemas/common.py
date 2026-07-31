"""Shared response envelopes and pagination primitives."""
from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None
    has_more: bool = False
    total: int | None = None


class Message(BaseModel):
    message: str
    ok: bool = True


class GeoPoint(BaseModel):
    lat: float
    lng: float


def encode_cursor(ts: datetime, row_id: Any) -> str:
    raw = json.dumps({"t": ts.isoformat(), "i": str(row_id)})
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str] | None:
    try:
        pad = "=" * (-len(cursor) % 4)
        raw = json.loads(base64.urlsafe_b64decode(cursor + pad).decode())
        return datetime.fromisoformat(raw["t"]), raw["i"]
    except Exception:
        return None


class PaginationParams(BaseModel):
    limit: int = Field(default=50, ge=1, le=200)
    cursor: str | None = None


class AIResponse(BaseModel):
    """Every AI endpoint returns this so the UI can badge the source."""

    content: str
    data: dict[str, Any] = Field(default_factory=dict)
    source: str = "fallback"  # "groq" | "gemini" | "fallback"
    model: str | None = None
    latency_ms: int | None = None
    cached: bool = False
