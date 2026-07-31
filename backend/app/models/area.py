"""Administrative areas (wards) of New Dhaka."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.types import COORD, GUID

if TYPE_CHECKING:
    from app.models.house import House
    from app.models.sts import STS
    from app.models.user import User


class Area(Base, TimestampMixin):
    __tablename__ = "areas"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(80), default="New Dhaka", nullable=False)

    head_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )

    center_lat: Mapped[Decimal] = mapped_column(COORD, nullable=False)
    center_lng: Mapped[Decimal] = mapped_column(COORD, nullable=False)
    population: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    head: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[head_user_id], post_update=True
    )
    members: Mapped[list["User"]] = relationship(
        "User", back_populates="area", foreign_keys="User.area_id"
    )
    houses: Mapped[list["House"]] = relationship("House", back_populates="area")
    stations: Mapped[list["STS"]] = relationship("STS", back_populates="area")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Area {self.code} {self.name}>"
