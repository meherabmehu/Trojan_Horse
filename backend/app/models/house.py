"""Houses — the origin of every waste custody chain."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.types import COORD, GUID, KG

if TYPE_CHECKING:
    from app.models.area import Area
    from app.models.user import User


class House(Base, TimestampMixin):
    __tablename__ = "houses"
    __table_args__ = (
        CheckConstraint("household_size > 0", name="household_size_positive"),
        CheckConstraint("avg_daily_kg >= 0", name="avg_daily_kg_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    house_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)

    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    area_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("areas.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    address: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[Decimal] = mapped_column(COORD, nullable=False)
    lng: Mapped[Decimal] = mapped_column(COORD, nullable=False)
    household_size: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    # Learned from history; seeds the AI priority + volume-anomaly baseline.
    avg_daily_kg: Mapped[Decimal] = mapped_column(KG, default=Decimal("4.0"), nullable=False)

    owner: Mapped[Optional["User"]] = relationship(
        "User", back_populates="houses", foreign_keys=[owner_id]
    )
    area: Mapped["Area"] = relationship("Area", back_populates="houses")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<House {self.house_code}>"
