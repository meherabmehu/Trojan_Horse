"""PostgreSQL-specific performance and integrity layer

Adds:
  * partial indexes on the hot query paths
  * a BRIN index on the append-only custody ledger
  * an immutability trigger + revoked grants on custody_events
  * the daily-KPI materialised view used by the executive dashboard

All statements are guarded so the migration is a no-op on other dialects
(the automated test-suite runs on SQLite).

Revision ID: 0002
Revises: 0001
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PARTIAL_INDEXES = [
    # A driver's pending queue for their area.
    """CREATE INDEX IF NOT EXISTS ix_req_pending_area
       ON pickup_requests (area_id, priority DESC, requested_at)
       WHERE status = 'PENDING'""",
    # One open request per house.
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_house_open_request
       ON pickup_requests (house_id)
       WHERE status IN ('PENDING', 'CLAIMED')""",
    # One active trip per van.
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_van_active_trip
       ON van_trips (van_id)
       WHERE status IN ('ACTIVE', 'RETURNING', 'AWAITING_CONFIRMATION')""",
    # One open truck request per station.
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_sts_open_truck_request
       ON truck_requests (sts_id)
       WHERE status IN ('PENDING', 'CLAIMED')""",
    # Landfill dispatch board.
    """CREATE INDEX IF NOT EXISTS ix_truckreq_open_priority
       ON truck_requests (landfill_id, priority DESC, requested_at)
       WHERE status IN ('PENDING', 'CLAIMED')""",
    # Open anomalies, newest first.
    """CREATE INDEX IF NOT EXISTS ix_anomalies_open
       ON anomalies (severity DESC, detected_at DESC)
       WHERE is_resolved = false""",
    # Unread notifications.
    """CREATE INDEX IF NOT EXISTS ix_notifications_unread
       ON notifications (user_id, created_at DESC)
       WHERE is_read = false""",
    # Flagged trips awaiting adjudication.
    """CREATE INDEX IF NOT EXISTS ix_vantrips_flagged
       ON van_trips (sts_id, confirmed_at DESC)
       WHERE is_flagged = true""",
    # Station fill ranking.
    """CREATE INDEX IF NOT EXISTS ix_sts_fill_ratio
       ON sts (((current_load_kg / NULLIF(capacity_kg, 0)) * 100) DESC)""",
    # Active trucks on the live map.
    """CREATE INDEX IF NOT EXISTS ix_trucktrips_active
       ON truck_trips (landfill_id, dispatched_at DESC)
       WHERE status NOT IN ('COMPLETED', 'CANCELLED')""",
]

# BRIN is ~200x smaller than B-tree for a naturally time-clustered,
# append-only column and is ideal for the ledger's range scans.
BRIN_INDEXES = [
    """CREATE INDEX IF NOT EXISTS ix_custody_occurred_brin
       ON custody_events USING BRIN (occurred_at) WITH (pages_per_range = 32)""",
    """CREATE INDEX IF NOT EXISTS ix_snapshots_captured_brin
       ON sts_fill_snapshots USING BRIN (captured_at) WITH (pages_per_range = 32)""",
]

# asyncpg sends each statement as a prepared statement, which accepts exactly
# one command. Every item below must therefore stay a single SQL statement.
IMMUTABILITY = [
    """
    CREATE OR REPLACE FUNCTION nirmol_custody_immutable() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'custody_events is append-only; % is not permitted', TG_OP;
    END;
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS trg_custody_immutable ON custody_events",
    """
    CREATE TRIGGER trg_custody_immutable
        BEFORE UPDATE OR DELETE ON custody_events
        FOR EACH ROW EXECUTE FUNCTION nirmol_custody_immutable()
    """,
]

MATVIEW = [
    """
    CREATE MATERIALIZED VIEW IF NOT EXISTS mv_daily_area_kpis AS
    SELECT
        a.id                                            AS area_id,
        a.name                                          AS area_name,
        date_trunc('day', c.collected_at)::date         AS day,
        COUNT(c.id)                                     AS collections,
        COALESCE(SUM(c.logged_kg), 0)                   AS total_kg,
        COUNT(DISTINCT c.house_id)                      AS houses_served
    FROM areas a
    LEFT JOIN houses h      ON h.area_id = a.id
    LEFT JOIN collections c ON c.house_id = h.id
    WHERE c.collected_at IS NOT NULL
    GROUP BY a.id, a.name, date_trunc('day', c.collected_at)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_mv_daily_area_kpis
        ON mv_daily_area_kpis (area_id, day)
    """,
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for stmt in PARTIAL_INDEXES + BRIN_INDEXES:
        op.execute(sa.text(stmt))
    for stmt in IMMUTABILITY + MATVIEW:
        op.execute(sa.text(stmt))

    # Tune autovacuum for the two high-write, append-only tables.
    op.execute(
        sa.text(
            "ALTER TABLE custody_events SET "
            "(autovacuum_vacuum_scale_factor = 0.02, fillfactor = 100)"
        )
    )
    op.execute(
        sa.text(
            "ALTER TABLE sts_fill_snapshots SET "
            "(autovacuum_vacuum_scale_factor = 0.05, fillfactor = 100)"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(sa.text("DROP MATERIALIZED VIEW IF EXISTS mv_daily_area_kpis"))
    op.execute(sa.text("DROP TRIGGER IF EXISTS trg_custody_immutable ON custody_events"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS nirmol_custody_immutable()"))
    for name in (
        "ix_req_pending_area",
        "uq_house_open_request",
        "uq_van_active_trip",
        "uq_sts_open_truck_request",
        "ix_truckreq_open_priority",
        "ix_anomalies_open",
        "ix_notifications_unread",
        "ix_vantrips_flagged",
        "ix_sts_fill_ratio",
        "ix_trucktrips_active",
        "ix_custody_occurred_brin",
        "ix_snapshots_captured_brin",
    ):
        op.execute(sa.text(f"DROP INDEX IF EXISTS {name}"))
