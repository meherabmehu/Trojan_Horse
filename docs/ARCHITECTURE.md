# System Architecture — Nirmol

## 1. High-Level System Architecture

```mermaid
graph TB
    subgraph CLIENTS["🖥️ Client Layer"]
        A1["Citizen PWA<br/>(House Owner)"]
        A2["Driver App<br/>(thumb-first, offline-tolerant)"]
        A3["STS Control Room"]
        A4["Landfill Command"]
        A5["City Admin Console"]
    end

    subgraph EDGE["🌐 Edge"]
        NX["Next.js 15 App Router<br/>RSC + Server Actions + Tailwind<br/>Leaflet maps · Recharts · Framer Motion"]
    end

    subgraph API["⚙️ Application Layer — FastAPI (async)"]
        MW["Middleware<br/>CORS · GZip · RequestID · RateLimit · AuditLog"]
        AUTH["Auth & RBAC<br/>JWT access+refresh · Argon2 · scope guards"]
        REST["REST Routers<br/>/auth /users /areas /houses /vans /sts<br/>/trucks /landfills /requests /trips /analytics"]
        WS["WebSocket Hub<br/>/ws — topic pub/sub, role-filtered fan-out"]
        SVC["Domain Services<br/>CustodyService · CapacityGuard · TripPolicy<br/>ReconciliationService · NotificationService"]
        OPT["Optimisation Engine<br/>TruckRecommender · VanRouteOptimizer<br/>FuelModel · ETAEstimator"]
    end

    subgraph AI["🧠 AI Layer"]
        ORCH["AI Orchestrator<br/>provider abstraction + circuit breaker"]
        G["Groq (Llama 3.3 70B)"]
        H["Deterministic Fallback<br/>(always available, zero-key)"]
        F1["Fill Forecaster (Holt-Winters + LLM narration)"]
        F2["Anomaly Detector (robust z-score + IsolationForest + LLM triage)"]
        F3["NL Analytics (text → safe SQL → chart)"]
        F4["Citizen Assistant (RAG over ops data)"]
        F5["Complaint Triage (zero-shot classification)"]
    end

    subgraph DATA["🗄️ Data Layer"]
        PG[("PostgreSQL 16<br/>SQLAlchemy 2.0 async + Alembic<br/>30+ indexes · matviews · CHECK constraints")]
        RD[("Redis (optional)<br/>cache · rate-limit · WS backplane")]
    end

    subgraph JOBS["⏱️ Background"]
        SCH["APScheduler<br/>fill-forecast tick · SLA sweeper<br/>matview refresh · anomaly batch"]
    end

    A1 & A2 & A3 & A4 & A5 --> NX
    NX -->|"HTTPS / JSON"| MW
    NX <-->|"WSS"| WS
    MW --> AUTH --> REST --> SVC
    SVC --> OPT
    SVC --> PG
    REST --> ORCH
    ORCH --> G
    ORCH -.->|"key missing / 429 / timeout"| H
    ORCH --> F1 & F2 & F3 & F4 & F5
    F1 & F2 & F3 --> PG
    SVC -->|"domain events"| WS
    SCH --> SVC
    SVC <--> RD
    WS <--> RD

    classDef ai fill:#f3e8ff,stroke:#7c3aed,color:#4c1d95
    classDef db fill:#e0f2fe,stroke:#0284c7,color:#075985
    classDef app fill:#dcfce7,stroke:#16a34a,color:#14532d
    class ORCH,G,H,F1,F2,F3,F4,F5 ai
    class PG,RD db
    class MW,AUTH,REST,WS,SVC,OPT app
```

## 2. Layered View & Dependency Rule

```
┌────────────────────────────────────────────────────────────┐
│  api/routers      HTTP surface. No business logic.          │
├────────────────────────────────────────────────────────────┤
│  services         Business rules, transactions, invariants. │
├────────────────────────────────────────────────────────────┤
│  optimization/ai  Pure functions + provider adapters.       │
├────────────────────────────────────────────────────────────┤
│  models/schemas   SQLAlchemy ORM + Pydantic contracts.      │
├────────────────────────────────────────────────────────────┤
│  core             config, security, db session, ws hub.     │
└────────────────────────────────────────────────────────────┘
Dependencies point downward only. Routers never touch the ORM
session directly for writes — they always go through a service.
```

## 3. Chain-of-Custody State Machine

```mermaid
stateDiagram-v2
    [*] --> REQUESTED: House owner signals waste ready
    REQUESTED --> ASSIGNED: Driver claims request
    ASSIGNED --> COLLECTED: Van logs weight at door<br/>(capacity + 2-trip guard)
    COLLECTED --> IN_TRANSIT_TO_STS: Van departs
    IN_TRANSIT_TO_STS --> DELIVERED_STS: STS manager weighs & confirms
    DELIVERED_STS --> FLAGGED: |driver_kg − sts_kg| > tolerance
    FLAGGED --> RESOLVED: Area head adjudicates
    DELIVERED_STS --> STORED_AT_STS
    STORED_AT_STS --> TRUCK_REQUESTED: fill % ≥ threshold (or forecast)
    TRUCK_REQUESTED --> TRUCK_DISPATCHED: Landfill mgr picks from ranked list
    TRUCK_DISPATCHED --> TRUCK_AT_STS: arrival logged
    TRUCK_AT_STS --> TRUCK_LOADED: amount loaded logged
    TRUCK_LOADED --> TRUCK_DEPARTED: departure logged
    TRUCK_DEPARTED --> LANDFILL_ENTRY: entry logged
    LANDFILL_ENTRY --> LANDFILL_RECEIVED: amount received logged
    LANDFILL_RECEIVED --> LANDFILL_EXIT: exit logged
    LANDFILL_EXIT --> [*]: custody closed, ledger sealed
    RESOLVED --> STORED_AT_STS
```

Every transition appends an immutable row to `custody_events` with actor, timestamp,
geo-point, weight delta and a hash of the previous event — an auditable ledger.

## 4. Real-Time Event Fan-Out

```mermaid
sequenceDiagram
    participant D as 🚐 Van Driver
    participant API as FastAPI
    participant DB as PostgreSQL
    participant HUB as WS Hub
    participant H as 🏠 House Owner
    participant S as 🏭 STS Control Room
    participant L as 🚛 Landfill Command

    D->>API: POST /trips/{id}/collect {house_id, kg}
    API->>API: CapacityGuard + TripPolicy (2/day)
    API->>DB: BEGIN · SELECT FOR UPDATE van · INSERT custody_event · COMMIT
    API-->>D: 201 {van_load, remaining_capacity}
    par role-filtered fan-out
        API->>HUB: publish house:{id} · pickup.confirmed
        HUB-->>H: 🔔 "Collected 12 kg at 9:42 AM"
    and
        API->>HUB: publish sts:{id} · van.load_changed
        HUB-->>S: van card updates live, inbound total ticks up
    and
        API->>HUB: publish area:{id} · metrics.tick
    end
    Note over API,DB: forecaster re-projects STS fill curve
    API->>HUB: publish landfill:{id} · sts.fill_projection
    HUB-->>L: "STS-04 projected full in 2h 10m"
```

## 5. Technology Choices & Rationale

| Layer | Choice | Why |
|---|---|---|
| Frontend | **Next.js 15 (App Router) + React 19** | RSC keeps dashboards fast on cheap devices; Server Actions remove boilerplate; one codebase for 5 role UIs. |
| Styling | **Tailwind CSS 3 + custom design system** | Consistent tokens, dark mode, tiny CSS bundle, zero runtime cost. |
| Charts / Maps | **Recharts + React-Leaflet (OSM tiles)** | Free, no API key needed for the map — the demo can never be blocked by a billing wall. |
| Backend | **FastAPI + Uvicorn (async)** | Native async for WebSockets + LLM calls; automatic OpenAPI docs the judges can click through; Python keeps the ML/optimiser code in-process. |
| ORM | **SQLAlchemy 2.0 async + Alembic** | Typed, explicit, migration-first. |
| DB | **PostgreSQL 16** | Transactional integrity for the custody ledger, window functions for analytics, JSONB for flexible AI payloads, partial + composite indexes for hot paths. |
| Realtime | **Native WebSockets + topic hub** | No extra broker needed for the demo; Redis pub/sub swap-in for multi-worker prod. |
| AI | **Groq (Llama 3.3 70B) + deterministic fallback** | Free tier, sub-second latency; fallback guarantees the demo works offline. |
| Auth | **JWT access/refresh + Argon2id** | Stateless, mobile-friendly, industry-standard hashing. |

## 6. Security Model

- **Argon2id** password hashing (memory-hard, tuned cost).
- Short-lived **access tokens (15 min)** + rotating **refresh tokens (7 d)** with reuse detection.
- **Scope + ownership guards**: every resource read passes through a `visibility_filter(user)`
  that narrows the SQL query — an Area Head literally cannot construct a request that
  returns another area's rows.
- **Pydantic v2** strict validation on every input; SQL is always parameterised.
- The NL-analytics feature never executes model-authored SQL directly — the LLM emits a
  **restricted intent JSON** that is compiled to SQL by our own whitelisted query builder.
- Rate limiting per IP + per user; audit log row for every mutating request.
- Secrets only via environment variables; `.env` is git-ignored and `.env.example` ships
  with clearly marked placeholders.

## 7. Performance & Scalability

| Technique | Where |
|---|---|
| Async I/O end-to-end | FastAPI + asyncpg, no blocking calls on the event loop |
| Connection pooling | `pool_size=20, max_overflow=10, pool_pre_ping` |
| 30+ targeted indexes | composite `(sts_id, status, created_at DESC)`, partial `WHERE status='PENDING'`, BRIN on time-series |
| Materialised views | `mv_daily_area_kpis`, `mv_sts_hourly_fill` refreshed by scheduler |
| Cursor pagination | all list endpoints — no `OFFSET` scans |
| `SELECT … FOR UPDATE` | van/truck load mutations, prevents capacity race conditions |
| Response GZip + ETag | dashboard payloads |
| Partition-ready ledger | `custody_events` keyed for monthly range partitioning |
| Stateless API | horizontally scalable behind a load balancer; Redis backplane for WS |
