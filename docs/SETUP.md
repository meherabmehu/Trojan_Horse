# Running Nirmol on your laptop — complete guide

Everything below is copy-paste. Follow it top to bottom the first time.

---

## Step 0 · Install the three prerequisites

You need **Git**, **Python 3.11+**, **Node.js 18+**, and **PostgreSQL 16**.

### Windows

Open **PowerShell as Administrator** and run:

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e
winget install --id OpenJS.NodeJS.LTS -e
winget install --id PostgreSQL.PostgreSQL.16 -e
```

> During the PostgreSQL install it asks for a **superuser password**. Write it down —
> you need it in Step 2. The installer also offers a port (keep `5432`) and Stack Builder
> (you can skip Stack Builder).

**Close and reopen PowerShell** so the new commands are on your PATH.

### macOS

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew install git python@3.12 node postgresql@16
brew services start postgresql@16
echo 'export PATH="/opt/homebrew/opt/postgresql@16/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

### Ubuntu / Debian Linux

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip postgresql-16 curl
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
sudo systemctl start postgresql && sudo systemctl enable postgresql
```

### Verify everything installed

```bash
git --version        # 2.x
python --version     # 3.11 or higher   (Linux/macOS: python3 --version)
node --version       # v18 or higher
psql --version       # 16.x
```

If any command is "not found", reopen your terminal. If it still fails, that tool did not
install — redo just that one.

---

## Step 1 · Download the project

```bash
cd Desktop
git clone https://github.com/meherabmehu/Trojan_Horse.git
cd Trojan_Horse
```

You now have the whole project. Everything from here happens inside this folder.

---

## Step 2 · Create the database

The app needs an empty PostgreSQL database called `nirmol` and a user called `nirmol`.

### Windows

```powershell
# Enter the Postgres shell (it will ask for the superuser password from Step 0)
psql -U postgres
```

Then paste these four lines **one at a time** at the `postgres=#` prompt:

```sql
CREATE DATABASE nirmol;
CREATE USER nirmol WITH PASSWORD 'nirmol';
GRANT ALL PRIVILEGES ON DATABASE nirmol TO nirmol;
\c nirmol
GRANT ALL ON SCHEMA public TO nirmol;
\q
```

### macOS / Linux

```bash
psql postgres -c "CREATE DATABASE nirmol;"
psql postgres -c "CREATE USER nirmol WITH PASSWORD 'nirmol';"
psql postgres -c "GRANT ALL PRIVILEGES ON DATABASE nirmol TO nirmol;"
psql -d nirmol -c "GRANT ALL ON SCHEMA public TO nirmol;"
```

> On Linux you may need `sudo -u postgres psql` instead of `psql`.

**Test it worked:**

```bash
psql "postgresql://nirmol:nirmol@localhost:5432/nirmol" -c "SELECT 1;"
```

If you see a table with `1` in it, the database is ready.

> ⚠️ **That last `GRANT ALL ON SCHEMA public` line matters.** PostgreSQL 15 and newer
> removed the default permission. Skipping it causes
> `permission denied for schema public` when you run the migration in Step 4.

---

## Step 3 · Get your free AI key (2 minutes)

**You can skip this entirely** — the app works fully without it and shows `Rule-based`
badges instead of `AI` badges. But it takes two minutes and makes the demo stronger.

1. Go to **https://console.groq.com**
2. Sign in with Google or GitHub (free, no credit card)
3. Left sidebar → **API Keys** → **Create API Key**
4. Name it `nirmol`, click Submit
5. **Copy the key immediately** — it starts with `gsk_` and is shown only once

> ⚠️ Note: the free provider is **Groq** (groq.com), *not* xAI's **Grok**. Different
> companies, similar names. You want console.groq.com.

Keep this key in your clipboard for the next step.

---

## Step 4 · Set up the backend

Open a terminal in the `Trojan_Horse` folder.

### 4a · Create a virtual environment and install packages

**Windows:**
```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

You will see `(.venv)` at the start of your prompt. That means it worked.

> **Keep this terminal open.** Every backend command below assumes `(.venv)` is active.
> If you close it, reactivate with `.venv\Scripts\activate` (Windows) or
> `source .venv/bin/activate` (Mac/Linux).

### 4b · Create your `.env` file

**Windows:**
```powershell
copy .env.example .env
notepad .env
```

**macOS / Linux:**
```bash
cp .env.example .env
nano .env      # or: code .env
```

Now change **exactly two lines** in that file:

**Line 1 — your AI key** (find the line `GROQ_API_KEY=` and paste your key after the `=`):

```
GROQ_API_KEY=gsk_paste_your_actual_key_here
```

If you skipped Step 3, leave it blank — the app still runs.

**Line 2 — your secret key.** First generate one:

```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Copy the long string it prints, then find `SECRET_KEY=` in `.env` and replace it:

```
SECRET_KEY=paste_the_long_random_string_here
```

**Leave everything else as-is.** `DATABASE_URL` is already correct for the database you
created in Step 2.

Save and close the file.

### 4c · Create the database tables

```bash
alembic upgrade head
```

You should see `Running upgrade -> 0001` and `0001 -> 0002`. This creates all 20 tables,
the indexes, and the constraints.

### 4d · Fill it with demo data

```bash
python -m scripts.seed
```

**This takes about 2 minutes.** It builds a realistic city: 6 areas, 12 transfer stations,
46 vans, 18 trucks, 600 houses, and 30 days of collections and truck hauls.

At the end it prints your login accounts. **Screenshot this** — you need the resident email:

```
  Demo accounts (password: Nirmol@2026)

    City admin ........ admin@nirmol.gov.bd
    Area head ......... areahead.utn@nirmol.gov.bd
    STS manager ....... sts.utn.s1@nirmol.gov.bd
    Landfill manager .. landfill.mat@nirmol.gov.bd
    Van driver ........ driver1001@nirmol.gov.bd
    Resident .......... farhana.chowdhury1@nirmol.gov.bd     ← yours will differ
```

### 4e · Start the backend

```bash
uvicorn app.main:app --reload --port 8000
```

You should see `Uvicorn running on http://127.0.0.1:8000`.

**Leave this terminal running.** Open http://localhost:8000/docs in a browser — you should
see the interactive API documentation with all 78 endpoints.

---

## Step 5 · Set up the frontend

**Open a SECOND terminal** (leave the backend one running). Navigate to the project again:

```bash
cd Desktop/Trojan_Horse/frontend
```

### 5a · Install packages

```bash
npm install
```

Takes about a minute. Warnings are normal; errors are not.

### 5b · Create the frontend env file

**Windows:**
```powershell
copy .env.example .env.local
```

**macOS / Linux:**
```bash
cp .env.example .env.local
```

**No editing needed** — the defaults already point at `http://localhost:8000`.

### 5c · Start it

```bash
npm run dev
```

You should see `Ready in ...` and `Local: http://localhost:3000`.

---

## Step 6 · Open the app

Go to **http://localhost:3000**

You will land on the sign-in page. On the right there are **five demo buttons** — click any
one and it fills in the email and password for you, then press **Sign in**.

| Click this | To see |
|---|---|
| **City Administrator** | KPI dashboard, Ask-the-Data, anomaly centre, custody audit |
| **Station Manager** | Live control room, fill forecast, weigh-and-confirm vans |
| **Landfill Manager** | Fleet board, **ranked truck dispatch**, live map |
| **Van Driver** | AI-ordered pickup queue, capacity guard |
| **Area Head** | Ward oversight, flagged trips, complaints |

For the **Resident** view, type in the email the seeder printed in Step 4d, with password
`Nirmol@2026`.

### Confirm your AI key is working

Sign in as **City Administrator** → click **Ask the Data** in the sidebar → type
*"Which area collected the most waste last month?"*

- Badge says **`AI`** (purple) → your Groq key is live ✅
- Badge says **`Rule-based`** (grey) → no key, or the key is wrong (app still works fine)

You can also check http://localhost:8000/api/v1/ai/status.

---

## Every time you want to run it again

You do **not** repeat the setup. Just two terminals:

**Terminal 1 — backend:**
```bash
cd Desktop/Trojan_Horse/backend
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Mac/Linux
uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — frontend:**
```bash
cd Desktop/Trojan_Horse/frontend
npm run dev
```

Then open http://localhost:3000

---

## Alternative: one command with Docker

If you have **Docker Desktop** installed, you can skip Steps 0, 2, 4 and 5 entirely:

```bash
cd Trojan_Horse
cp backend/.env.example backend/.env      # then paste your GROQ_API_KEY into it
docker compose up --build
```

This starts PostgreSQL, runs the migrations, seeds the data, and launches both the API and
the web app. First run takes ~5 minutes. Then open http://localhost:3000.

To stop: `Ctrl+C`, then `docker compose down`.
To wipe the database and start clean: `docker compose down -v`.

---

## Where the tokens and settings live — summary

| What | File | Line | Required? |
|---|---|---|---|
| **Groq AI key** | `backend/.env` | `GROQ_API_KEY=` | Optional — app works without it |
| **JWT secret** | `backend/.env` | `SECRET_KEY=` | Yes — generate your own |
| **Database connection** | `backend/.env` | `DATABASE_URL=` | Already correct for local setup |
| **Gemini key** (2nd AI provider) | `backend/.env` | `GEMINI_API_KEY=` | Optional |
| **API address for browser** | `frontend/.env.local` | `NEXT_PUBLIC_API_URL=` | Already correct |

> 🔒 `.env` and `.env.local` are in `.gitignore` — your keys will **never** be committed
> to GitHub. That is deliberate.

---

## Database — the commands you'll actually need

All of these run from the `backend` folder with `(.venv)` active.

```bash
# Rebuild the demo city from scratch (wipes and reseeds)
python -m scripts.seed --reset

# Seed a longer history (more data for the charts)
python -m scripts.seed --reset --days 60

# Apply migrations (after pulling new code)
alembic upgrade head

# See the measured impact report
python -m scripts.impact_report

# Run the test suite (119 tests)
pytest
```

**Inspect the database directly:**

```bash
psql "postgresql://nirmol:nirmol@localhost:5432/nirmol"
```

Useful queries once inside:

```sql
\dt                                        -- list all 20 tables
SELECT COUNT(*) FROM collections;          -- ~20,000
SELECT COUNT(*) FROM custody_events;       -- ~45,000
SELECT code, current_load_kg, capacity_kg FROM sts ORDER BY code;
SELECT email, role FROM users WHERE role = 'HOUSE_OWNER' LIMIT 5;   -- resident logins
\q                                         -- quit
```

**Completely reset the database:**

```bash
psql -U postgres -c "DROP DATABASE nirmol;"
psql -U postgres -c "CREATE DATABASE nirmol;"
psql -U postgres -d nirmol -c "GRANT ALL ON SCHEMA public TO nirmol;"
alembic upgrade head
python -m scripts.seed
```

---

## If something goes wrong

| Problem | Cause | Fix |
|---|---|---|
| `psql: command not found` | Postgres not on PATH | **Windows:** add `C:\Program Files\PostgreSQL\16\bin` to your PATH, reopen terminal. **Mac:** `brew services start postgresql@16` |
| `permission denied for schema public` | Missed the last GRANT in Step 2 | `psql -U postgres -d nirmol -c "GRANT ALL ON SCHEMA public TO nirmol;"` |
| `connection refused` on port 5432 | PostgreSQL isn't running | **Win:** Services → PostgreSQL → Start. **Mac:** `brew services start postgresql@16`. **Linux:** `sudo systemctl start postgresql` |
| `password authentication failed` | Wrong password in `DATABASE_URL` | Make sure Step 2 used password `nirmol`, and `.env` matches |
| Dashboards are empty | Database not seeded | `python -m scripts.seed` |
| `ModuleNotFoundError` | Virtual environment not active | Look for `(.venv)` in your prompt; reactivate it |
| Login works but nothing loads | Backend not running | Check Terminal 1; visit http://localhost:8000/health |
| Connection pill stuck on "Reconnecting" | Backend restarted | Refresh the browser page |
| Everything badged `Rule-based` | No AI key / wrong key | Check `GROQ_API_KEY` in `backend/.env`, restart the backend |
| `Port 8000 already in use` | Something else is on that port | Use `--port 8001`, and change `NEXT_PUBLIC_API_URL` in `frontend/.env.local` to match |
| `npm install` fails | Old Node version | `node --version` must be 18+. Reinstall Node LTS |

**Golden rule:** after changing anything in `backend/.env`, **restart the backend**
(`Ctrl+C`, then run `uvicorn` again). After changing `frontend/.env.local`, restart
`npm run dev`.

---

## Before you demo to the judges

1. Run `python -m scripts.seed --reset` an hour before, so the data looks fresh
2. Have both terminals already running — don't start them on stage
3. Open **two browser windows side by side** — that's what makes the realtime story land
4. Read `docs/DEMO_SCRIPT.md` — it's a timed 4-minute walkthrough with the exact click path
   and prepared answers for likely judge questions
5. Confirm the `AI` badge is showing before you begin
