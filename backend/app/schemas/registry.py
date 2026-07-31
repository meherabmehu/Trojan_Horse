"""Contracts for the digital-twin registry: areas, houses, STS, vans, landfills, trucks."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import TruckStatus, VanStatus
from app.schemas.common import ORMModel

# --------------------------------------------------------------------- Area


class AreaCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=16)
    center_lat: float = Field(ge=-90, le=90)
    center_lng: float = Field(ge=-180, le=180)
    population: int = Field(default=0, ge=0)
    head_user_id: uuid.UUID | None = None


class AreaUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    population: int | None = Field(default=None, ge=0)
    head_user_id: uuid.UUID | None = None
    center_lat: float | None = Field(default=None, ge=-90, le=90)
    center_lng: float | None = Field(default=None, ge=-180, le=180)


class AreaOut(ORMModel):
    id: uuid.UUID
    name: str
    code: str
    city: str
    center_lat: float
    center_lng: float
    population: int
    head_user_id: uuid.UUID | None = None


class AreaSummary(AreaOut):
    house_count: int = 0
    sts_count: int = 0
    van_count: int = 0
    pending_requests: int = 0


# -------------------------------------------------------------------- House


class HouseCreate(BaseModel):
    house_code: str = Field(min_length=2, max_length=24)
    area_id: uuid.UUID
    address: str = Field(min_length=4)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    owner_id: uuid.UUID | None = None
    household_size: int = Field(default=4, ge=1, le=50)
    avg_daily_kg: float = Field(default=4.0, ge=0, le=500)


class HouseUpdate(BaseModel):
    address: str | None = None
    owner_id: uuid.UUID | None = None
    household_size: int | None = Field(default=None, ge=1, le=50)
    avg_daily_kg: float | None = Field(default=None, ge=0, le=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


class HouseOut(ORMModel):
    id: uuid.UUID
    house_code: str
    area_id: uuid.UUID
    owner_id: uuid.UUID | None = None
    address: str
    lat: float
    lng: float
    household_size: int
    avg_daily_kg: float


# ---------------------------------------------------------------------- STS


class STSCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=16)
    area_id: uuid.UUID
    capacity_kg: float = Field(gt=0, le=10_000_000)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    manager_id: uuid.UUID | None = None
    fill_threshold_pct: float = Field(default=80.0, gt=0, le=100)


class STSUpdate(BaseModel):
    name: str | None = None
    capacity_kg: float | None = Field(default=None, gt=0)
    manager_id: uuid.UUID | None = None
    fill_threshold_pct: float | None = Field(default=None, gt=0, le=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


class STSOut(ORMModel):
    id: uuid.UUID
    name: str
    code: str
    area_id: uuid.UUID
    manager_id: uuid.UUID | None = None
    capacity_kg: float
    current_load_kg: float
    fill_pct: float = 0.0
    available_kg: float = 0.0
    lat: float
    lng: float
    fill_threshold_pct: float
    last_emptied_at: datetime | None = None


class STSLive(STSOut):
    """Everything the STS control room needs, in one payload."""

    waiting_houses: int = 0
    vans_collecting: int = 0
    vans_returning: int = 0
    vans_idle: int = 0
    incoming_kg: float = 0.0
    open_truck_request: bool = False
    projected_full_at: datetime | None = None
    projected_minutes: int | None = None


# ---------------------------------------------------------------------- Van


class VanCreate(BaseModel):
    reg_number: str = Field(min_length=3, max_length=24)
    # A van must belong to a valid STS — required, validated against the DB.
    sts_id: uuid.UUID
    capacity_kg: float = Field(gt=0, le=100_000)
    driver_id: uuid.UUID | None = None
    fuel_per_km_empty: float = Field(default=0.14, gt=0, le=10)
    fuel_per_km_full: float = Field(default=0.22, gt=0, le=20)
    avg_speed_kmph: float = Field(default=18.0, gt=0, le=120)


class VanUpdate(BaseModel):
    sts_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None
    capacity_kg: float | None = Field(default=None, gt=0)
    status: VanStatus | None = None
    fuel_per_km_empty: float | None = Field(default=None, gt=0)
    fuel_per_km_full: float | None = Field(default=None, gt=0)


class VanOut(ORMModel):
    id: uuid.UUID
    reg_number: str
    sts_id: uuid.UUID
    driver_id: uuid.UUID | None = None
    capacity_kg: float
    current_load_kg: float
    load_pct: float = 0.0
    available_kg: float = 0.0
    status: VanStatus
    trips_today: int
    trips_remaining: int = 2
    fuel_per_km_empty: float
    fuel_per_km_full: float
    lat: float | None = None
    lng: float | None = None
    driver_name: str | None = None


# ----------------------------------------------------------------- Landfill


class LandfillCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=16)
    capacity_tonnes: float = Field(gt=0)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    manager_id: uuid.UUID | None = None


class LandfillUpdate(BaseModel):
    name: str | None = None
    capacity_tonnes: float | None = Field(default=None, gt=0)
    manager_id: uuid.UUID | None = None


class LandfillOut(ORMModel):
    id: uuid.UUID
    name: str
    code: str
    manager_id: uuid.UUID | None = None
    capacity_tonnes: float
    current_tonnes: float
    fill_pct: float = 0.0
    lat: float
    lng: float


# -------------------------------------------------------------------- Truck


class TruckCreate(BaseModel):
    reg_number: str = Field(min_length=3, max_length=24)
    # A truck must belong to an existing landfill.
    landfill_id: uuid.UUID
    capacity_kg: float = Field(gt=0, le=1_000_000)
    driver_id: uuid.UUID | None = None
    fuel_per_km_empty: float = Field(default=0.28, gt=0, le=10)
    fuel_per_km_full: float = Field(default=0.52, gt=0, le=20)
    avg_speed_kmph: float = Field(default=32.0, gt=0, le=120)


class TruckUpdate(BaseModel):
    landfill_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None
    capacity_kg: float | None = Field(default=None, gt=0)
    status: TruckStatus | None = None
    fuel_per_km_empty: float | None = Field(default=None, gt=0)
    fuel_per_km_full: float | None = Field(default=None, gt=0)


class TruckOut(ORMModel):
    id: uuid.UUID
    reg_number: str
    landfill_id: uuid.UUID
    driver_id: uuid.UUID | None = None
    capacity_kg: float
    current_load_kg: float
    load_pct: float = 0.0
    status: TruckStatus
    hours_driven_today: float
    hours_remaining: float = 8.0
    fuel_per_km_empty: float
    fuel_per_km_full: float
    avg_speed_kmph: float
    lat: float | None = None
    lng: float | None = None
    driver_name: str | None = None
