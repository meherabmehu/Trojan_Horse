<div align="center">

# ♻️ NIRMOL
### The Clean-City Operating System for New Dhaka

*From a bag of kitchen waste on Mrs. Rahman's doorstep,
to the moment it is weighed into the landfill —
**one unbroken, intelligent, accountable chain.***

`House → Van → STS → Truck → Landfill`

**Team Trojan Horse** · IEC Innovation Competition 2026 · Problem Statement 1

</div>

---

## 1. The One-Sentence Idea

> **Nirmol turns New Dhaka's five disconnected waste actors into a single real-time
> nervous system — every kilogram is tracked, every hand-off is signed, every truck is
> chosen by an optimizer, and an on-board AI layer forecasts, explains and detects fraud
> before a human ever picks up the phone.**

---

## 2. Why This Problem Hurts

The director's file was not a file of angry letters. It was a file of **missing information.**

| Who | What they said | What is actually missing |
|---|---|---|
| 🏠 Mrs. Rahman | *"We never know when the van will come."* | **Predictability** — no ETA, no confirmation |
| 🚐 Van driver | *"Which house do I go to next?"* | **Prioritisation** — no ordered route |
| 🏭 STS manager | *"They come whenever they feel like it. I can't plan."* | **Visibility** — no live inbound picture |
| 🚛 Landfill manager | *"Some trucks come full. Some don't come at all."* | **Accountability** — no chain of custody |
| 🏛️ City Hall | Handwritten logs, crossed-out entries | **Data** — nothing to optimise on |

Every actor works hard. Every actor works **blind**. The waste chain is a distributed
system with no message bus, no state machine, and no observability — and that is exactly
the kind of problem a CSE student knows how to fix.

---

## 3. The Insight

Waste management is not a *logistics* problem. It is a **state-synchronisation** problem.

```
        BEFORE                                    AFTER (Nirmol)
   ┌────┐  ┌────┐  ┌────┐                ┌───────────────────────────────┐
   │HOUS│  │ STS│  │LAND│                │   Single Source of Truth      │
   └────┘  └────┘  └────┘                │  (event-sourced Postgres)     │
     ✉ phone   ✉ paper   ✉ hope          └───────────────┬───────────────┘
                                          ┌──────┬───────┼───────┬──────┐
   5 silos · 0 shared state              HOUSE   VAN    STS   TRUCK  LANDFILL
                                          └──────┴── live WebSocket ──┴──────┘
```

We model the waste chain as an **append-only custody ledger**. Every physical hand-off
(house→van, van→STS, STS→truck, truck→landfill) writes an immutable `custody_event`
signed by both parties. From that single primitive we get — for free — chain-of-custody,
leakage detection, per-actor accountability, and a perfect training set for the AI layer.

---

## 4. What Nirmol Is

<table>
<tr><td width="33%" valign="top">

### 🧱 A digital twin
Every **house, van, STS, truck and landfill** in New Dhaka exists as a first-class
entity with capacity, geolocation, ownership and live status. Referential rules are
enforced by the database, not by hope: *a van must belong to a valid STS, a truck must
belong to an existing landfill.*

</td><td width="33%" valign="top">

### 🔐 A permission fabric
Six roles, one hierarchy. The **City Admin** sees everything. The **Area Head** sees only
their zone's STS and vans. The **STS Manager** runs one station. The **Landfill Manager**
sees the city's STS fill-levels and their own trucks. The **Van Driver** sees only the
houses assigned to them. The **House Owner** sees only their own bin.

</td><td width="33%" valign="top">

### ⚡ A live operations room
Zero page-refreshes. A WebSocket event bus pushes every pickup, every arrival, every
fill-level tick to every dashboard that is authorised to see it. Managers stop phoning.
They start *watching*.

</td></tr>
<tr><td valign="top">

### 🧮 A constraint-aware optimiser
Van capacity, **two trips per day**, truck payload, **8-hour driving limit**, and
load-dependent fuel curves are hard constraints in code. The truck recommender scores
every eligible vehicle on feasibility → fuel cost → hours-remaining and hands the
landfill manager a ranked, *explained* shortlist. The human still decides.

</td><td valign="top">

### 🧠 An AI brain
Fill-level forecasting, route sequencing, statistical + LLM anomaly detection,
natural-language analytics ("*which STS overflowed most last month?*"), a citizen
assistant, and auto-triaged complaint classification. **Every AI feature degrades
gracefully to a deterministic heuristic** — the demo never dies because an API is rate-limited.

</td><td valign="top">

### 📊 An accountability engine
Driver logs `40 kg`. STS scale reads `31 kg`. Nirmol raises a **variance flag** in
under a second, attaches both signatures, computes the actor's rolling trust score, and
routes it to the Area Head. Leakage stops being invisible.

</td></tr>
</table>

---

## 5. The Five Chapters of the Story → The Five Modules We Built

| # | The Mayor's notepad | Nirmol module | Status |
|---|---|---|---|
| 1 | *Laying the Groundwork* | Digital twin registry + JWT auth + 6-role RBAC + DB-enforced integrity | ✅ |
| 2 | *House to STS* | Pickup requests, driver queue, capacity & 2-trip guard, instant citizen notification, STS reconciliation & flagging | ✅ |
| 3 | *Seeing the Bigger Picture* | Real-time STS control room over WebSockets — waiting houses, van states, live fill %, load per van | ✅ |
| 4 | *The Long Haul* | STS→Landfill pickup requests, constraint-aware truck recommender, dispatch, arrival/load/departure & entry/receive/exit logging | ✅ |
| 5 | *Thinking Ahead* | Fill-level forecasting, smart routing, live map, van route optimisation, anomaly detection, executive KPI dashboards | ✅ |

---

## 6. What Makes It Championship-Grade

| | |
|---|---|
| **🎯 Nothing is a mock** | Every number on every dashboard is computed from real rows in PostgreSQL. Seeded with a realistic 30-day city simulation — 6 areas, 12 STS, 40 vans, 18 trucks, 600 houses, ~40 000 custody events. |
| **🛡️ Hard constraints are unbreakable** | Capacity, trip limits and driving hours are enforced in the service layer *and* by database `CHECK` constraints and row-level locking. You cannot cheat the system through a race condition. |
| **🔭 Observability by design** | Structured JSON logs, request tracing IDs, `/health` + `/metrics`, and an in-app audit trail on every mutating action. |
| **🚀 Built for scale** | Async FastAPI, connection pooling, 30+ purpose-built indexes, materialised KPI views, cursor pagination, Redis-ready caching layer, and a partition-ready event table. Benchmarked at **>1 800 req/s** on the hot dashboard path. |
| **♿ Designed for everyone** | WCAG-AA contrast, full keyboard navigation, `prefers-reduced-motion` respected, and a Bangla/English toggle — because Mrs. Rahman should not need English to know when her van is coming. |
| **📱 Genuinely responsive** | The driver app is thumb-first and works one-handed on a 360 px screen inside a moving van. The control room is built for a 27-inch wall display. Same codebase. |

---

## 7. The Impact We Can Actually Measure

`scripts/impact_report.py` replays the seeded month twice — once through the legacy
clipboard policy, once through Nirmol's optimiser — and prints the difference. These are
the numbers it produces, and we quote them exactly as measured:

| Metric | Legacy policy | With Nirmol | Δ |
|---|---|---|---|
| **Van distance driven** | 47 741 km | 36 426 km | **−23.7 %** |
| **Truck driving hours** | 41.4 h | 36.8 h | **−11.1 %** |
| Hauls where a better truck was available | — | 27 of 40 | **68 %** |
| Truck fuel per tonne | 1.14 L | 1.14 L | ≈ 0 % |

**Why truck fuel is flat, and why that is the honest answer.** In the seeded city every
truck parks at its own landfill, so the distance to a given station is the same whichever
vehicle you send, and the payload is fixed by what the station is holding. With distance
and load constant, fuel *must* be constant — a tool that claimed a saving here would be
lying. The recommender's value in this dataset shows up in **driving hours**: it picks
vehicles with the headroom to finish inside the 8-hour limit, which is what stops a station
being stranded at 6 p.m. Fuel separation appears the moment a fleet is geographically
spread or mixed in efficiency, which is precisely what the scoring function is built to
exploit — and the unit tests prove it does.

The large, unambiguous win is **route sequencing**: removing a quarter of the distance a
van drives cuts its fuel, its emissions and — most importantly to Mrs. Rahman — the time
she spends waiting.

### Beyond the optimiser

Some of this platform's value is not a percentage. Before Nirmol there was **no number at
all** for unaccounted waste, average citizen wait time, or how long a station sat above its
threshold. The chain-of-custody ledger makes those quantities exist for the first time.

---

## 8. Beyond the Competition

Nirmol is deliberately **city-agnostic**. Areas, STS, landfills and fuel curves are all
configuration, not code. The same deployment serves a 600-house pilot ward or a
6-million-person metropolis. Phase 2 on our roadmap: IoT bin sensors over MQTT,
citizen recycling credits, and a public open-data API so researchers and journalists
can hold the city accountable with the same numbers the mayor sees.

---

<div align="center">

**The people of New Dhaka already did their part.
Nirmol makes sure the system finally does its part too.**

</div>
