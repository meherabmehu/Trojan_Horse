"""Natural-language analytics — "Ask the data".

SECURITY NOTE
-------------
The language model **never** writes SQL that we execute. It emits a
restricted *intent* JSON drawn from a fixed vocabulary; our own compiler turns
that intent into a parameterised SQLAlchemy query. This makes prompt-injection
driven data exfiltration structurally impossible: an attacker can at worst
select a different metric that they are already authorised to see.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

Metric = Literal[
    "total_waste_kg",
    "collection_count",
    "avg_wait_hours",
    "missed_pickups",
    "fuel_litres",
    "fuel_cost_bdt",
    "truck_utilisation_pct",
    "sts_overflow_events",
    "anomaly_count",
    "active_vans",
    "trips_completed",
    "leakage_kg",
]

Dimension = Literal["area", "sts", "van", "truck", "day", "hour", "waste_category", "none"]

METRIC_LABELS: dict[str, str] = {
    "total_waste_kg": "Total waste collected (kg)",
    "collection_count": "Number of collections",
    "avg_wait_hours": "Average citizen wait (hours)",
    "missed_pickups": "Missed pickups",
    "fuel_litres": "Fuel consumed (litres)",
    "fuel_cost_bdt": "Fuel cost (BDT)",
    "truck_utilisation_pct": "Truck utilisation (%)",
    "sts_overflow_events": "STS overflow events",
    "anomaly_count": "Anomalies detected",
    "active_vans": "Active vans",
    "trips_completed": "Trips completed",
    "leakage_kg": "Unaccounted waste (kg)",
}

DIMENSION_LABELS: dict[str, str] = {
    "area": "Area",
    "sts": "Transfer station",
    "van": "Van",
    "truck": "Truck",
    "day": "Day",
    "hour": "Hour of day",
    "waste_category": "Waste category",
    "none": "Total",
}


@dataclass(slots=True)
class QueryIntent:
    metric: str = "total_waste_kg"
    dimension: str = "none"
    days: int = 30
    limit: int = 10
    order: str = "desc"
    chart: str = "bar"
    title: str = ""
    filters: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.5
    source: str = "fallback"

    def sanitised(self) -> "QueryIntent":
        if self.metric not in METRIC_LABELS:
            self.metric = "total_waste_kg"
        if self.dimension not in DIMENSION_LABELS:
            self.dimension = "none"
        self.days = max(1, min(365, int(self.days or 30)))
        self.limit = max(1, min(50, int(self.limit or 10)))
        self.order = "asc" if str(self.order).lower() == "asc" else "desc"
        if self.chart not in ("bar", "line", "pie", "number", "table"):
            self.chart = "bar"
        if self.dimension in ("day", "hour") and self.chart == "bar":
            self.chart = "line"
        if self.dimension == "none" and self.chart in ("bar", "line"):
            self.chart = "number"
        if not self.title:
            d = DIMENSION_LABELS[self.dimension]
            self.title = (
                f"{METRIC_LABELS[self.metric]} — last {self.days} days"
                if self.dimension == "none"
                else f"{METRIC_LABELS[self.metric]} by {d.lower()} — last {self.days} days"
            )
        return self


# ---------------------------------------------------------------------------
# Deterministic fallback parser — covers the questions people actually ask.
# ---------------------------------------------------------------------------

_METRIC_PATTERNS: list[tuple[str, str]] = [
    (r"\b(leak|unaccounted|missing|lost)\b", "leakage_kg"),
    (r"\b(wait|waiting|delay|response time)\b", "avg_wait_hours"),
    (r"\b(missed|skipped|not collected|no.?show)\b", "missed_pickups"),
    (r"\b(fuel cost|cost of fuel|spend|expense|bdt|taka)\b", "fuel_cost_bdt"),
    (r"\b(fuel|diesel|litre|liter|consumption)\b", "fuel_litres"),
    (r"\b(utilis|utiliz|efficiency of truck|truck usage)\b", "truck_utilisation_pct"),
    (r"\b(overflow\w*|filled up|capacity breach)\b", "sts_overflow_events"),
    (r"\b(anomal|flag|suspicious|variance|irregular)\b", "anomaly_count"),
    (r"\b(trip|haul|run)\b", "trips_completed"),
    (r"\b(active van|vans out|how many vans)\b", "active_vans"),
    (r"\b(how many collection\w*|number of collection\w*|pickup count|"
     r"collections? by|collections? per|collections? grouped)\b", "collection_count"),
    (r"\b(waste|tonnage|kg|collected|volume|garbage|rubbish)\b", "total_waste_kg"),
]

_DIMENSION_PATTERNS: list[tuple[str, str]] = [
    (r"\bper area|by area|each area|which area|area.?wise|ward\b", "area"),
    (r"\bper sts|by sts|each sts|which sts|station|transfer station\b", "sts"),
    (r"\bper van|by van|each van|which van\b", "van"),
    (r"\bper truck|by truck|each truck|which truck\b", "truck"),
    (r"\bper day|daily|by day|day.?wise|over time|trend|last \d+ days\b", "day"),
    (r"\bper hour|hourly|by hour|time of day|peak hour|hour of the day|"
     r"busiest hour|which hour\b", "hour"),
    (r"\bcategor(y|ies)|organic|recycl\w*|hazard\w*|type of waste|waste type\b",
     "waste_category"),
]


def heuristic_intent(question: str) -> QueryIntent:
    q = question.lower()
    intent = QueryIntent()

    for pattern, metric in _METRIC_PATTERNS:
        if re.search(pattern, q):
            intent.metric = metric
            break

    for pattern, dim in _DIMENSION_PATTERNS:
        if re.search(pattern, q):
            intent.dimension = dim
            break

    # Time window
    if m := re.search(r"last\s+(\d+)\s*(day|week|month)", q):
        n = int(m.group(1))
        unit = m.group(2)
        intent.days = n * (7 if unit == "week" else 30 if unit == "month" else 1)
    elif re.search(r"\btoday\b", q):
        intent.days = 1
    elif re.search(r"\byesterday\b", q):
        intent.days = 2
    elif re.search(r"\bthis week|past week|last week\b", q):
        intent.days = 7
    elif re.search(r"\bthis month|last month|past month\b", q):
        intent.days = 30
    elif re.search(r"\bthis year|last year\b", q):
        intent.days = 365

    if re.search(r"\b(least|lowest|worst performing|smallest|fewest)\b", q):
        intent.order = "asc"
    if m := re.search(r"\btop\s+(\d+)\b", q):
        intent.limit = int(m.group(1))

    if re.search(r"\btrend|over time|chart the|graph\b", q):
        intent.chart = "line"
    elif re.search(r"\bshare|proportion|breakdown|split\b", q):
        intent.chart = "pie"

    intent.confidence = 0.55
    return intent.sanitised()


async def parse_question(question: str) -> QueryIntent:
    """LLM-first, heuristic-fallback intent extraction."""
    from app.ai.orchestrator import cache_key, orchestrator

    heuristic = heuristic_intent(question)

    result = await orchestrator.generate(
        system=(
            "You convert a municipal waste-management question into a strict JSON query "
            "intent. Reply with JSON only, using exactly these keys:\n"
            '{"metric": one of ' + str(list(METRIC_LABELS)) + ",\n"
            ' "dimension": one of ' + str(list(DIMENSION_LABELS)) + ",\n"
            ' "days": integer 1-365, "limit": integer 1-50, "order": "asc"|"desc",\n'
            ' "chart": "bar"|"line"|"pie"|"number"|"table", "title": short human title}\n'
            "Never invent keys. Never output SQL. Never output prose."
        ),
        prompt=f"Question: {question}",
        fallback=lambda: "",
        json_mode=True,
        temperature=0.0,
        cache=cache_key("intent", question.lower().strip()),
    )

    if result.source != "fallback" and result.data:
        d = result.data
        try:
            return QueryIntent(
                metric=str(d.get("metric", heuristic.metric)),
                dimension=str(d.get("dimension", heuristic.dimension)),
                days=int(d.get("days", heuristic.days)),
                limit=int(d.get("limit", heuristic.limit)),
                order=str(d.get("order", heuristic.order)),
                chart=str(d.get("chart", heuristic.chart)),
                title=str(d.get("title", "")),
                confidence=0.9,
                source=result.source,
            ).sanitised()
        except (TypeError, ValueError):
            return heuristic
    return heuristic


async def narrate_result(question: str, intent: QueryIntent, rows: list[dict]) -> tuple[str, str]:
    """Turn the query result into a one-paragraph answer."""
    from app.ai.orchestrator import cache_key, orchestrator

    def _fallback() -> str:
        if not rows:
            return (
                f"No records matched that question over the last {intent.days} days. "
                "Try widening the time window."
            )
        label = METRIC_LABELS[intent.metric]
        if intent.dimension == "none":
            v = rows[0].get("value", 0)
            return f"{label} over the last {intent.days} days: {_fmt(v)}."
        top = rows[0]
        total = sum(float(r.get("value") or 0) for r in rows)
        share = (float(top.get("value") or 0) / total * 100) if total else 0
        return (
            f"Across {len(rows)} {DIMENSION_LABELS[intent.dimension].lower()}s in the last "
            f"{intent.days} days, {top.get('label')} leads with {_fmt(top.get('value'))} "
            f"({share:.0f}% of the {_fmt(total)} total)."
        )

    preview = rows[:12]
    result = await orchestrator.generate(
        system=(
            "You are a city data analyst. In 2-3 sentences, answer the question using only "
            "the rows provided. Quote the key numbers. If a pattern or outlier stands out, "
            "say so. No bullet points, no markdown, no preamble."
        ),
        prompt=(
            f"Question: {question}\n"
            f"Metric: {METRIC_LABELS[intent.metric]}\n"
            f"Grouped by: {DIMENSION_LABELS[intent.dimension]}\n"
            f"Window: last {intent.days} days\n"
            f"Rows: {preview}"
        ),
        fallback=_fallback,
        temperature=0.3,
        cache=cache_key("narrate", question.lower().strip(), len(rows), str(preview[:3])),
    )
    return result.content, result.source


def _fmt(v: Any) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if f >= 1_000_000:
        return f"{f / 1_000_000:.2f}M"
    if f >= 1000:
        return f"{f:,.0f}"
    return f"{f:,.1f}".rstrip("0").rstrip(".")


SUGGESTED_QUESTIONS = [
    "Which area collected the most waste last month?",
    "What is the average citizen wait time this week?",
    "Show the daily waste trend for the last 30 days",
    "Which STS overflowed most often?",
    "How much fuel did we burn per truck last month?",
    "Which van has the most flagged trips?",
    "How many pickups were missed in the last 7 days?",
    "What is our unaccounted waste over the past month?",
    "Show collections by waste category",
    "Which hour of the day is busiest for collections?",
]
