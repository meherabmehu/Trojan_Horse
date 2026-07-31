"""initial schema

Creates every table, enum, constraint and index for the Nirmol platform.

Revision ID: 0001
Revises:
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.core.database import Base
import app.models  # noqa: F401  — registers all tables on Base.metadata

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
    if bind.dialect.name == "postgresql":
        for enum_name in (
            "user_role",
            "van_status",
            "truck_status",
            "request_status",
            "request_priority",
            "trip_status",
            "truck_trip_status",
            "custody_stage",
            "waste_category",
            "anomaly_type",
            "anomaly_severity",
            "complaint_category",
            "complaint_status",
        ):
            op.execute(sa.text(f"DROP TYPE IF EXISTS {enum_name} CASCADE"))
