"""Landfills and their truck fleets."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, Date, Float, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.enums import TruckStatus
from app.models.types import COORD, GUID, KG, enum_column

if TYPE_CHECKING:
    from app.models.user import User


class Landfill(Base, TimestampMixin):
    __tablename__ = "landfills"
    __table_args__ = (
        CheckConstraint("capacity_tonnes > 0", name="capacity_positive"),
        CheckConstraint("current_tonnes >= 0", name="load_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(80), default="New Dhaka", nullable=False)

    manager_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )

    capacity_tonnes: Mapped[Decimal] = mapped_column(KG, nullable=False)
    current_tonnes: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    lat: Mapped[Decimal] = mapped_column(COORD, nullable=False)
    lng: Mapped[Decimal] = mapped_column(COORD, nullable=False)

    manager: Mapped[Optional["User"]] = relationship("User", foreign_keys=[manager_id])
    trucks: Mapped[list["Truck"]] = relationship("Truck", back_populates="landfill")

    @property
    def fill_pct(self) -> float:
        if not self.capacity_tonnes:
            return 0.0
        return round(float(self.current_tonnes) / float(self.capacity_tonnes) * 100, 2)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Landfill {self.code}>"


class Truck(Base, TimestampMixin):
    """Haulage trucks.

    Problem-statement invariants:
      * a truck MUST belong to an existing landfill -> FK NOT NULL RESTRICT
      * payload limit                               -> CHECK load <= capacity
      * no truck drives more than 8 hours a day     -> CHECK hours <= 8
      * fuel efficiency degrades with load          -> two-point fuel curve
    """

    __tablename__ = "trucks"
    __table_args__ = (
        CheckConstraint("capacity_kg > 0", name="capacity_positive"),
        CheckConstraint(
            "current_load_kg >= 0 AND current_load_kg <= capacity_kg",
            name="load_within_capacity",
        ),
        CheckConstraint(
            "hours_driven_today >= 0 AND hours_driven_today <= 8",
            name="max_eight_hours_per_day",
        ),
        CheckConstraint(
            "fuel_per_km_full >= fuel_per_km_empty", name="fuel_curve_monotonic"
        ),
        Index("ix_trucks_landfill_status", "landfill_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    reg_number: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)

    landfill_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("landfills.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    driver_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )

    capacity_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    current_load_kg: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    status: Mapped[TruckStatus] = mapped_column(
        enum_column(TruckStatus, "truck_status"),
        default=TruckStatus.IDLE,
        nullable=False,
        index=True,
    )

    hours_driven_today: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    hours_date: Mapped[Optional[date]] = mapped_column(Date)

    fuel_per_km_empty: Mapped[float] = mapped_column(Float, default=0.28, nullable=False)
    fuel_per_km_full: Mapped[float] = mapped_column(Float, default=0.52, nullable=False)
    avg_speed_kmph: Mapped[float] = mapped_column(Float, default=32.0, nullable=False)

    lat: Mapped[Optional[Decimal]] = mapped_column(COORD)
    lng: Mapped[Optional[Decimal]] = mapped_column(COORD)

    landfill: Mapped["Landfill"] = relationship("Landfill", back_populates="trucks")
    driver: Mapped[Optional["User"]] = relationship("User", foreign_keys=[driver_id])

    def hours_remaining(self, today: date) -> float:
        from app.core.config import settings

        used = self.hours_driven_today if self.hours_date == today else 0.0
        return max(0.0, settings.MAX_TRUCK_HOURS_PER_DAY - used)

    @property
    def load_pct(self) -> float:
        if not self.capacity_kg:
            return 0.0
        return round(float(self.current_load_kg) / float(self.capacity_kg) * 100, 2)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Truck {self.reg_number} {self.status}>"
