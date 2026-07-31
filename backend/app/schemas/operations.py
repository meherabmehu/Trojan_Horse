"""Contracts for the operational flow: requests, trips, collections, dispatch."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import (
    AnomalyType,
    ComplaintCategory,
    ComplaintStatus,
    Priority,
    RequestStatus,
    Severity,
    TripStatus,
    TruckTripStatus,
    WasteCategory,
)
from app.schemas.common import ORMModel

# ----------------------------------------------------------- Pickup requests


class PickupRequestCreate(BaseModel):
    house_id: uuid.UUID | None = None  # defaults to the caller's only house
    est_kg: float = Field(default=0, ge=0, le=1000)
    category: WasteCategory = WasteCategory.MIXED
    note: str | None = Field(default=None, max_length=500)


class PickupRequestOut(ORMModel):
    id: uuid.UUID
    house_id: uuid.UUID
    area_id: uuid.UUID
    sts_id: uuid.UUID | None = None
    status: RequestStatus
    priority: Priority
    category: WasteCategory
    est_kg: float
    note: str | None = None
    claimed_by_van_id: uuid.UUID | None = None
    requested_at: datetime
    claimed_at: datetime | None = None
    completed_at: datetime | None = None
    wait_hours: float = 0.0


class QueueItem(PickupRequestOut):
    """A pending request as the driver sees it, enriched by the route optimiser."""

    house_code: str
    address: str
    lat: float
    lng: float
    distance_km: float = 0.0
    eta_minutes: int = 0
    sequence: int = 0
    score: float = 0.0
    reason: str | None = None


# ------------------------------------------------------------------- Van trips


class VanTripStart(BaseModel):
    van_id: uuid.UUID | None = None  # defaults to the driver's assigned van


class CollectRequest(BaseModel):
    house_id: uuid.UUID
    logged_kg: float = Field(gt=0, le=5000)
    request_id: uuid.UUID | None = None
    category: WasteCategory = WasteCategory.MIXED
    lat: float | None = None
    lng: float | None = None


class CollectionOut(ORMModel):
    id: uuid.UUID
    van_trip_id: uuid.UUID
    house_id: uuid.UUID
    request_id: uuid.UUID | None = None
    logged_kg: float
    category: WasteCategory
    collected_at: datetime
    house_code: str | None = None


class VanTripOut(ORMModel):
    id: uuid.UUID
    van_id: uuid.UUID
    driver_id: uuid.UUID | None = None
    sts_id: uuid.UUID
    trip_number: int
    status: TripStatus
    collected_kg: float
    confirmed_kg: float | None = None
    variance_kg: float | None = None
    is_flagged: bool
    flag_reason: str | None = None
    distance_km: float
    fuel_litres: float
    started_at: datetime
    returned_at: datetime | None = None
    confirmed_at: datetime | None = None
    van_reg: str | None = None
    driver_name: str | None = None
    stops: int = 0


class CollectResult(BaseModel):
    collection: CollectionOut
    van_load_kg: float
    van_capacity_kg: float
    remaining_capacity_kg: float
    trip_collected_kg: float
    load_pct: float


class TripConfirm(BaseModel):
    confirmed_kg: float = Field(ge=0, le=100_000)
    flag: bool = False
    note: str | None = Field(default=None, max_length=500)


# --------------------------------------------------------- Truck requests


class TruckRequestCreate(BaseModel):
    sts_id: uuid.UUID | None = None  # defaults to the manager's station
    landfill_id: uuid.UUID | None = None  # defaults to the nearest landfill
    pending_kg: float | None = Field(default=None, ge=0)
    priority: Priority = Priority.NORMAL
    note: str | None = Field(default=None, max_length=500)


class TruckRequestOut(ORMModel):
    id: uuid.UUID
    sts_id: uuid.UUID
    landfill_id: uuid.UUID
    requested_by: uuid.UUID | None = None
    pending_kg: float
    sts_fill_pct: float
    status: RequestStatus
    priority: Priority
    auto_generated: bool
    note: str | None = None
    requested_at: datetime
    dispatched_at: datetime | None = None
    sts_name: str | None = None
    sts_code: str | None = None
    waiting_minutes: int = 0


class TruckSuggestion(BaseModel):
    """One entry of the ranked recommendation the landfill manager sees."""

    truck_id: uuid.UUID
    reg_number: str
    capacity_kg: float
    current_load_kg: float
    hours_remaining: float
    distance_km: float
    est_duration_hours: float
    est_fuel_litres: float
    fuel_per_tonne: float
    payload_kg: float
    utilisation_pct: float
    score: float
    rank: int
    recommended: bool = False
    reasons: list[str] = Field(default_factory=list)


class TruckSuggestionResponse(BaseModel):
    request_id: uuid.UUID | None = None
    sts_id: uuid.UUID
    pending_kg: float
    candidates: list[TruckSuggestion]
    rejected: list[dict] = Field(default_factory=list)
    narrative: str | None = None
    ai_source: str = "fallback"


class DispatchRequest(BaseModel):
    truck_id: uuid.UUID
    truck_request_id: uuid.UUID | None = None
    sts_id: uuid.UUID | None = None


class LogAmount(BaseModel):
    amount_kg: float = Field(ge=0, le=1_000_000)
    note: str | None = None


class TruckTripOut(ORMModel):
    id: uuid.UUID
    truck_id: uuid.UUID
    truck_request_id: uuid.UUID | None = None
    sts_id: uuid.UUID
    landfill_id: uuid.UUID
    status: TruckTripStatus
    loaded_kg: float
    received_kg: float | None = None
    variance_kg: float | None = None
    is_flagged: bool
    distance_km: float
    fuel_litres: float
    predicted_fuel_litres: float
    duration_hours: float
    dispatched_at: datetime
    arrived_sts_at: datetime | None = None
    loaded_at: datetime | None = None
    departed_sts_at: datetime | None = None
    entered_landfill_at: datetime | None = None
    received_at: datetime | None = None
    exited_landfill_at: datetime | None = None
    truck_reg: str | None = None
    sts_code: str | None = None
    progress_pct: float = 0.0
    est_lat: float | None = None
    est_lng: float | None = None


# ------------------------------------------------------------- Custody chain


class CustodyEventOut(ORMModel):
    id: int
    chain_id: uuid.UUID
    stage: str
    actor_id: uuid.UUID | None = None
    actor_name: str | None = None
    entity_type: str
    entity_id: uuid.UUID
    kg_delta: float
    payload: dict | None = None
    hash: str
    prev_hash: str | None = None
    occurred_at: datetime


class ChainVerification(BaseModel):
    chain_id: uuid.UUID
    events: list[CustodyEventOut]
    intact: bool
    broken_at: int | None = None
    total_kg_in: float = 0.0
    total_kg_out: float = 0.0
    leakage_kg: float = 0.0


# ------------------------------------------------------- Anomalies & complaints


class AnomalyOut(ORMModel):
    id: uuid.UUID
    type: AnomalyType
    severity: Severity
    entity_type: str
    entity_id: uuid.UUID
    related_user_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    title: str
    detail: str | None = None
    expected_value: float | None = None
    observed_value: float | None = None
    z_score: float | None = None
    ai_explanation: str | None = None
    ai_recommendation: str | None = None
    ai_source: str | None = None
    is_resolved: bool
    resolution_note: str | None = None
    detected_at: datetime


class AnomalyResolve(BaseModel):
    resolution_note: str = Field(min_length=3, max_length=1000)


class ComplaintCreate(BaseModel):
    body: str = Field(min_length=5, max_length=2000)
    house_id: uuid.UUID | None = None
    category: ComplaintCategory | None = None


class ComplaintOut(ORMModel):
    id: uuid.UUID
    house_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    raised_by: uuid.UUID | None = None
    category: ComplaintCategory
    status: ComplaintStatus
    priority: Priority
    body: str
    ai_summary: str | None = None
    ai_confidence: float | None = None
    ai_source: str | None = None
    assigned_to: uuid.UUID | None = None
    resolution_note: str | None = None
    created_at: datetime


class ComplaintUpdate(BaseModel):
    status: ComplaintStatus | None = None
    priority: Priority | None = None
    assigned_to: uuid.UUID | None = None
    resolution_note: str | None = None


# ---------------------------------------------------------------- Notifications


class NotificationOut(ORMModel):
    id: uuid.UUID
    title: str
    body: str | None = None
    topic: str
    severity: Severity
    data: dict | None = None
    is_read: bool
    created_at: datetime
