# Demo Script — 4 minutes

A timed walkthrough of the core user journey. Password for every account: **`Nirmol@2026`**

**Before you start**
- Backend running on `:8000`, frontend on `:3000`, database seeded (`python -m scripts.seed`)
- Open **two browser windows side by side** — this is what makes the realtime story land
- Zoom the browser to ~110% so the judges can read the numbers

---

## 0:00 — 0:25 · The problem (login screen)

> *"New Dhaka has five actors in its waste chain — the household, the van, the transfer
> station, the truck and the landfill. Every one of them works hard. Every one of them
> works blind. Nobody has the full picture."*

Point at the chain on the left panel: **House → Van → STS → Truck → Landfill**.

> *"Nirmol makes that chain visible end to end. Let me show you a single bag of waste
> travelling through it — live."*

---

## 0:25 — 1:00 · The resident raises a request

**Window A** · sign in as a **Resident** *(any `HOUSE_OWNER`, or register a new account)*

1. Land on **My Bin** — point out the address card and the household's collection history.
2. Click **Request pickup**.
3. Drag the weight slider to ~14 kg, pick **Kitchen / organic**, add a note:
   *"Bags are behind the blue gate."*
4. Submit.

> *"That request is now visible to every driver in her area. She didn't phone anyone."*

The status card appears with a live timeline: **Request sent → Driver assigned → Collected**.

---

## 1:00 — 1:50 · The driver collects

**Window B** · sign in as **Van Driver** `driver1001@nirmol.gov.bd`

1. The new request is **already in the queue** — no refresh.
2. Point at the ordering:

> *"This isn't first-come-first-served. The system solved a capacitated, priority-weighted
> routing problem — and it tells the driver why each stop is where it is."*

Read one reason aloud, e.g. *"Waiting 14 h — breaching the 12-hour service target."*

3. Note the **`n/2` trip counter** and the capacity bar.
4. Click **Start trip** → **Log collection** on the resident's house → enter 13.5 kg → confirm.

**Switch to Window A** — the resident's card has already flipped to **Collected**, and the
notification bell shows *"13.5 kg collected at 9:42 AM"*.

> *"Instant confirmation. No phone call, no page refresh."*

### The hard rule (worth 10 seconds)

Back in Window B, try to log **99999 kg**:

> *"The van cannot exceed its capacity, and it cannot make a third trip today. Those aren't
> warnings — they're database constraints and row-locked service guards. The specification
> said 'no exceptions', so we made them impossible."*

---

## 1:50 — 2:30 · The station reconciles

**Window B** · sign out, sign in as **Station Manager** `sts.utn.s1@nirmol.gov.bd`

1. The **control room**: waiting households, van board, live fill gauge, inbound tonnage.
2. Under *Waiting for your confirmation*, click **Weigh & confirm** on a returned van.
3. Enter a figure **20% below** what the driver declared.

> *"The driver logged 40 kilos. The station scale says 31. Watch."*

4. Confirm. The trip is flagged, an anomaly is raised, and it is routed to the area head —
   with a plain-English explanation and a recommended action.

> *"This is a data-quality signal, not an accusation. But it's now impossible for that
> nine kilos to quietly disappear."*

5. Scroll to the **fill forecast** card:

> *"The system projects when this station fills up, so a truck can be sent before it becomes
> an emergency."*

---

## 2:30 — 3:20 · The landfill dispatches (the centrepiece)

**Window B** · sign in as **Landfill Manager** `landfill.mat@nirmol.gov.bd`

1. **Command centre** — every station in the city ranked by urgency; the fleet board shows
   each truck's load and how much of its 8-hour limit remains.
2. On an open request, click **Choose a truck**.

Let the ranked list render, then walk the judges through it:

> *"The brief asked three questions. Can this truck carry the waste? Does it have enough
> driving hours left? Is it the most fuel-efficient choice?*
>
> *The first two are hard filters — look at the excluded list, it tells you exactly why each
> truck was ruled out. The third is the ranking: litres per tonne hauled, using a
> load-dependent fuel curve, because a heavier truck burns more.*
>
> *And notice — the system ranks and explains. It does not dispatch. The manager decides."*

3. Dispatch the top-ranked truck.
4. Walk the six logged stages: **arrival → loaded → departure**, then **entry → received → exit**.
5. Open **Live Map** — trucks in motion, stations coloured by fill level.

---

## 3:20 — 3:50 · The mayor's view

**Window B** · sign in as **City Administrator** `admin@nirmol.gov.bd`

1. The **daily briefing** at the top — what happened, today's biggest risk, the single most
   valuable action.
2. KPI row: tonnage, average citizen wait, fuel, **unaccounted waste**.
3. Scroll to **Measured impact**:

> *"These aren't projections. We replayed the same month's workload through the legacy
> clipboard policy and through our optimiser — route sequencing removes about a quarter of
> the distance a van drives.*
>
> *And notice what we don't claim. Where there's no honest baseline, we say so. Average
> wait time and unaccounted waste have no 'before' figure because nobody was measuring
> them. Making those numbers exist at all is the point."*

4. Open **Ask the Data**, type: *"Which area collected the most waste last month?"*

> *"Plain English in, a real query against live records out. And critically — the model
> never writes SQL. It picks a metric and a grouping from a fixed vocabulary, and our own
> compiler builds a parameterised query. Prompt injection cannot reach data you're not
> entitled to see."*

Expand **How this was interpreted** to show the full transparency panel.

---

## 3:50 — 4:00 · The close

Open **Custody Audit** and select a chain.

> *"Every hand-off is signed against the one before it. We can replay any bag of waste from
> the doorstep to the landfill and prove the chain is intact — or show you exactly where it
> broke.*
>
> *The people of New Dhaka already did their part. Nirmol makes sure the system finally
> does its part too."*

---

## If a judge asks…

**"Does the AI still work without an internet connection?"**
Yes — deliberately. Every AI feature has a deterministic fallback and the UI badges it
honestly as `Rule-based`. Point at `GET /api/v1/ai/status`. A live demo should never depend
on someone else's rate limit.

**"Is the data real?"**
Every number is computed from rows in PostgreSQL — around 20,000 collections and 45,000
custody events from a seeded 30-day simulation. Nothing on any screen is hard-coded.

**"How does it scale?"**
Stateless async API, 30+ targeted indexes, BRIN on the append-only ledger, materialised
views for aggregates, keyset pagination, and a partition-ready event table. Scaling path is
in `docs/TECHNICAL_WRITEUP.md` §10.

**"What stops a driver under-reporting?"**
Nothing stops them — but nothing hides it either. Every declaration is reconciled against
the station scale, variance beyond tolerance is flagged automatically, the driver's rolling
trust score adjusts, and the whole chain is hash-linked and immutable.

**"What would you build next?"**
IoT bin sensors over MQTT (the forecaster already takes an arbitrary observation stream),
citizen recycling credits, and a public open-data API.
