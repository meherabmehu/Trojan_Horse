<div align="center">

# ♻️ Nirmol

### The Clean-City Operating System for New Dhaka

**`House → Van → STS → Truck → Landfill`** — one unbroken, intelligent, accountable chain.

[![Backend](https://img.shields.io/badge/backend-FastAPI-009688)](#)
[![Frontend](https://img.shields.io/badge/frontend-Next.js%2015-000000)](#)
[![Database](https://img.shields.io/badge/database-PostgreSQL%2016-336791)](#)
[![Tests](https://img.shields.io/badge/tests-119%20passing-1cb56c)](#)

**Team Trojan Horse** · IEC Innovation Competition 2026 · Problem Statement 1

</div>

---

## The problem, in one line

New Dhaka's waste chain has five actors and zero shared state. Everyone works hard; everyone works blind.

| Who | What they said | What was missing |
|---|---|---|
| 🏠 Mrs. Rahman | *"We never know when the van will come."* | **Predictability** |
| 🚐 Van driver | *"Which house do I go to next?"* | **Prioritisation** |
| 🏭 STS manager | *"They come whenever they feel like it. I can't plan."* | **Visibility** |
| 🚛 Landfill manager | *"Some trucks come full. Some don't come at all."* | **Accountability** |

Nirmol turns those five silos into a single real-time nervous system.

📖 **Read the full pitch → [`docs/PROJECT_IDEA.md`](docs/PROJECT_IDEA.md)**

---

## Quick start

You need **Python 3.11+**, **Node 18+** and **PostgreSQL 16**.

> 🆕 **First time setting this up?** Follow [`docs/SETUP.md`](docs/SETUP.md) instead — it
> is a complete step-by-step guide including installing the prerequisites on
> Windows/macOS/Linux, getting a free AI key, and troubleshooting.

```bash
git clone https://github.com/meherabmehu/Trojan_Horse.git
cd Trojan_Horse
```

### 1 · Database

```bash
createdb nirmol
psql -d nirmol -c "CREATE USER nirmol WITH PASSWORD 'nirmol'; GRANT ALL PRIVILEGES ON DATABASE nirmol TO nirmol;"
psql -d nirmol -c "GRANT ALL ON SCHEMA public TO nirmol;"
```

### 2 · Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

cp .env.example .env          # then edit it — see "Where to put your keys" below

alembic upgrade head          # create the schema
python -m scripts.seed        # seed a realistic 30-day city (~2 minutes)

uvicorn app.main:app --reload --port 8000
```

API docs are then live at **http://localhost:8000/docs**

### 3 · Frontend

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

Open **http://localhost:3000** and sign in.

### 4 · Or use Docker

```bash
cp backend/.env.example backend/.env    # add your key, then:
docker compose up --build
```

---

## 🔑 Where to put your keys

Everything that needs a secret is a clearly-marked placeholder. **The platform is fully
functional with no keys at all** — every AI feature falls back to a deterministic
implementation and the UI badges it as `Rule-based`.

| # | What | File | Variable | How to get it |
|---|---|---|---|---|
| 1 | **Groq API key** *(recommended)* | `backend/.env` | `GROQ_API_KEY=` | Free at [console.groq.com](https://console.groq.com) → **API Keys** → **Create API Key**. Starts with `gsk_`. |
| 2 | **JWT secret** *(required for production)* | `backend/.env` | `SECRET_KEY=` | Run `python -c "import secrets; print(secrets.token_urlsafe(64))"` and paste the result. |
| 3 | **Database URL** | `backend/.env` | `DATABASE_URL=` | Already set for a local Postgres. Change only when deploying. |
| 4 | **Gemini key** *(optional 2nd provider)* | `backend/.env` | `GEMINI_API_KEY=` | Free at [aistudio.google.com/apikey](https://aistudio.google.com/apikey). |
| 5 | **API URL for the browser** | `frontend/.env.local` | `NEXT_PUBLIC_API_URL=` | `http://localhost:8000` locally; your deployed API URL in production. |

> ⚠️ Note: the free provider is **Groq** (`console.groq.com`), not xAI's *Grok*. Nirmol
> supports Groq and Gemini out of the box; adding another OpenAI-compatible provider is a
> five-line change in `backend/app/ai/orchestrator.py`.

Verify your key is live: sign in as admin and open **Ask the Data** — the badge switches
from `Rule-based` to `AI`. You can also check `GET /api/v1/ai/status`.

---

## 🔐 Demo accounts

After seeding, every role can be explored. Password for all of them: **`Nirmol@2026`**

| Role | Email | What to look at |
|---|---|---|
| 🏛️ City Administrator | `admin@nirmol.gov.bd` | City KPIs, Ask-the-Data, anomaly centre, custody audit |
| 🗺️ Area Head | `areahead.utn@nirmol.gov.bd` | Ward oversight, flagged trips, complaint queue |
| 🏭 Station Manager | `sts.utn.s1@nirmol.gov.bd` | Live control room, fill forecast, van reconciliation |
| 🚛 Landfill Manager | `landfill.mat@nirmol.gov.bd` | Fleet board, ranked truck dispatch, live map |
| 🚐 Van Driver | `driver1001@nirmol.gov.bd` | Optimised pickup queue, weight logging |
| 🏠 Resident | any `HOUSE_OWNER` in the users table | Request a pickup, watch it confirm live |

---

## What is built

### Chapter 1 — Laying the groundwork
- Digital twin of every **house, van, STS, truck and landfill** with capacity, geolocation and ownership
- **Six roles** with query-level scope narrowing — an area head cannot even *construct* a request that returns another ward's rows
- JWT access + rotating refresh tokens with reuse detection, Argon2id password hashing
- **A van must belong to a valid STS; a truck must belong to an existing landfill** — enforced by `NOT NULL` foreign keys, service validation *and* a typed 422 response

### Chapter 2 — House to STS
- Residents raise pickup requests; every driver in the area sees them instantly over WebSocket
- Driver queue **ordered by the route optimiser**, with a plain-English reason on every stop
- Weight logging with a **hard capacity guard** and the **two-trips-per-day limit** (`CHECK trips_today <= 2`, plus row-locked service checks)
- The resident is notified **the moment** their waste is collected
- STS manager weighs the load; any variance beyond 5% raises an explained, routed anomaly

### Chapter 3 — Seeing the bigger picture
A live control room with **zero page refreshes**: waiting households, van states, fill gauge, and per-van load — all pushed over a role-filtered WebSocket topic bus.

### Chapter 4 — The long haul
- STS raises a truck request; the landfill manager sees every station in the city ranked by urgency
- The **truck recommender** answers the three questions from the brief:
  1. *Can this truck carry the waste?* → hard payload filter
  2. *Does it have enough driving hours left?* → hard 8-hour filter
  3. *Is it the most fuel-efficient choice?* → ranked on litres-per-tonne, with a load-dependent fuel curve
- The human always decides. The system ranks, explains, and records.
- All six stages logged: **arrival → loaded → departure** at the STS, **entry → received → exit** at the landfill

### Chapter 5 — Thinking ahead
Fill forecasting · smart routing · live map · van route optimisation · anomaly detection · executive dashboards — see the [AI section](#-the-ai-layer).

---

## 🧠 The AI layer

Eight features, each with a **deterministic fallback** so the product never breaks.

| Feature | Technique | Fallback |
|---|---|---|
| **STS fill forecasting** | Holt's linear smoothing + recency-weighted inflow; LLM narrates | Pure statistical projection |
| **Anomaly detection** | Robust z-score (median/MAD) + Tukey fences + rule engine; LLM explains & recommends | Statistical verdict + templated advice |
| **Truck recommendation** | Hard-constraint filter → weighted multi-criteria score | *Is* deterministic; LLM only adds prose |
| **Van route optimisation** | Priority-weighted nearest-neighbour + 2-opt on a Haversine matrix | *Is* deterministic |
| **Natural-language analytics** | LLM → restricted intent JSON → **our** whitelisted SQL builder | Keyword→intent matcher (12 common questions) |
| **Role-aware assistant** | RAG over the caller's own live, scoped context | FAQ retrieval by token overlap |
| **Complaint triage** | Zero-shot category + severity + summary | Keyword rules + priority table |
| **Daily ops briefing** | Scheduled digest of yesterday's KPIs and today's risks | Templated statistics digest |

**Security note:** the language model never authors SQL that we execute. It emits a
restricted *intent* object drawn from a fixed vocabulary, compiled to a parameterised query
by our own builder — so prompt injection cannot exfiltrate data.

---

## 🏗️ Architecture

```
Next.js 15 (App Router, RSC)          FastAPI (async)               PostgreSQL 16
├── 6 role workspaces        ──HTTP──▶ ├── routers (HTTP surface)  ├── 20 tables
├── Tailwind design system            ├── services (business rules) ├── 30+ indexes
├── Recharts + Leaflet                ├── optimization (pure fns)   ├── CHECK constraints
└── shared WS client         ──WSS──▶ ├── ai (provider + fallback)  ├── matviews
                                       └── core (auth, db, ws hub)  └── hash-chained ledger
```

Full diagrams — system architecture, workflow, ER, AI pipeline, user flow:

- 📐 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- 🔄 [`docs/WORKFLOWS.md`](docs/WORKFLOWS.md)
- 🗄️ [`docs/DATABASE.md`](docs/DATABASE.md)
- 📋 [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) — with a full requirement traceability matrix
- 📝 [`docs/TECHNICAL_WRITEUP.md`](docs/TECHNICAL_WRITEUP.md) — the competition deliverable
- 🎬 [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) — a timed 4-minute walkthrough
- 🚀 [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)

---

## ⚙️ Continuous integration

The workflow lives at `ci/github-actions-ci.yml`. GitHub only accepts files under
`.github/workflows/` from a token carrying the `workflow` scope, so enable it once with:

```bash
mkdir -p .github/workflows
cp ci/github-actions-ci.yml .github/workflows/ci.yml
git add .github/workflows/ci.yml
git commit -m "ci: enable github actions"
git push
```

It runs `ruff`, the full pytest suite against a real PostgreSQL service, verifies the
migrations apply, then type-checks and builds the frontend.

---

## 🧪 Tests

```bash
cd backend
pytest                    # 119 tests
pytest --cov=app          # with coverage
```

The suite is organised around the problem statement's own rules — if a test fails, the
system is permitting something the specification forbids.

| File | Covers |
|---|---|
| `test_policies.py` | Capacity, the 2-trip limit, the 8-hour limit, midnight rollover |
| `test_optimization.py` | Fuel curve, truck ranking, route ordering, urgency preservation |
| `test_auth_rbac.py` | Login, token rotation, reuse detection, privilege escalation, six-role visibility |
| `test_workflow.py` | The full House → Van → STS → Truck → Landfill journey |
| `test_intelligence.py` | Forecasting, anomaly detection, NL intent parsing, triage, fallback guarantee |

---

## 📁 Repository layout

```
Trojan_Horse/
├── backend/
│   ├── app/
│   │   ├── core/           config · database · security · deps · realtime · scheduler
│   │   ├── models/         20 SQLAlchemy models with DB-level constraints
│   │   ├── schemas/        Pydantic v2 request/response contracts
│   │   ├── services/       business rules — custody, policies, collection, dispatch
│   │   ├── optimization/   geo · fuel model · truck selector · route optimiser
│   │   ├── ai/             orchestrator · forecasting · anomaly · nl-analytics · assistant
│   │   └── api/routers/    auth · registry · collection · sts · dispatch · intelligence · analytics · ws
│   ├── alembic/            migrations, incl. PostgreSQL-specific performance layer
│   ├── scripts/seed.py     reproducible 30-day city simulation
│   └── tests/              119 tests
├── frontend/
│   └── src/
│       ├── app/            26 routes across six role workspaces
│       ├── components/     design system · app shell · assistant · charts · map
│       ├── hooks/          data fetching · shared websocket client
│       └── lib/            typed api client · formatting helpers
└── docs/                   idea · architecture · database · workflows · plan · write-up · demo · deployment
```

---

## 👥 Team Trojan Horse

| | Focus |
|---|---|
| **Md. Meherab Hossain Talukder** | Platform, authentication & RBAC, realtime layer, design system |
| **Golam Moula** | Data layer, registry, dispatch, optimisation engine |
| **EasinTanvir** | Collection flow, AI layer, analytics |

---

<div align="center">

**The people of New Dhaka already did their part.
Nirmol makes sure the system finally does its part too.**

</div>
