# Technical Write-up — Nirmol

*Competition deliverable: architecture, data flow, and how reports reach the authorities.*

---

## 1. Problem restated in engineering terms

New Dhaka's waste chain is a **distributed system without a message bus**. Five components —
household, collection van, transfer station, haulage truck, landfill — each hold a fragment
of the truth, and none of them can read another's. The observable symptoms (missed pickups,
overflowing bins, trucks that never arrive, illegible logs) are all downstream of one root
cause: **there is no shared, authoritative state.**

Our solution is therefore not a logistics app. It is a **state-synchronisation platform**
with three properties:

1. **A single source of truth** — an append-only custody ledger in PostgreSQL.
2. **Push, not poll** — a role-filtered WebSocket bus so every actor sees the same state.
3. **Constraints in code, not in convention** — capacity, trip limits and driving hours are
   enforced by the database and the service layer, never by a policy document.

---

## 2. Architecture

### 2.1 Layers

```
┌───────────────────────────────────────────────────────────────┐
│  Presentation   Next.js 15 · React 19 · 6 role workspaces      │
├───────────────────────────────────────────────────────────────┤
│  Transport      REST (JSON) for commands · WebSocket for state │
├───────────────────────────────────────────────────────────────┤
│  API            FastAPI routers — HTTP surface only            │
├───────────────────────────────────────────────────────────────┤
│  Domain         services/ — transactions, invariants, events   │
├───────────────────────────────────────────────────────────────┤
│  Intelligence   optimization/ (pure) · ai/ (provider + fallback)│
├───────────────────────────────────────────────────────────────┤
│  Persistence    SQLAlchemy 2.0 async → PostgreSQL 16           │
└───────────────────────────────────────────────────────────────┘
```

Dependencies point strictly downward. Routers never mutate the ORM directly — every write
passes through a service that owns the invariant.

### 2.2 Why these choices

| Decision | Reasoning |
|---|---|
| **FastAPI over Django/Express** | Native `async` matters here: a single request can hold a WebSocket fan-out and an LLM call concurrently. Automatic OpenAPI gives judges a clickable API. Python keeps the optimiser and statistics in-process — no cross-service hop. |
| **PostgreSQL over MongoDB** | The core artefact is a *ledger*. We need transactions, foreign keys, `CHECK` constraints, window functions and row-level locking. A document store would push every one of those into application code, which is exactly the failure mode we are fixing. |
| **Next.js App Router** | Server components keep dashboards fast on the cheap Android phones drivers actually carry, while one codebase serves six very different UIs. |
| **Native WebSockets over polling** | The brief is explicit: *"No page refreshes. No phone calls."* Polling at the required latency would multiply our read load by ~40×. |
| **Leaflet + OpenStreetMap** | Zero API key. The live demo can never be blocked by a billing wall or a rate limit. |

---

## 3. Data flow

### 3.1 The write path (a collection)

```
Driver taps "Log collection"
      │
      ▼
POST /van-trips/{id}/collect                       ── router: validate shape, resolve actor
      │
      ▼
CollectionService.collect()                        ── domain
      │
      ├── SELECT … FOR UPDATE on the van           ── serialises concurrent writes
      ├── CapacityGuard.check_van()                ── raises 409 VAN_OVER_CAPACITY
      ├── INSERT collections
      ├── UPDATE vans.current_load_kg
      ├── UPDATE pickup_requests → COMPLETED
      ├── INSERT custody_events (hash-linked)      ── the ledger entry
      └── COMMIT                                    ── one atomic transaction
      │
      ├──▶ WS  house:{id}     pickup.confirmed      ── the resident's phone buzzes
      ├──▶ WS  sts:{id}       van.load_changed      ── the control room board ticks
      ├──▶ WS  area:{id}      request.completed     ── the driver queue re-orders
      └──▶ AnomalyDetector on the household's history (async)
```

Every mutation follows this shape: **guard → persist → append to ledger → fan out**.

### 3.2 The read path (a dashboard)

Dashboards are composite endpoints (`GET /sts/dashboard`) that assemble a whole screen in a
handful of round-trips using aggregate pushdown (`COUNT(*) FILTER (WHERE …)`) rather than
N queries. After first paint the page never fetches again — it mutates local state from
WebSocket events, with a long-interval poll purely as a reconnection safety net.

### 3.3 The custody ledger

Every physical hand-off appends one immutable row:

```
hash_n = SHA256( hash_{n-1} ‖ canonical_json(event_n) )
```

`custody_events` has `UPDATE` and `DELETE` blocked by a PostgreSQL trigger. `GET
/analytics/custody/{chain_id}` replays a chain, recomputes every link, and reports
`intact: true/false` plus the first broken event. It also reconciles mass:

```
leakage = Σ(VAN_COLLECT.kg) − Σ(LANDFILL_RECEIVE.kg)
```

That single number is what converts *"some trucks come half-empty"* into a measurable,
attributable figure.

---

## 4. How reports reach the authorities

This is the question the brief asks directly. There are **four independent channels**, all
converging on an accountable owner.

### 4.1 Citizen complaints → area head

```
Resident writes free text
      │
      ▼
POST /complaints
      │
      ├── AI triage: category · priority · one-line summary · confidence
      │   (zero-shot via Groq, or a keyword rule engine when no key is set)
      │
      ├── Health/safety language (syringes, chemicals, medical) → URGENT
      ├── Repetition language ("again", "third time", "for days") → escalate one level
      │
      ├── Resolve the owning AREA_HEAD from the house's area_id
      ├── INSERT complaints (status = TRIAGED, assigned_to = area head)
      ├── INSERT notifications for that officer
      └── WS push → the officer's bell lights up immediately
      │
      ▼
Area head resolves → resident is notified automatically
```

No complaint can be lost, because assignment is derived from data (the house's area), not
from someone remembering to forward an email.

### 4.2 System-detected anomalies → area head / administrator

Four detectors run continuously:

| Detector | Trigger | Routed to |
|---|---|---|
| `WEIGHT_VARIANCE` | driver ≠ station scale beyond 5% | Area head of the station's ward |
| `UNUSUAL_VOLUME` | robust z-score ≥ 2.5 against the household's own history | Area head |
| `GHOST_TRIP` | loaded at STS ≫ received at landfill | Landfill manager + admin |
| `MISSED_SLA` | pickup pending beyond 12 h (scheduled sweep) | Area head; request auto-escalated to URGENT |

Each anomaly carries the statistical evidence *and* a plain-English explanation plus a
recommended action, so the officer is not handed a raw z-score.

### 4.3 Operational alerts → station and landfill managers

The scheduler runs a forecast every five minutes. When a station is projected to reach
capacity within two hours, it publishes `sts.forecast_alert` to the station, its area and
the city topic, and writes a notification for the station manager — *before* it becomes
urgent, which is precisely the brief's ask.

### 4.4 Executive reporting → city administrator

`/analytics/*` exposes KPIs, trends, leaderboards and a measured impact comparison. The
daily briefing endpoint summarises yesterday, names today's biggest risk, and proposes the
single highest-value action. **Ask the Data** lets the mayor interrogate the operation in
plain English without waiting for an analyst.

---

## 5. Enforcing the hard rules

The problem statement contains four non-negotiable constraints. Each is defended at three levels.

| Rule | Database | Service | API |
|---|---|---|---|
| Van capacity | `CHECK (current_load_kg <= capacity_kg)` | `CapacityGuard.check_van` under a row lock | `409 VAN_OVER_CAPACITY` with the exact remaining kg |
| **2 trips / van / day** | `CHECK (trips_today BETWEEN 0 AND 2)` | `TripPolicy.register_trip` with midnight rollover | `409 TRIP_LIMIT_REACHED` |
| Truck payload | `CHECK (current_load_kg <= capacity_kg)` | `CapacityGuard.check_truck` | `409 TRUCK_OVER_CAPACITY` |
| **8 driving hours / truck / day** | `CHECK (hours_driven_today <= 8)` | `HoursPolicy.assert_can_drive` before dispatch | `409 DRIVING_HOURS_EXCEEDED` |
| Van ↔ STS integrity | `sts_id NOT NULL REFERENCES sts(id) ON DELETE RESTRICT` | existence check on create/update | `422` naming the offending field |
| Truck ↔ landfill integrity | `landfill_id NOT NULL REFERENCES landfills(id)` | existence check | `422` |

Because the guard runs inside the same transaction as the mutation, on a row locked with
`SELECT … FOR UPDATE`, two simultaneous requests cannot both slip past the limit. The
database constraint is the final backstop if application code is ever bypassed.

---

## 6. The optimisation engine

### 6.1 Fuel model

*"Fuel efficiency changes with load — heavier loads use more fuel."*

```
litres_per_km(load) = empty_rate + (full_rate − empty_rate) × (load / capacity)
```

A round trip is costed as two legs at different loads: out nearly empty, back laden. The
ranking metric is **litres per tonne hauled**, which correctly penalises sending a 15-tonne
lorry for 800 kg.

### 6.2 Truck recommendation

Two stages, in the order the brief poses the questions:

**Stage 1 — hard feasibility.** Availability, free payload ≥ 0, and
`round_trip_hours ≤ hours_remaining`. Rejected trucks are returned *with their reason*, so
the manager can see why their usual vehicle is not on the list.

**Stage 2 — normalised multi-criteria score.**

```
score = 0.50·fuel_efficiency + 0.22·payload_utilisation
      + 0.16·hours_headroom  + 0.12·proximity
```

Fuel dominates because it is the stated objective; the other three prevent pathological
choices (an almost-out-of-hours truck, or a huge truck for a tiny load). Each criterion is
min-max normalised across the feasible set, so weights stay meaningful regardless of fleet
composition.

**The system never dispatches.** It ranks, explains, and hands the decision to the human —
matching the brief exactly: *"The landfill manager makes the final decision."*

### 6.3 Van routing

A capacitated, priority-weighted open TSP:

1. **Seed** — nearest-neighbour where distance is discounted by normalised urgency, so a
   nearby low-priority stop cannot starve a distant urgent one. Any outstanding `URGENT`
   request is served before non-urgent work.
2. **Improve** — 2-opt local search on travel time, with a guard that rejects any
   improvement which *delays* an urgent stop.
3. **Respect capacity** — stops that cannot fit in the remaining space are deferred, not
   silently dropped.

Exact TSP is NP-hard; NN + 2-opt lands within a few percent of optimal on the 10–40 stop
routes a van actually drives, in microseconds.

### 6.4 Travel time, not just distance

*"Trucks take smarter routes — not just shortest, but fastest considering conditions."*

Great-circle distance is inflated by a **1.35 road-detour factor** (calibrated against OSM
routing samples for dense grids), then converted to time using an hour-of-day congestion
curve with morning (08–10) and evening (17–20) peaks, plus a 12% penalty for a fully laden
vehicle.

---

## 7. Forecasting

Hourly `sts_fill_snapshots` feed Holt's linear (double exponential) smoothing:

```
level_t = α·y_t + (1−α)(level_{t−1} + trend_{t−1})
trend_t = β(level_t − level_{t−1}) + (1−β)·trend_{t−1}
```

The Holt estimate is blended 40/60 with a recency-weighted mean (8-hour exponential
half-life) — Holt reacts to acceleration, the weighted mean keeps it stable. Intervals
where load *decreased* are excluded, because those are truck pickups, not negative inflow.

Confidence is derived from sample size and coefficient of variation, and drives the ± band
on every projection. The station manager sees *"full in about 2 h 10 m (±18 min)"* — not a
false-precision point estimate.

---

## 8. Security

- **Argon2id** hashing (memory-hard, OWASP-recommended parameters).
- **Short-lived access tokens** (12 h) + **rotating refresh tokens** (7 d) with **reuse
  detection** — replaying a rotated token revokes the entire family.
- **Query-level authorisation.** `visibility_filter(stmt, user, model)` narrows the SQL
  itself. An area head cannot construct a request returning another ward's rows, because
  the `WHERE` clause is added before execution — not checked afterwards.
- **Public registration cannot escalate.** `/auth/register` coerces any submitted role to
  `HOUSE_OWNER`; staff accounts are provisioned only by an administrator.
- **Pydantic v2 strict validation** on every input; SQL is always parameterised.
- **The LLM never writes executed SQL** (see §9).
- Per-IP sliding-window rate limiting, request-ID tracing, and an audit row for every
  mutating action.

---

## 9. AI: useful without being fragile

Every AI call routes through `ai/orchestrator.py`, which provides:

- **Provider abstraction** — Groq (Llama 3.3 70B) or Gemini, selected by which key is present.
- **Circuit breaker** — three consecutive failures open it for 60 s, so a degraded provider
  cannot slow every request.
- **Retry with backoff** on 429 and 5xx.
- **TTL cache** on deterministic prompts.
- **A guaranteed deterministic fallback.** If no key is configured, or the provider is
  slow, rate-limited or unreachable, the caller's fallback produces a real answer and the
  response is tagged `"source": "fallback"`. The UI badges it honestly as `Rule-based`.

**The product is fully demonstrable with no API key at all.** This was a deliberate design
constraint: a live demo must never depend on a third party's rate limit.

### Natural-language analytics without SQL injection

The model is *not* asked for SQL. It returns a restricted intent:

```json
{ "metric": "total_waste_kg", "dimension": "area", "days": 30,
  "limit": 10, "order": "desc", "chart": "bar", "title": "…" }
```

`QueryIntent.sanitised()` coerces every field into a fixed vocabulary, then our own builder
composes a parameterised SQLAlchemy query. The worst a prompt-injection attempt can achieve
is selecting a different metric the user is already authorised to see. Adversarial inputs
are covered in `tests/test_intelligence.py`.

---

## 10. Performance and scalability

| Technique | Where it applies |
|---|---|
| Async end-to-end | FastAPI + asyncpg; no blocking call on the event loop |
| Connection pooling | `pool_size=20, max_overflow=10, pool_pre_ping=True` |
| 30+ targeted indexes | composite `(sts_id, status, started_at)`, partial `WHERE status='PENDING'` |
| BRIN on the ledger | ~200× smaller than B-tree for an append-only, time-clustered column |
| Partial unique indexes | enforce "one open request per house", "one active trip per van" |
| Materialised views | `mv_daily_area_kpis`, refreshed `CONCURRENTLY` by the scheduler |
| Aggregate pushdown | `COUNT(*) FILTER (WHERE …)` — one round-trip per dashboard counter |
| Row-level locking | only the two contended rows (van, truck), inside a short transaction |
| Keyset pagination | constant-time regardless of page depth |
| Partition-ready | `custody_events` designed for monthly `RANGE` partitioning |

Scaling path: single instance → partitioned ledger + read replica → TimescaleDB hypertable,
Redis WS backplane and PgBouncer. The API is stateless, so horizontal scaling needs only
the Redis backplane for WebSocket fan-out.

---

## 11. Measuring ourselves honestly

`scripts/impact_report.py` replays the recorded month under two policies and prints the
difference. Its findings on the seeded city:

| Metric | Legacy | Nirmol | Δ |
|---|---|---|---|
| Van distance driven | 47 741 km | 36 426 km | **−23.7%** |
| Truck driving hours | 41.4 h | 36.8 h | **−11.1%** |
| Truck fuel per tonne | 1.14 L | 1.14 L | ≈ 0% |

**Truck fuel is flat, and we report it that way.** In this dataset every truck parks at its
own landfill, so distance-to-station is identical whichever vehicle is chosen, and payload
is fixed by what the station holds. Constant distance × constant load ⇒ constant fuel. Any
claimed saving here would be manufactured. What the recommender *does* deliver in this
scenario is a 11% reduction in driving hours by choosing vehicles with the headroom to
finish inside the 8-hour limit — which is what prevents a station being stranded late in
the day. Fuel separation emerges as soon as a fleet is geographically spread or mixed in
efficiency, which the unit tests in `test_optimization.py` demonstrate directly.

More broadly: Nirmol replaced a paper process, so most of its value has **no baseline to
beat**. There was previously no number at all for average citizen wait, unaccounted waste,
or time-above-threshold. The custody ledger makes those quantities exist for the first
time — and a metric that exists is a metric a mayor can be held to.

---

## 12. What we would build next

1. **IoT bin sensors over MQTT** — replace estimated fill with measured fill; the forecaster
   already accepts an arbitrary observation stream.
2. **Citizen recycling credits** — reward correctly separated waste; the category data is
   already captured per collection.
3. **Public open-data API** — let researchers and journalists hold the city to the same
   numbers the mayor sees.
4. **Offline-first driver PWA** — queue collections locally in low-signal areas and
   reconcile on reconnect.
