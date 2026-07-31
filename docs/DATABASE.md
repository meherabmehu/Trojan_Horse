# Database Design — PostgreSQL 16

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ HOUSES : owns
    USERS ||--o{ VANS : drives
    USERS ||--o{ STS : manages
    USERS ||--o{ LANDFILLS : manages
    USERS ||--o{ AREAS : heads
    USERS ||--o{ AUDIT_LOGS : performs
    USERS ||--o{ NOTIFICATIONS : receives

    AREAS ||--o{ HOUSES : contains
    AREAS ||--o{ STS : contains

    STS ||--o{ VANS : "home base of"
    STS ||--o{ PICKUP_REQUESTS : "destination of"
    STS ||--o{ VAN_TRIPS : "receives"
    STS ||--o{ TRUCK_REQUESTS : raises
    STS ||--o{ STS_FILL_SNAPSHOTS : records

    LANDFILLS ||--o{ TRUCKS : owns
    LANDFILLS ||--o{ TRUCK_TRIPS : "destination of"

    HOUSES ||--o{ PICKUP_REQUESTS : raises
    HOUSES ||--o{ COLLECTIONS : "source of"

    VANS ||--o{ VAN_TRIPS : performs
    VAN_TRIPS ||--o{ COLLECTIONS : contains
    PICKUP_REQUESTS ||--o| COLLECTIONS : fulfilled_by

    TRUCKS ||--o{ TRUCK_TRIPS : performs
    TRUCK_REQUESTS ||--o| TRUCK_TRIPS : fulfilled_by

    COLLECTIONS ||--o{ CUSTODY_EVENTS : emits
    VAN_TRIPS ||--o{ CUSTODY_EVENTS : emits
    TRUCK_TRIPS ||--o{ CUSTODY_EVENTS : emits
    CUSTODY_EVENTS ||--o| ANOMALIES : may_trigger

    USERS {
        uuid id PK
        citext email UK
        varchar password_hash
        varchar full_name
        varchar phone
        user_role role
        uuid area_id FK "nullable"
        boolean is_active
        float trust_score
        timestamptz created_at
    }

    AREAS {
        uuid id PK
        varchar name UK
        varchar code UK
        uuid head_user_id FK
        numeric center_lat
        numeric center_lng
        int population
        timestamptz created_at
    }

    HOUSES {
        uuid id PK
        varchar house_code UK
        uuid owner_id FK
        uuid area_id FK
        text address
        numeric lat
        numeric lng
        int household_size
        numeric avg_daily_kg
        timestamptz created_at
    }

    STS {
        uuid id PK
        varchar name UK
        varchar code UK
        uuid area_id FK
        uuid manager_id FK
        numeric capacity_kg
        numeric current_load_kg
        numeric lat
        numeric lng
        numeric fill_threshold_pct
        timestamptz last_emptied_at
    }

    VANS {
        uuid id PK
        varchar reg_number UK
        uuid sts_id FK "NOT NULL - enforced"
        uuid driver_id FK
        numeric capacity_kg
        numeric current_load_kg
        van_status status
        int trips_today
        date trips_date
        numeric fuel_per_km_empty
        numeric fuel_per_km_full
        numeric lat
        numeric lng
    }

    TRUCKS {
        uuid id PK
        varchar reg_number UK
        uuid landfill_id FK "NOT NULL - enforced"
        uuid driver_id FK
        numeric capacity_kg
        numeric current_load_kg
        truck_status status
        numeric hours_driven_today
        date hours_date
        numeric fuel_per_km_empty
        numeric fuel_per_km_full
        numeric avg_speed_kmph
        numeric lat
        numeric lng
    }

    LANDFILLS {
        uuid id PK
        varchar name UK
        uuid manager_id FK
        numeric capacity_tonnes
        numeric current_tonnes
        numeric lat
        numeric lng
    }

    PICKUP_REQUESTS {
        uuid id PK
        uuid house_id FK
        uuid area_id FK
        uuid sts_id FK
        request_status status
        request_priority priority
        numeric est_kg
        text note
        uuid claimed_by_van_id FK
        timestamptz requested_at
        timestamptz claimed_at
        timestamptz completed_at
    }

    VAN_TRIPS {
        uuid id PK
        uuid van_id FK
        uuid driver_id FK
        uuid sts_id FK
        int trip_number
        trip_status status
        numeric collected_kg
        numeric confirmed_kg
        numeric variance_kg
        boolean is_flagged
        text flag_reason
        numeric distance_km
        numeric fuel_litres
        timestamptz started_at
        timestamptz returned_at
        timestamptz confirmed_at
    }

    COLLECTIONS {
        uuid id PK
        uuid van_trip_id FK
        uuid house_id FK
        uuid request_id FK
        numeric logged_kg
        waste_category category
        numeric lat
        numeric lng
        timestamptz collected_at
    }

    TRUCK_REQUESTS {
        uuid id PK
        uuid sts_id FK
        uuid landfill_id FK
        uuid requested_by FK
        numeric pending_kg
        numeric sts_fill_pct
        request_status status
        request_priority priority
        boolean auto_generated
        timestamptz requested_at
        timestamptz dispatched_at
    }

    TRUCK_TRIPS {
        uuid id PK
        uuid truck_id FK
        uuid truck_request_id FK
        uuid sts_id FK
        uuid landfill_id FK
        truck_trip_status status
        numeric loaded_kg
        numeric received_kg
        numeric variance_kg
        boolean is_flagged
        numeric distance_km
        numeric fuel_litres
        numeric duration_hours
        timestamptz dispatched_at
        timestamptz arrived_sts_at
        timestamptz loaded_at
        timestamptz departed_sts_at
        timestamptz entered_landfill_at
        timestamptz received_at
        timestamptz exited_landfill_at
    }

    CUSTODY_EVENTS {
        bigserial id PK
        uuid chain_id
        custody_stage stage
        uuid actor_id FK
        varchar entity_type
        uuid entity_id
        numeric kg_delta
        numeric lat
        numeric lng
        jsonb payload
        varchar prev_hash
        varchar hash
        timestamptz occurred_at
    }

    STS_FILL_SNAPSHOTS {
        bigserial id PK
        uuid sts_id FK
        numeric load_kg
        numeric fill_pct
        numeric inflow_rate_kg_h
        timestamptz captured_at
    }

    ANOMALIES {
        uuid id PK
        anomaly_type type
        anomaly_severity severity
        varchar entity_type
        uuid entity_id
        uuid related_user_id FK
        numeric expected_value
        numeric observed_value
        numeric z_score
        text ai_explanation
        text ai_recommendation
        boolean is_resolved
        timestamptz detected_at
    }

    COMPLAINTS {
        uuid id PK
        uuid house_id FK
        uuid raised_by FK
        complaint_category category
        complaint_status status
        request_priority priority
        text body
        text ai_summary
        numeric ai_confidence
        uuid assigned_to FK
        timestamptz created_at
    }

    NOTIFICATIONS {
        uuid id PK
        uuid user_id FK
        varchar title
        text body
        varchar topic
        jsonb data
        boolean is_read
        timestamptz created_at
    }

    AUDIT_LOGS {
        bigserial id PK
        uuid user_id FK
        varchar action
        varchar entity_type
        uuid entity_id
        jsonb before
        jsonb after
        inet ip_address
        timestamptz created_at
    }

    AI_INSIGHTS {
        uuid id PK
        varchar kind
        varchar scope_type
        uuid scope_id
        text content
        jsonb data
        varchar model
        int latency_ms
        timestamptz created_at
    }
```

## 2. Enumerated Types

```sql
CREATE TYPE user_role AS ENUM (
  'ADMIN','AREA_HEAD','STS_MANAGER','LANDFILL_MANAGER','VAN_DRIVER','HOUSE_OWNER');
CREATE TYPE van_status AS ENUM ('IDLE','COLLECTING','RETURNING','UNLOADING','MAINTENANCE');
CREATE TYPE truck_status AS ENUM ('IDLE','DISPATCHED','AT_STS','LOADING','MOVING','AT_LANDFILL','MAINTENANCE');
CREATE TYPE request_status AS ENUM ('PENDING','CLAIMED','COMPLETED','CANCELLED','EXPIRED');
CREATE TYPE request_priority AS ENUM ('LOW','NORMAL','HIGH','URGENT');
CREATE TYPE trip_status AS ENUM ('ACTIVE','RETURNING','AWAITING_CONFIRMATION','CONFIRMED','FLAGGED','CLOSED');
CREATE TYPE truck_trip_status AS ENUM
  ('DISPATCHED','AT_STS','LOADED','DEPARTED_STS','AT_LANDFILL','RECEIVED','COMPLETED','CANCELLED');
CREATE TYPE custody_stage AS ENUM
  ('HOUSE_REQUEST','VAN_COLLECT','VAN_ARRIVE_STS','STS_CONFIRM','STS_REQUEST_TRUCK',
   'TRUCK_DISPATCH','TRUCK_ARRIVE_STS','TRUCK_LOAD','TRUCK_DEPART_STS',
   'LANDFILL_ENTRY','LANDFILL_RECEIVE','LANDFILL_EXIT');
CREATE TYPE waste_category AS ENUM ('ORGANIC','RECYCLABLE','HAZARDOUS','E_WASTE','MIXED');
CREATE TYPE anomaly_type AS ENUM
  ('WEIGHT_VARIANCE','OVERCAPACITY','TRIP_LIMIT','HOURS_LIMIT','MISSED_SLA',
   'UNUSUAL_VOLUME','ROUTE_DEVIATION','GHOST_TRIP');
CREATE TYPE anomaly_severity AS ENUM ('INFO','LOW','MEDIUM','HIGH','CRITICAL');
CREATE TYPE complaint_category AS ENUM
  ('MISSED_PICKUP','OVERFLOWING_BIN','CLOGGED_DRAIN','ODOUR','STAFF_BEHAVIOUR','OTHER');
CREATE TYPE complaint_status AS ENUM ('OPEN','TRIAGED','IN_PROGRESS','RESOLVED','CLOSED');
```

## 3. Integrity Rules Enforced by the Database

The problem statement demands the system *"enforce these rules so mistakes don't happen."*
We enforce them at the lowest possible level:

| Rule | Enforcement |
|---|---|
| A van must belong to a valid STS | `vans.sts_id UUID NOT NULL REFERENCES sts(id) ON DELETE RESTRICT` |
| A truck must belong to an existing landfill | `trucks.landfill_id UUID NOT NULL REFERENCES landfills(id) ON DELETE RESTRICT` |
| A van can never exceed capacity | `CHECK (current_load_kg >= 0 AND current_load_kg <= capacity_kg)` |
| Max **2 trips per van per day** | `CHECK (trips_today BETWEEN 0 AND 2)` + `SELECT … FOR UPDATE` in `TripPolicy` |
| Max **8 driving hours per truck per day** | `CHECK (hours_driven_today >= 0 AND hours_driven_today <= 8)` |
| A truck can never exceed payload | `CHECK (current_load_kg >= 0 AND current_load_kg <= capacity_kg)` |
| STS load is never negative / over capacity | `CHECK (current_load_kg >= 0 AND current_load_kg <= capacity_kg)` |
| One active (non-terminal) trip per van | partial `UNIQUE INDEX … WHERE status IN ('ACTIVE','RETURNING','AWAITING_CONFIRMATION')` |
| One open pickup request per house | partial `UNIQUE INDEX … WHERE status IN ('PENDING','CLAIMED')` |
| Weights are never negative | `CHECK (logged_kg > 0)`, `CHECK (confirmed_kg >= 0)` |
| Custody ledger is append-only | `REVOKE UPDATE, DELETE ON custody_events` + hash-chaining |
| Role/area coherence | `CHECK ((role = 'AREA_HEAD') = (area_id IS NOT NULL) OR role <> 'AREA_HEAD')` |

## 4. Index Strategy

```sql
-- Hot path: driver's pending-request queue for their area
CREATE INDEX ix_req_area_pending ON pickup_requests (area_id, priority DESC, requested_at)
  WHERE status = 'PENDING';

-- Hot path: STS control room live board
CREATE INDEX ix_vantrip_sts_active ON van_trips (sts_id, status, started_at DESC);
CREATE INDEX ix_vans_sts_status    ON vans (sts_id, status);

-- Hot path: landfill command — all STS ordered by urgency
CREATE INDEX ix_sts_fill           ON sts (((current_load_kg / NULLIF(capacity_kg,0)) * 100) DESC);
CREATE INDEX ix_truckreq_open      ON truck_requests (landfill_id, priority DESC, requested_at)
  WHERE status IN ('PENDING','CLAIMED');

-- Analytics: time-series scans over a huge append-only table
CREATE INDEX ix_custody_time_brin  ON custody_events USING BRIN (occurred_at);
CREATE INDEX ix_custody_chain      ON custody_events (chain_id, id);
CREATE INDEX ix_custody_entity     ON custody_events (entity_type, entity_id, occurred_at DESC);
CREATE INDEX ix_fill_sts_time      ON sts_fill_snapshots (sts_id, captured_at DESC);

-- Ops
CREATE INDEX ix_collections_house_time ON collections (house_id, collected_at DESC);
CREATE INDEX ix_anom_open          ON anomalies (severity DESC, detected_at DESC) WHERE NOT is_resolved;
CREATE INDEX ix_notif_unread       ON notifications (user_id, created_at DESC) WHERE NOT is_read;
CREATE INDEX ix_audit_user_time    ON audit_logs (user_id, created_at DESC);
CREATE INDEX ix_users_role_area    ON users (role, area_id);
CREATE INDEX ix_trucktrips_truck   ON truck_trips (truck_id, dispatched_at DESC);
```

## 5. Materialised Views

```sql
CREATE MATERIALIZED VIEW mv_daily_area_kpis AS
SELECT a.id AS area_id,
       d.day,
       COUNT(DISTINCT c.id)                              AS collections,
       COALESCE(SUM(c.logged_kg), 0)                     AS total_kg,
       AVG(EXTRACT(EPOCH FROM (pr.completed_at - pr.requested_at))/3600.0) AS avg_wait_hours,
       COUNT(*) FILTER (WHERE pr.status = 'EXPIRED')     AS missed_pickups
FROM areas a
CROSS JOIN generate_series(CURRENT_DATE - 89, CURRENT_DATE, '1 day') AS d(day)
LEFT JOIN pickup_requests pr ON pr.area_id = a.id AND pr.requested_at::date = d.day
LEFT JOIN collections c      ON c.request_id = pr.id
GROUP BY a.id, d.day;

CREATE UNIQUE INDEX ON mv_daily_area_kpis (area_id, day);   -- enables CONCURRENTLY refresh
```

Refreshed every 10 minutes by the scheduler with `REFRESH MATERIALIZED VIEW CONCURRENTLY`,
so dashboards never block on a heavy aggregate.

## 6. Query Optimisation Notes

- **No `SELECT *`** anywhere — every query projects only the columns the response needs.
- **Cursor (keyset) pagination** on all list endpoints: `WHERE (created_at, id) < (:cursor_ts, :cursor_id)`.
  Constant-time regardless of page depth, unlike `OFFSET`.
- **Aggregate pushdown**: dashboard counters are computed with `FILTER (WHERE …)` in a single
  round-trip rather than N queries.
- **`selectinload`** for one-to-many eager loading (avoids the cartesian blow-up of `joinedload`).
- **Row-level locking** (`with_for_update()`) only on the two contended rows (van, truck)
  and only inside a short transaction.
- **BRIN** instead of B-tree on `custody_events.occurred_at`: ~200× smaller for an
  append-only, naturally-clustered timestamp column.
- **Partition-ready**: `custody_events` and `sts_fill_snapshots` are designed for monthly
  `RANGE` partitioning; the migration is included but commented until volume warrants it.

## 7. Scalability Path

| Volume | Action |
|---|---|
| < 10 M events | Single Postgres instance, current schema. |
| 10–100 M | Enable monthly range partitioning on `custody_events`; move analytics to a read replica. |
| > 100 M | TimescaleDB hypertable for snapshots; Redis WS backplane + multiple API workers; PgBouncer. |
| Multi-city | `city_id` discriminator already present on `areas` and `landfills`; shard by city. |
