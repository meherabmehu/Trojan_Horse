"""Secondary Transfer Stations — the midpoint of the waste chain."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.types import BIGPK, COORD, GUID, KG

if TYPE_CHECKING:
    from app.models.area import Area
    from app.models.user import User
    from app.models.van import Van


class STS(Base, TimestampMixin):
    __tablename__ = "sts"
    __table_args__ = (
        CheckConstraint("capacity_kg > 0", name="capacity_positive"),
        CheckConstraint(
            "current_load_kg >= 0 AND current_load_kg <= capacity_kg",
            name="load_within_capacity",
        ),
        CheckConstraint(
            "fill_threshold_pct > 0 AND fill_threshold_pct <= 100",
            name="threshold_range",
        ),
        Index("ix_sts_area_code", "area_id", "code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)

    area_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("areas.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    manager_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )

    capacity_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    current_load_kg: Mapped[Decimal] = mapped_column(KG, default=Decimal("0"), nullable=False)
    lat: Mapped[Decimal] = mapped_column(COORD, nullable=False)
    lng: Mapped[Decimal] = mapped_column(COORD, nullable=False)

    # When fill % crosses this, a truck request becomes due.
    fill_threshold_pct: Mapped[float] = mapped_column(Float, default=80.0, nullable=False)
    last_emptied_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    area: Mapped["Area"] = relationship("Area", back_populates="stations")
    manager: Mapped[Optional["User"]] = relationship("User", foreign_keys=[manager_id])
    vans: Mapped[list["Van"]] = relationship("Van", back_populates="sts")

    @property
    def fill_pct(self) -> float:
        if not self.capacity_kg:
            return 0.0
        return round(float(self.current_load_kg) / float(self.capacity_kg) * 100, 2)

    @property
    def available_kg(self) -> float:
        return max(0.0, float(self.capacity_kg) - float(self.current_load_kg))

    def __repr__(self) -> str:  # pragma: no cover
        return f"<STS {self.code} {self.fill_pct}%>"


class STSFillSnapshot(Base):
    """Append-only time-series feeding the fill forecaster."""

    __tablename__ = "sts_fill_snapshots"
    __table_args__ = (Index("ix_fill_sts_time", "sts_id", "captured_at"),)

    id: Mapped[int] = mapped_column(BIGPK, primary_key=True, autoincrement=True)
    sts_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("sts.id", ondelete="CASCADE"), nullable=False
    )
    load_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    fill_pct: Mapped[float] = mapped_column(Float, nullable=False)
    inflow_rate_kg_h: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
