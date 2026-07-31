"""Collection vans.

Problem-statement invariants enforced here:
  * a van MUST belong to a valid STS  -> sts_id NOT NULL + FK RESTRICT
  * a van can never exceed capacity   -> CHECK load <= capacity
  * a van may make at most TWO trips per day -> CHECK trips_today <= 2
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.enums import VanStatus
from app.models.types import COORD, GUID, KG, enum_column

if TYPE_CHECKING:
    from app.models.sts import STS
    from app.models.user import User


class Van(Base, TimestampMixin):
    __tablename__ = "vans"
    __table_args__ = (
        CheckConstraint("capacity_kg > 0", name="capacity_positive"),
        CheckConstraint(
            "current_load_kg >= 0 AND current_load_kg <= capacity_kg",
            name="load_within_capacity",
        ),
        CheckConstraint("trips_today >= 0 AND trips_today <= 2", name="max_two_trips_per_day"),
        CheckConstraint(
            "fuel_per_km_full >= fuel_per_km_empty", name="fuel_curve_monotonic"
        ),
        Index("ix_vans_sts_status", "sts_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    reg_number: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)

    # A van must belong to a valid STS — enforced by the database.
    sts_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("sts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    driver_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    capacity_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    current_load_kg: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    status: Mapped[VanStatus] = mapped_column(
        enum_column(VanStatus, "van_status"), default=VanStatus.IDLE, nullable=False, index=True
    )

    trips_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    trips_date: Mapped[Optional[date]] = mapped_column(Date)

    # Load-dependent fuel model: litres/km when empty and when fully loaded.
    fuel_per_km_empty: Mapped[float] = mapped_column(Float, default=0.14, nullable=False)
    fuel_per_km_full: Mapped[float] = mapped_column(Float, default=0.22, nullable=False)
    avg_speed_kmph: Mapped[float] = mapped_column(Float, default=18.0, nullable=False)

    lat: Mapped[Optional[Decimal]] = mapped_column(COORD)
    lng: Mapped[Optional[Decimal]] = mapped_column(COORD)

    sts: Mapped["STS"] = relationship("STS", back_populates="vans")
    driver: Mapped[Optional["User"]] = relationship("User", foreign_keys=[driver_id])

    @property
    def available_kg(self) -> float:
        return max(0.0, float(self.capacity_kg) - float(self.current_load_kg))

    @property
    def load_pct(self) -> float:
        if not self.capacity_kg:
            return 0.0
        return round(float(self.current_load_kg) / float(self.capacity_kg) * 100, 2)

    def trips_remaining(self, today: date) -> int:
        from app.core.config import settings

        used = self.trips_today if self.trips_date == today else 0
        return max(0, settings.MAX_VAN_TRIPS_PER_DAY - used)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Van {self.reg_number} {self.status}>"
