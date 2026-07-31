# Workflow, User-Flow & AI Pipeline Diagrams

## 1. End-to-End Operational Workflow

```mermaid
flowchart TD
    Start(["🏠 Mrs. Rahman ties her waste bag"]) --> Req["Taps <b>Request Pickup</b><br/>est. kg + category + note"]
    Req --> Val{"Open request<br/>already exists?"}
    Val -->|Yes| Dup["Show existing request + live ETA"]
    Val -->|No| Create["Create PICKUP_REQUEST · status=PENDING<br/>AI assigns priority from history"]
    Create --> Push1["📡 WS → all drivers in the area"]

    Push1 --> Queue["🚐 Driver queue<br/>sorted by AI route optimiser<br/>(priority × distance × wait time)"]
    Queue --> Claim["Driver claims request"]
    Claim --> Drive["Navigate to house"]
    Drive --> Weigh["Log collected kg"]

    Weigh --> Cap{"van.load + kg<br/>≤ capacity?"}
    Cap -->|No| Reject["❌ 409 VAN_OVER_CAPACITY<br/>→ suggest return to STS"]
    Cap -->|Yes| Trip{"trips_today < 2?"}
    Trip -->|No| Reject2["❌ 409 TRIP_LIMIT_REACHED"]
    Trip -->|Yes| Commit["✅ INSERT collection<br/>UPDATE van load<br/>APPEND custody_event"]

    Commit --> Notify["🔔 House owner notified instantly<br/>'Collected 12 kg at 9:42 AM'"]
    Commit --> More{"More houses<br/>& capacity left?"}
    More -->|Yes| Queue
    More -->|No| Return["Van returns to STS<br/>status = RETURNING"]

    Return --> Confirm["🏭 STS manager weighs load<br/>enters confirmed kg"]
    Confirm --> Var{"|driver − STS|<br/>> tolerance?"}
    Var -->|Yes| Flag["🚩 Raise WEIGHT_VARIANCE anomaly<br/>AI explains · trust score updated<br/>→ Area Head"]
    Var -->|No| Ok["Trip CONFIRMED"]
    Flag --> Ok
    Ok --> AddSTS["STS load += confirmed kg<br/>fill % recomputed · snapshot written"]

    AddSTS --> Fore["🧠 Forecaster projects fill curve"]
    Fore --> Thresh{"fill % ≥ threshold<br/>OR projected full < 3 h?"}
    Thresh -->|No| Idle["Keep accepting vans"]
    Thresh -->|Yes| TReq["STS manager (or auto) raises<br/>TRUCK_REQUEST → landfill"]

    TReq --> Rec["🧮 Truck Recommender<br/>filter: payload ≥ load, hours_left ≥ trip_hours, status = IDLE<br/>score: fuel cost ↓ · hours headroom ↑ · proximity ↑"]
    Rec --> Rank["Ranked shortlist + plain-English reason per truck"]
    Rank --> Human["🚛 Landfill manager makes the final call"]
    Human --> Disp["Dispatch truck · status = DISPATCHED"]

    Disp --> L1["Log arrival at STS"]
    L1 --> L2["Log amount loaded"]
    L2 --> L3["Log departure"]
    L3 --> L4["Log landfill entry"]
    L4 --> L5["Log amount received"]
    L5 --> L6["Log exit"]
    L6 --> Close["Chain sealed · fuel & hours booked<br/>STS load reduced · KPIs updated"]
    Close --> End(["♻️ Waste fully accounted for"])

    style Start fill:#dcfce7,stroke:#16a34a
    style End fill:#dcfce7,stroke:#16a34a
    style Reject fill:#fee2e2,stroke:#dc2626
    style Reject2 fill:#fee2e2,stroke:#dc2626
    style Flag fill:#fef3c7,stroke:#d97706
    style Rec fill:#f3e8ff,stroke:#7c3aed
    style Fore fill:#f3e8ff,stroke:#7c3aed
```

## 2. User Flow — All Six Roles

```mermaid
flowchart LR
    L(["🔐 Login"]) --> R{"Role?"}

    R -->|HOUSE_OWNER| H1["My Bin"]
    H1 --> H2["Request pickup"] --> H3["Live status + ETA"] --> H4["Pickup confirmed 🔔"]
    H1 --> H5["Pickup history & kg chart"]
    H1 --> H6["File complaint → AI triage"]
    H1 --> H7["💬 Ask the assistant"]

    R -->|VAN_DRIVER| D1["Today's Run"]
    D1 --> D2["AI-ordered request queue"] --> D3["Claim & navigate"] --> D4["Log weight"]
    D4 --> D5["Capacity bar + trips 1/2"] --> D6["Return to STS"] --> D7["Await confirmation"]

    R -->|STS_MANAGER| S1["Control Room (live)"]
    S1 --> S2["Waiting houses"]
    S1 --> S3["Van board: collecting / returning / idle + load"]
    S1 --> S4["Fill gauge + forecast curve"]
    S1 --> S5["Confirm inbound van · flag variance"]
    S1 --> S6["Request truck"]
    S1 --> S7["Log truck arrival / loaded / departure"]

    R -->|LANDFILL_MANAGER| F1["Command Centre"]
    F1 --> F2["All city STS ranked by urgency"]
    F1 --> F3["Fleet board + hours-driven bars"]
    F1 --> F4["🧮 Ranked truck recommendation"] --> F5["Dispatch"]
    F1 --> F6["Log entry / received / exit"]
    F1 --> F7["Live map of estimated truck positions"]

    R -->|AREA_HEAD| A1["Area Overview"]
    A1 --> A2["Manage STS & vans in my area"]
    A1 --> A3["Assign drivers"]
    A1 --> A4["Adjudicate flagged trips"]
    A1 --> A5["Area KPIs & complaint queue"]

    R -->|ADMIN| M1["City Console"]
    M1 --> M2["Full CRUD: users, areas, houses, vans, STS, trucks, landfills"]
    M1 --> M3["City-wide KPI dashboard"]
    M1 --> M4["🧠 Ask-the-data (NL analytics)"]
    M1 --> M5["Anomaly centre"]
    M1 --> M6["Audit log"]

    style L fill:#e0f2fe,stroke:#0284c7
    style M4 fill:#f3e8ff,stroke:#7c3aed
    style F4 fill:#f3e8ff,stroke:#7c3aed
    style D2 fill:#f3e8ff,stroke:#7c3aed
    style H6 fill:#f3e8ff,stroke:#7c3aed
    style S4 fill:#f3e8ff,stroke:#7c3aed
```

## 3. AI Pipeline

```mermaid
flowchart TB
    subgraph SRC["📥 Signals"]
        S1["custody_events (ledger)"]
        S2["sts_fill_snapshots (time-series)"]
        S3["collections / trips"]
        S4["complaints (free text)"]
        S5["user question (free text)"]
    end

    subgraph FE["🔧 Feature Layer"]
        F1["Rolling windows<br/>1h / 6h / 24h / 7d"]
        F2["Seasonality decomposition<br/>hour-of-day × day-of-week"]
        F3["Robust statistics<br/>median, MAD, IQR"]
        F4["Haversine distance matrix"]
        F5["Actor behaviour profile<br/>variance history, trust score"]
    end

    subgraph ENG["🧠 Intelligence Engines"]
        E1["<b>Fill Forecaster</b><br/>Holt-Winters + weighted inflow rate<br/>→ 'STS-04 full in 2h 10m' (±18m)"]
        E2["<b>Anomaly Detector</b><br/>robust z-score + IQR + rule engine<br/>+ IsolationForest ensemble"]
        E3["<b>Truck Recommender</b><br/>hard-constraint filter → multi-criteria<br/>weighted score → ranked list"]
        E4["<b>Van Route Optimiser</b><br/>priority-weighted nearest-neighbour<br/>+ 2-opt improvement"]
        E5["<b>NL → Intent Compiler</b><br/>LLM emits restricted JSON intent<br/>→ whitelisted SQL builder"]
        E6["<b>Complaint Triage</b><br/>zero-shot category + severity"]
        E7["<b>Citizen / Ops Assistant</b><br/>RAG over live scoped context"]
    end

    subgraph LLM["🤖 LLM Gateway"]
        P1["Groq · llama-3.3-70b-versatile"]
        CB["Circuit breaker<br/>timeout 12s · 2 retries · 60s open"]
        FB["Deterministic fallback<br/>templates + pure statistics<br/><b>zero API key required</b>"]
    end

    subgraph OUT["📤 Delivered To"]
        O1["Dashboards & charts"]
        O2["🔔 Proactive alerts"]
        O3["Ranked action lists"]
        O4["Plain-English explanations"]
        O5["ai_insights table (cached, auditable)"]
    end

    S1 & S2 & S3 --> F1 & F2 & F3
    S3 --> F4 & F5
    F1 & F2 --> E1
    F3 & F5 --> E2
    F4 --> E3 & E4
    S4 --> E6
    S5 --> E5 & E7

    E1 & E2 & E5 & E6 & E7 --> CB
    CB --> P1
    CB -.->|"no key · 429 · timeout · breaker open"| FB
    P1 --> OUT
    FB --> OUT
    E3 & E4 --> OUT

    style ENG fill:#faf5ff,stroke:#7c3aed
    style LLM fill:#f3e8ff,stroke:#7c3aed
    style FB fill:#dcfce7,stroke:#16a34a
```

### AI Feature Catalogue

| # | Feature | Technique | Deterministic fallback | Where it appears |
|---|---|---|---|---|
| 1 | **STS Fill Forecasting** | Holt-Winters exponential smoothing over hourly snapshots + weighted recent inflow; LLM narrates the result | Pure weighted-inflow linear projection | STS control room, Landfill command |
| 2 | **Anomaly Detection** | Robust z-score (median/MAD) + IQR fences + rule engine + IsolationForest ensemble; LLM writes explanation & recommended action | Statistical verdict + templated explanation | Anomaly centre, flagged trips |
| 3 | **Truck Recommendation** | Hard-constraint filter (payload, hours-left, availability) → weighted multi-criteria score on fuel/hours/proximity | *Is* deterministic; LLM only adds prose | Landfill dispatch screen |
| 4 | **Van Route Optimisation** | Priority-weighted nearest-neighbour seed + 2-opt local search on a Haversine matrix | *Is* deterministic | Driver queue ordering |
| 5 | **Natural-Language Analytics** | LLM → restricted intent JSON → our whitelisted SQL builder → chart + narrative | Keyword→intent matcher covering the 12 most common questions | Admin "Ask the data" |
| 6 | **Citizen / Ops Assistant** | RAG over role-scoped live context (their bin, their van, their STS) | FAQ retrieval with cosine similarity over TF-IDF | Floating assistant on every page |
| 7 | **Complaint Triage** | Zero-shot classification → category, severity, suggested owner, one-line summary | Keyword rules + priority table | Complaint inbox |
| 8 | **Daily Ops Briefing** | Scheduled digest summarising yesterday's KPIs, top risks and today's watch-list | Templated statistics digest | Admin / Area Head home |

> **Design guarantee:** every AI call goes through `ai/orchestrator.py`. If `GROQ_API_KEY`
> is absent, rate-limited, slow, or the circuit breaker is open, the request transparently
> falls back to the deterministic path and the response is tagged `"source": "fallback"`.
> The product is fully functional and demonstrable **with no API key at all**.

## 4. Deployment Topology

```mermaid
flowchart LR
    U["👥 Users"] --> CDN["Vercel Edge / CDN"]
    CDN --> FE["Next.js 15<br/>(Vercel or Docker)"]
    FE -->|"HTTPS + WSS"| LB["Nginx / Render"]
    LB --> API1["FastAPI worker 1"]
    LB --> API2["FastAPI worker n"]
    API1 & API2 --> PG[("PostgreSQL 16<br/>managed, daily PITR backups")]
    API1 & API2 -.-> RD[("Redis<br/>cache + WS backplane")]
    API1 & API2 -.-> GQ["Groq API"]
    SCH["Scheduler (single leader)"] --> PG
```
