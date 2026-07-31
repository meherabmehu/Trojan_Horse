"""Operational models: requests, trips, collections and the custody ledger."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.enums import (
    CustodyStage,
    Priority,
    RequestStatus,
    TripStatus,
    TruckTripStatus,
    WasteCategory,
)
from app.models.types import BIGPK, COORD, GUID, JSONB, KG, enum_column


class PickupRequest(Base, TimestampMixin):
    """A house owner signalling that waste is ready for collection."""

    __tablename__ = "pickup_requests"
    __table_args__ = (
        CheckConstraint("est_kg >= 0", name="est_kg_non_negative"),
        # Hot path: a driver's pending queue for their area.
        Index(
            "ix_req_area_pending",
            "area_id",
            "priority",
            "requested_at",
            postgresql_where=None,
        ),
        Index("ix_req_house_time", "house_id", "requested_at"),
        Index("ix_req_sts_status", "sts_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    house_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("houses.id", ondelete="CASCADE"), nullable=False
    )
    area_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("areas.id", ondelete="RESTRICT"), nullable=False
    )
    sts_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("sts.id", ondelete="SET NULL")
    )

    status: Mapped[RequestStatus] = mapped_column(
        enum_column(RequestStatus, "request_status"),
        default=RequestStatus.PENDING,
        nullable=False,
        index=True,
    )
    priority: Mapped[Priority] = mapped_column(
        enum_column(Priority, "request_priority"), default=Priority.NORMAL, nullable=False
    )
    category: Mapped[WasteCategory] = mapped_column(
        enum_column(WasteCategory, "waste_category"), default=WasteCategory.MIXED, nullable=False
    )
    est_kg: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)

    claimed_by_van_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("vans.id", ondelete="SET NULL"), index=True
    )
    claimed_by_trip_id: Mapped[Optional[uuid.UUID]] = mapped_column(GUID)

    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    house = relationship("House", lazy="joined", innerjoin=True)

    @property
    def wait_hours(self) -> float:
        end = self.completed_at or datetime.now(self.requested_at.tzinfo)
        return round((end - self.requested_at).total_seconds() / 3600.0, 2)


class VanTrip(Base, TimestampMixin):
    """One of a van's (max two) daily runs."""

    __tablename__ = "van_trips"
    __table_args__ = (
        CheckConstraint("trip_number >= 1 AND trip_number <= 2", name="trip_number_range"),
        CheckConstraint("collected_kg >= 0", name="collected_non_negative"),
        Index("ix_vantrip_sts_active", "sts_id", "status", "started_at"),
        Index("ix_vantrip_van_time", "van_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    van_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("vans.id", ondelete="CASCADE"), nullable=False
    )
    driver_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )
    sts_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("sts.id", ondelete="RESTRICT"), nullable=False
    )

    trip_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[TripStatus] = mapped_column(
        enum_column(TripStatus, "trip_status"), default=TripStatus.ACTIVE, nullable=False
    )

    collected_kg: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    confirmed_kg: Mapped[Optional[Decimal]] = mapped_column(KG)
    variance_kg: Mapped[Optional[Decimal]] = mapped_column(KG)
    is_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_reason: Mapped[Optional[str]] = mapped_column(Text)

    distance_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fuel_litres: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    van = relationship("Van", lazy="joined")
    collections = relationship(
        "Collection", back_populates="trip", cascade="all, delete-orphan", lazy="selectin"
    )


class Collection(Base):
    """A single house-to-van hand-off."""

    __tablename__ = "collections"
    __table_args__ = (
        CheckConstraint("logged_kg > 0", name="logged_kg_positive"),
        Index("ix_collections_house_time", "house_id", "collected_at"),
        Index("ix_collections_trip", "van_trip_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    van_trip_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("van_trips.id", ondelete="CASCADE"), nullable=False
    )
    house_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("houses.id", ondelete="RESTRICT"), nullable=False
    )
    request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("pickup_requests.id", ondelete="SET NULL")
    )

    logged_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    category: Mapped[WasteCategory] = mapped_column(
        enum_column(WasteCategory, "waste_category"), default=WasteCategory.MIXED, nullable=False
    )
    lat: Mapped[Optional[Decimal]] = mapped_column(COORD)
    lng: Mapped[Optional[Decimal]] = mapped_column(COORD)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    trip = relationship("VanTrip", back_populates="collections")


class TruckRequest(Base, TimestampMixin):
    """An STS asking the landfill for a haulage truck."""

    __tablename__ = "truck_requests"
    __table_args__ = (
        CheckConstraint("pending_kg >= 0", name="pending_kg_non_negative"),
        Index("ix_truckreq_open", "landfill_id", "priority", "requested_at"),
        Index("ix_truckreq_sts_status", "sts_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    sts_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("sts.id", ondelete="CASCADE"), nullable=False
    )
    landfill_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("landfills.id", ondelete="RESTRICT"), nullable=False
    )
    requested_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )

    pending_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    sts_fill_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[RequestStatus] = mapped_column(
        enum_column(RequestStatus, "request_status"),
        default=RequestStatus.PENDING,
        nullable=False,
        index=True,
    )
    priority: Mapped[Priority] = mapped_column(
        enum_column(Priority, "request_priority"), default=Priority.NORMAL, nullable=False
    )
    auto_generated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)

    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    dispatched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    sts = relationship("STS", lazy="joined")


class TruckTrip(Base, TimestampMixin):
    """The full six-stage STS -> landfill haul, every stage timestamped."""

    __tablename__ = "truck_trips"
    __table_args__ = (
        CheckConstraint("loaded_kg >= 0", name="loaded_non_negative"),
        CheckConstraint("duration_hours >= 0", name="duration_non_negative"),
        Index("ix_trucktrips_truck", "truck_id", "dispatched_at"),
        Index("ix_trucktrips_status", "status", "dispatched_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    truck_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("trucks.id", ondelete="CASCADE"), nullable=False
    )
    truck_request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("truck_requests.id", ondelete="SET NULL")
    )
    sts_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("sts.id", ondelete="RESTRICT"), nullable=False
    )
    landfill_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("landfills.id", ondelete="RESTRICT"), nullable=False
    )
    dispatched_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )

    status: Mapped[TruckTripStatus] = mapped_column(
        enum_column(TruckTripStatus, "truck_trip_status"),
        default=TruckTripStatus.DISPATCHED,
        nullable=False,
    )

    loaded_kg: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    received_kg: Mapped[Optional[Decimal]] = mapped_column(KG)
    variance_kg: Mapped[Optional[Decimal]] = mapped_column(KG)
    is_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    distance_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fuel_litres: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    duration_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    predicted_fuel_litres: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    dispatched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    arrived_sts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    loaded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    departed_sts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    entered_landfill_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    exited_landfill_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    truck = relationship("Truck", lazy="joined")
    sts = relationship("STS", lazy="joined")


class CustodyEvent(Base):
    """Append-only, hash-chained ledger of every physical hand-off.

    UPDATE and DELETE are revoked on this table in the PostgreSQL migration;
    the chain of `prev_hash -> hash` makes silent tampering detectable.
    """

    __tablename__ = "custody_events"
    __table_args__ = (
        Index("ix_custody_chain", "chain_id", "id"),
        Index("ix_custody_entity", "entity_type", "entity_id", "occurred_at"),
        Index("ix_custody_stage_time", "stage", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(BIGPK, primary_key=True, autoincrement=True)
    chain_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    stage: Mapped[CustodyStage] = mapped_column(
        enum_column(CustodyStage, "custody_stage"), nullable=False
    )
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)

    kg_delta: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    lat: Mapped[Optional[Decimal]] = mapped_column(COORD)
    lng: Mapped[Optional[Decimal]] = mapped_column(COORD)
    payload: Mapped[Optional[dict]] = mapped_column(JSONB)

    prev_hash: Mapped[Optional[str]] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), nullable=False)

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
