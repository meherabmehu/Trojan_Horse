# Deployment Guide

Everything you can do yourself is automated. This document covers the handful of steps that
need **your** credentials or accounts.

---

## 0 · Checklist of things only you can do

| # | Task | Where |
|---|---|---|
| 1 | Paste a free **Groq API key** | `backend/.env` → `GROQ_API_KEY` |
| 2 | Generate a production **SECRET_KEY** | `backend/.env` → `SECRET_KEY` |
| 3 | Point `DATABASE_URL` at your managed Postgres | `backend/.env` |
| 4 | Set `NEXT_PUBLIC_API_URL` to the deployed API | Vercel / `frontend/.env.local` |
| 5 | Add the frontend origin to `CORS_ORIGINS` | `backend/.env` |

Steps 1–2 in detail:

```bash
# 2 · a strong JWT secret
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

```
# 1 · Groq  →  https://console.groq.com  →  API Keys  →  Create API Key
GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

> The platform runs perfectly without step 1 — every AI feature falls back to a
> deterministic implementation. Add the key when you want generated narratives.

---

## 1 · Local development

```bash
# ---- database -------------------------------------------------------------
createdb nirmol
psql -d nirmol -c "CREATE USER nirmol WITH PASSWORD 'nirmol';"
psql -d nirmol -c "GRANT ALL PRIVILEGES ON DATABASE nirmol TO nirmol;"
psql -d nirmol -c "GRANT ALL ON SCHEMA public TO nirmol;"

# ---- backend --------------------------------------------------------------
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # edit it now
alembic upgrade head
python -m scripts.seed          # ~2 minutes
uvicorn app.main:app --reload --port 8000

# ---- frontend -------------------------------------------------------------
cd ../frontend
npm install
cp .env.example .env.local
npm run dev
```

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| API docs | http://localhost:8000/docs |
| Health | http://localhost:8000/health |

**Useful commands**

```bash
python -m scripts.seed --reset          # wipe and rebuild the demo city
python -m scripts.seed --days 60        # longer history
pytest                                  # 119 tests
pytest --cov=app --cov-report=term-missing
alembic revision --autogenerate -m "…"  # after changing a model
```

---

## 2 · Docker Compose

```bash
cp backend/.env.example backend/.env    # add your key first
docker compose up --build
```

Brings up PostgreSQL 16, the API (migrated and seeded automatically on first run) and the
frontend. Data persists in the `nirmol-db` volume.

```bash
docker compose down          # stop
docker compose down -v       # stop and delete the database
```

---

## 3 · Production

### 3.1 Database — any managed PostgreSQL 16

Neon, Supabase, Render, Railway and RDS all work. Copy the connection string into
`DATABASE_URL`. `postgres://` and `postgresql://` prefixes are upgraded to the async driver
automatically.

```bash
alembic upgrade head
```

Migration `0002` adds the PostgreSQL-only performance layer — partial indexes, BRIN indexes
on the ledger, the append-only trigger and the KPI materialised view. It is a no-op on other
dialects, so it is safe to run everywhere.

### 3.2 Backend — Render / Railway / Fly.io

**Build command**
```
pip install -r requirements.txt
```

**Start command**
```
alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 2
```

**Environment**
```
APP_ENV=production
DEBUG=false
SECRET_KEY=<the 64-char secret you generated>
DATABASE_URL=<your managed postgres url>
CORS_ORIGINS=https://your-frontend-domain.com
GROQ_API_KEY=<your key>
SCHEDULER_ENABLED=true
RATE_LIMIT_ENABLED=true
```

> **Multiple workers:** the WebSocket hub is in-process. With more than one worker, run the
> scheduler on a single leader (`SCHEDULER_ENABLED=false` on the others) and add a Redis
> pub/sub backplane — the swap point is documented at the top of `app/core/realtime.py`.

### 3.3 Frontend — Vercel

1. Import the repository, set **Root Directory** to `frontend`.
2. Environment variables:
   ```
   NEXT_PUBLIC_API_URL = https://your-api-domain.com
   NEXT_PUBLIC_WS_URL  = wss://your-api-domain.com
   ```
3. Deploy. Framework, build command and output are detected automatically.

> `NEXT_PUBLIC_*` values are inlined at **build** time — after changing them, redeploy.

### 3.4 Post-deployment checks

```bash
curl https://your-api-domain.com/health
# { "status": "healthy", "database": "up", "ai": { "configured": true, … } }
```

- Sign in as admin, open **Ask the Data** — the badge should read `AI`, not `Rule-based`.
- Open two browsers, raise a pickup request in one, confirm it appears in the driver queue
  in the other without a refresh — that verifies the WebSocket path through your proxy.

---

## 4 · Operating notes

### Seeding a production demo

```bash
python -m scripts.seed --days 30
```

Reproducible (fixed random seed) and idempotent — it refuses to run twice unless you pass
`--reset`.

### Backups

Enable point-in-time recovery on your managed database. The custody ledger is the legal
record of the waste chain; treat it as the highest-value table.

### Monitoring

| Endpoint | Purpose |
|---|---|
| `GET /health` | database, WebSocket and AI provider status |
| `GET /metrics` | connection counts, AI call/fallback counters |

Every response carries `X-Request-ID` and `X-Process-Time`; requests over one second are
logged as warnings.

### Rotating the AI key

Update `GROQ_API_KEY` and restart. The circuit breaker resets on boot; no code change is
needed. Setting `AI_ENABLED=false` forces the deterministic path everywhere.

---

## 5 · Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `database unreachable` on startup | Wrong `DATABASE_URL` or Postgres not running | Check `psql "$DATABASE_URL" -c "SELECT 1"` |
| Dashboards empty | Database not seeded | `python -m scripts.seed` |
| Login works but data never loads | `CORS_ORIGINS` missing the frontend origin | Add the exact scheme + host |
| Connection pill stuck on *Reconnecting* | Proxy not forwarding WebSocket upgrades | Enable WS passthrough; ensure `NEXT_PUBLIC_WS_URL` uses `wss://` in production |
| Everything badged `Rule-based` | No AI key, or the breaker is open | Check `GET /api/v1/ai/status` |
| `permission denied for schema public` | Postgres 15+ default grants | `GRANT ALL ON SCHEMA public TO nirmol;` |
| Frontend build runs out of memory | Small build container | `NODE_OPTIONS=--max-old-space-size=2048 npm run build` |
