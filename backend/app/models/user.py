"""User accounts and the six-role permission hierarchy."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, Float, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.enums import UserRole
from app.models.types import GUID, enum_column

if TYPE_CHECKING:
    from app.models.area import Area
    from app.models.house import House


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_role_area", "role", "area_id"),
        Index("ix_users_active_role", "role", postgresql_where=None),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(32))
    role: Mapped[UserRole] = mapped_column(
        enum_column(UserRole, "user_role"), nullable=False, index=True
    )

    # Scope anchors — which slice of the city this user is allowed to see.
    area_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("areas.id", ondelete="SET NULL"), index=True
    )
    sts_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("sts.id", ondelete="SET NULL"), index=True
    )
    landfill_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("landfills.id", ondelete="SET NULL"), index=True
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Rolling reliability score (0-100) driven by weight-variance history.
    trust_score: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    avatar_seed: Mapped[Optional[str]] = mapped_column(String(64))

    area: Mapped[Optional["Area"]] = relationship(
        "Area", foreign_keys=[area_id], back_populates="members"
    )
    houses: Mapped[list["House"]] = relationship(
        "House", back_populates="owner", foreign_keys="House.owner_id"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User {self.email} {self.role}>"

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN


class RefreshToken(Base):
    """Rotating refresh tokens with reuse detection."""

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    user_agent: Mapped[Optional[str]] = mapped_column(String(256))

    from datetime import datetime as _dt

    from sqlalchemy import DateTime as _DateTime
    from sqlalchemy import func as _func

    expires_at: Mapped[_dt] = mapped_column(_DateTime(timezone=True), nullable=False)
    created_at: Mapped[_dt] = mapped_column(
        _DateTime(timezone=True), server_default=_func.now(), nullable=False
    )
