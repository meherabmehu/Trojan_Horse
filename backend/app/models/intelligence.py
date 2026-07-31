"""Anomalies, complaints, notifications, audit trail and cached AI insights."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, new_uuid
from app.models.enums import (
    AnomalyType,
    ComplaintCategory,
    ComplaintStatus,
    Priority,
    Severity,
)
from app.models.types import BIGPK, GUID, JSONB, KG, enum_column


class Anomaly(Base):
    """Something the system believes should not have happened."""

    __tablename__ = "anomalies"
    __table_args__ = (
        Index("ix_anom_open", "severity", "detected_at"),
        Index("ix_anom_entity", "entity_type", "entity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    type: Mapped[AnomalyType] = mapped_column(
        enum_column(AnomalyType, "anomaly_type"), nullable=False, index=True
    )
    severity: Mapped[Severity] = mapped_column(
        enum_column(Severity, "anomaly_severity"), default=Severity.MEDIUM, nullable=False
    )

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    related_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )
    area_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("areas.id", ondelete="SET NULL"), index=True
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text)
    expected_value: Mapped[Optional[Decimal]] = mapped_column(KG)
    observed_value: Mapped[Optional[Decimal]] = mapped_column(KG)
    z_score: Mapped[Optional[float]] = mapped_column(Float)

    ai_explanation: Mapped[Optional[str]] = mapped_column(Text)
    ai_recommendation: Mapped[Optional[str]] = mapped_column(Text)
    ai_source: Mapped[Optional[str]] = mapped_column(String(24))

    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )
    resolution_note: Mapped[Optional[str]] = mapped_column(Text)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class Complaint(Base, TimestampMixin):
    """Citizen reports, auto-triaged by the AI layer."""

    __tablename__ = "complaints"
    __table_args__ = (Index("ix_complaints_status_time", "status", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    house_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("houses.id", ondelete="SET NULL")
    )
    area_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("areas.id", ondelete="SET NULL"), index=True
    )
    raised_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    category: Mapped[ComplaintCategory] = mapped_column(
        enum_column(ComplaintCategory, "complaint_category"),
        default=ComplaintCategory.OTHER,
        nullable=False,
    )
    status: Mapped[ComplaintStatus] = mapped_column(
        enum_column(ComplaintStatus, "complaint_status"),
        default=ComplaintStatus.OPEN,
        nullable=False,
        index=True,
    )
    priority: Mapped[Priority] = mapped_column(
        enum_column(Priority, "request_priority"), default=Priority.NORMAL, nullable=False
    )

    body: Mapped[str] = mapped_column(Text, nullable=False)
    ai_summary: Mapped[Optional[str]] = mapped_column(Text)
    ai_confidence: Mapped[Optional[float]] = mapped_column(Float)
    ai_source: Mapped[Optional[str]] = mapped_column(String(24))

    assigned_to: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )
    resolution_note: Mapped[Optional[str]] = mapped_column(Text)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notif_unread", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[Optional[str]] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(String(64), default="general", nullable=False)
    severity: Mapped[Severity] = mapped_column(
        enum_column(Severity, "anomaly_severity"), default=Severity.INFO, nullable=False
    )
    data: Mapped[Optional[dict]] = mapped_column(JSONB)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class AuditLog(Base):
    """Every mutating action, for accountability."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_user_time", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(BIGPK, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[Optional[str]] = mapped_column(String(40))
    entity_id: Mapped[Optional[uuid.UUID]] = mapped_column(GUID)
    before: Mapped[Optional[dict]] = mapped_column(JSONB)
    after: Mapped[Optional[dict]] = mapped_column(JSONB)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64))
    request_id: Mapped[Optional[str]] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class AIInsight(Base):
    """Cache + audit trail of every AI generation."""

    __tablename__ = "ai_insights"
    __table_args__ = (Index("ix_insight_scope", "kind", "scope_type", "scope_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_uuid)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    scope_type: Mapped[Optional[str]] = mapped_column(String(32))
    scope_id: Mapped[Optional[uuid.UUID]] = mapped_column(GUID)
    cache_key: Mapped[Optional[str]] = mapped_column(String(64), index=True)

    content: Mapped[Optional[str]] = mapped_column(Text)
    data: Mapped[Optional[dict]] = mapped_column(JSONB)
    model: Mapped[Optional[str]] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(24), default="fallback", nullable=False)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
