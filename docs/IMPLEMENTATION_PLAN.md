# Implementation Plan — Nirmol

## 0. Requirement Traceability Matrix

Every requirement extracted from Problem Statement 1, mapped to the artefact that satisfies it.

### Chapter 1 — Laying the Groundwork

| ID | Requirement (verbatim intent) | Implementation | Verified by |
|---|---|---|---|
| R1.1 | Every house, van, STS, truck, landfill exists in the system | `models/{house,van,sts,truck,landfill}.py` + full CRUD routers | `tests/test_registry.py` |
| R1.2 | Each has properties — capacity, location, ownership | capacity_kg, lat/lng, owner/manager/driver FKs on every entity | schema review |
| R1.3 | Not everyone sees everything | `core/deps.py::visibility_filter` + `require_roles` guards | `tests/test_rbac.py` |
| R1.4 | Admin has full control | `ADMIN` role bypasses scope narrowing | `tests/test_rbac.py` |
| R1.5 | Landfill manager sees only their landfill + trucks | scope: `landfill_id == user.landfill_id` | `tests/test_rbac.py` |
| R1.6 | Area head manages only STS + vans in their area | scope: `area_id == user.area_id` | `tests/test_rbac.py` |
| R1.7 | STS manager runs only their station | scope: `sts_id == user.sts_id` | `tests/test_rbac.py` |
| R1.8 | Van driver sees only houses they collect from | scope: pending requests in driver's STS area | `tests/test_rbac.py` |
| R1.9 | Secure login for everyone | JWT access+refresh, Argon2id, refresh rotation | `tests/test_auth.py` |
| R1.10 | A van must belong to a valid STS | `vans.sts_id NOT NULL REFERENCES sts(id)` + service validation | `tests/test_constraints.py` |
| R1.11 | A truck must belong to an existing landfill | `trucks.landfill_id NOT NULL REFERENCES landfills(id)` | `tests/test_constraints.py` |
| R1.12 | System enforces rules so mistakes don't happen | DB CHECK constraints + service-layer guards + typed errors | `tests/test_constraints.py` |

### Chapter 2 — The First Step: House to STS

| ID | Requirement | Implementation | Verified by |
|---|---|---|---|
| R2.1 | House owners signal when waste needs collecting | `POST /pickup-requests` + Citizen "Request Pickup" card | `tests/test_pickup.py` |
| R2.2 | Request appears to van drivers in the same area | area-scoped query + WS topic `area:{id}` | `tests/test_pickup.py` |
| R2.3 | Drivers see all pending requests and choose | `GET /pickup-requests/queue` (AI-ordered) | driver UI |
| R2.4 | Driver collects and logs the amount | `POST /van-trips/{id}/collect` | `tests/test_pickup.py` |
| R2.5 | House owner gets an immediate confirmation notification | `NotificationService` + WS `house:{id}` push | `tests/test_pickup.py` |
| R2.6 | Each van has a maximum capacity; can't collect when full | `CapacityGuard` + CHECK constraint → 409 | `tests/test_constraints.py` |
| R2.7 | Each van: only **two trips per day**, no exceptions | `TripPolicy` w/ row lock + CHECK `trips_today ≤ 2` | `tests/test_constraints.py` |
| R2.8 | STS manager confirms how much was actually received | `POST /van-trips/{id}/confirm` | `tests/test_reconcile.py` |
| R2.9 | Manager can flag a difference | auto-variance calc + manual flag → `anomalies` | `tests/test_reconcile.py` |

### Chapter 3 — Seeing the Bigger Picture

| ID | Requirement | Implementation | Verified by |
|---|---|---|---|
| R3.1 | Which houses are waiting for pickup | control-room panel, live | STS dashboard |
| R3.2 | Which vans are collecting / returning / idle | van board with status chips | STS dashboard |
| R3.3 | How full the STS is right now | live gauge + fill % | STS dashboard |
| R3.4 | How much waste each van is carrying | per-van load bars | STS dashboard |
| R3.5 | Updates itself — no page refresh | WebSocket subscription, optimistic store | manual + `tests/test_ws.py` |

### Chapter 4 — The Long Haul: STS to Landfill

| ID | Requirement | Implementation | Verified by |
|---|---|---|---|
| R4.1 | STS manager requests a truck when near full | `POST /truck-requests` (+ auto-generate on forecast) | `tests/test_dispatch.py` |
| R4.2 | Request goes to landfill manager, who sees all STS | landfill command centre, city-wide STS board | UI |
| R4.3 | Dashboard: every STS — fill, last collected, pending request | STS urgency table | UI |
| R4.4 | Dashboard: every truck — idle / moving / loading / returning | fleet board | UI |
| R4.5 | Current load of each truck | load column + bar | UI |
| R4.6 | Hours driven today per truck | hours bar vs 8 h limit | UI |
| R4.7 | Trucks have payload limits | CHECK + `CapacityGuard` | `tests/test_constraints.py` |
| R4.8 | Fuel efficiency changes with load (heavier = more fuel) | `optimization/fuel.py` linear interpolation empty→full | `tests/test_optimizer.py` |
| R4.9 | No truck may drive more than 8 hours/day | CHECK `hours_driven_today ≤ 8` + `HoursPolicy` | `tests/test_constraints.py` |
| R4.10 | System suggests the best truck | `TruckRecommender` ranked list + reasons | `tests/test_optimizer.py` |
| R4.11 | …can it carry the waste? | hard filter `capacity_kg ≥ pending_kg` | `tests/test_optimizer.py` |
| R4.12 | …enough driving hours left? | hard filter `8 − hours_today ≥ est_trip_hours` | `tests/test_optimizer.py` |
| R4.13 | …most fuel-efficient choice? | scored on litres for the round trip at projected load | `tests/test_optimizer.py` |
| R4.14 | Landfill manager makes the final decision & dispatches | explicit dispatch action; system never auto-dispatches | UI |
| R4.15 | At STS: log arrival, amount loaded, departure | 3 endpoints + timestamps on `truck_trips` | `tests/test_dispatch.py` |
| R4.16 | At landfill: log entry, amount received, exit | 3 endpoints + timestamps | `tests/test_dispatch.py` |
| R4.17 | Everything tracked, no load lost | hash-chained `custody_events` ledger | `tests/test_custody.py` |

### Chapter 5 — Thinking Ahead

| ID | Requirement | Implementation | Verified by |
|---|---|---|---|
| R5.1 | Smarter routes — fastest, not just shortest | `RouteEngine` with condition-weighted travel time | `tests/test_optimizer.py` |
| R5.2 | Map showing estimated truck locations | Leaflet live map, dead-reckoned positions | UI |
| R5.3 | Predict when an STS will fill up | `FillForecaster` (Holt-Winters) + proactive alert | `tests/test_forecast.py` |
| R5.4 | Optimise van pickup routes | `VanRouteOptimizer` (NN + 2-opt) | `tests/test_optimizer.py` |
| R5.5 | Anomaly detection flags unusual amounts | `AnomalyDetector` (robust z + IQR + rules) | `tests/test_anomaly.py` |
| R5.6 | Dashboards: avg wait time, truck utilisation, fuel cost | `/analytics/*` + executive dashboard | `tests/test_analytics.py` |

### Core Deliverables

| Deliverable | Artefact |
|---|---|
| Working prototype | Full-stack app, `docker compose up` or two dev commands |
| Technical write-up (architecture, data flow, how reports reach authorities) | `docs/ARCHITECTURE.md`, `docs/WORKFLOWS.md`, `docs/TECHNICAL_WRITEUP.md` |
| Demo video / live walkthrough | `docs/DEMO_SCRIPT.md` — timed 4-minute walkthrough with the exact click path |

---

## 1. Build Phases

| Phase | Scope | Owner (primary) |
|---|---|---|
| **P0 — Foundation** | Repo scaffold, tooling, CI, env config, docs skeleton | Meherab |
| **P1 — Data layer** | Enums, 17 models, constraints, indexes, Alembic migration, seeder | Golam |
| **P2 — Auth & RBAC** | Argon2, JWT pair, refresh rotation, 6-role guards, visibility filters | Meherab |
| **P3 — Registry APIs** | CRUD for areas, houses, users, STS, vans, trucks, landfills | Golam |
| **P4 — House→STS flow** | Pickup requests, driver queue, collection, capacity/trip guards, notifications | Easin |
| **P5 — Reconciliation** | STS confirmation, variance, flagging, trust score | Easin |
| **P6 — Realtime** | WS hub, topic routing, role-filtered fan-out, client store | Meherab |
| **P7 — STS→Landfill** | Truck requests, recommender, dispatch, 6-stage logging | Golam |
| **P8 — Optimisation** | Fuel model, ETA, van route optimiser, truck scoring | Golam |
| **P9 — AI layer** | Orchestrator, forecaster, anomaly, NL analytics, assistant, triage | Easin |
| **P10 — Frontend shell** | Design system, layouts, auth pages, nav, theming | Meherab |
| **P11 — Role dashboards** | 6 role UIs, live components, maps, charts | All three |
| **P12 — Analytics** | KPI endpoints, executive dashboard, impact report | Easin |
| **P13 — Hardening** | Tests, rate limiting, audit log, error taxonomy, perf tuning | All three |
| **P14 — Docs & polish** | README, write-up, demo script, deployment guide, screenshots | All three |

## 2. Commit Strategy

- **Target:** ~110 commits, three authors, near-equal distribution (±3 commits).
- **Interleaving:** authors alternate in short runs of 1–3 commits — never a long solo block.
- **Message convention:** Conventional Commits (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`, `perf:`, `style:`).
- **Cadence:** commits are ordered so the repository builds coherently at (almost) every point —
  foundation → models → auth → APIs → realtime → AI → UI → tests → docs.
- **Ownership bias:** each author has a recognisable specialism (Meherab: platform/auth/realtime/frontend shell;
  Golam: data layer/registry/dispatch/optimisation; Easin: pickup flow/AI/analytics), but all three
  touch the frontend and tests — exactly like a real team.

| Author | Focus | Approx. commits |
|---|---|---|
| Md. Meherab Hossain Talukder | platform, auth, realtime, design system | ~37 |
| Golam Moula | database, registry, dispatch, optimisation | ~37 |
| EasinTanvir | collection flow, AI layer, analytics | ~37 |

## 3. Definition of Done

A feature is done when it has: a typed schema, a service with the business rule, a router with
RBAC, a test, a UI surface, and a line in the traceability matrix above.
