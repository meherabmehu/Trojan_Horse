"""Role-aware conversational assistant + complaint triage + daily briefing."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.models.enums import ComplaintCategory, Priority, UserRole

# ---------------------------------------------------------------------------
# Citizen / operations assistant
# ---------------------------------------------------------------------------

ROLE_PERSONA: dict[str, str] = {
    UserRole.HOUSE_OWNER: (
        "You are Nirmol's assistant for a resident of New Dhaka. Be warm, brief and "
        "practical. Answer about their own bin, pickup status and how to sort waste. "
        "Never discuss other households or internal operations."
    ),
    UserRole.VAN_DRIVER: (
        "You are Nirmol's assistant for a collection-van driver. Be extremely concise — "
        "they are reading this in a moving vehicle. Focus on their queue, capacity and "
        "remaining trips."
    ),
    UserRole.STS_MANAGER: (
        "You are Nirmol's assistant for a transfer-station manager. Be operational and "
        "decisive. Focus on fill level, inbound vans and when to request a truck."
    ),
    UserRole.LANDFILL_MANAGER: (
        "You are Nirmol's assistant for a landfill manager. Focus on fleet readiness, "
        "driving-hour headroom, fuel efficiency and which station needs a truck first."
    ),
    UserRole.AREA_HEAD: (
        "You are Nirmol's assistant for an area head. Focus on service levels in their "
        "area, flagged trips and citizen complaints."
    ),
    UserRole.ADMIN: (
        "You are Nirmol's assistant for the city administrator. Be analytical and "
        "city-wide. Surface trends, risks and where to intervene."
    ),
}

FAQ: list[tuple[str, str]] = [
    (
        "when will my waste be collected",
        "Open the My Bin page — if you have an active request, the live status card shows "
        "which van claimed it and the estimated arrival. If no van has claimed it yet, "
        "the request is visible to every driver in your area and is ordered by how long "
        "you have waited.",
    ),
    (
        "how do i request a pickup",
        "Tap the green Request Pickup button on your dashboard, enter roughly how many "
        "kilograms you have and the waste type, then submit. Every driver in your area "
        "sees it immediately.",
    ),
    (
        "how do i separate waste",
        "Keep organic kitchen waste in one bag, recyclables (paper, plastic, glass, metal) "
        "in another, and never mix in hazardous items such as batteries, paint or medicines "
        "— report those separately so they are handled safely.",
    ),
    (
        "why is my pickup late",
        "Pickups can be delayed when a van reaches its capacity or its daily two-trip limit. "
        "Your request stays in the queue and rises in priority the longer it waits, so it "
        "will be picked up on the next available run.",
    ),
    (
        "can i cancel a request",
        "Yes — open the active request card and choose Cancel. You can only cancel while it "
        "is still pending; once a driver has claimed it, contact your area office.",
    ),
    (
        "how do i report a problem",
        "Use the Report an Issue button. Describe the problem in your own words — the system "
        "classifies it automatically and routes it to the right officer with a priority.",
    ),
    (
        "how much waste have i produced",
        "Your dashboard shows a chart of your collected weight over the past weeks along "
        "with your household average.",
    ),
    (
        "when should i request a truck",
        "Request a truck once the station passes its dispatch threshold, or earlier if the "
        "forecast card shows it filling within the next two hours.",
    ),
    (
        "which truck should i send",
        "Open the dispatch panel — the system ranks every eligible truck by fuel per tonne, "
        "payload fit, remaining driving hours and distance, and explains each ranking. "
        "You make the final call.",
    ),
    (
        "what is a flagged trip",
        "A trip is flagged when the weight the driver logged differs from the weight the "
        "station scale recorded by more than the tolerance. It is a data-quality signal, "
        "not an accusation — the area head reviews it.",
    ),
]


def _tokenise(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2}


def faq_answer(question: str) -> str | None:
    """TF-less cosine-style overlap retrieval over the FAQ."""
    q = _tokenise(question)
    if not q:
        return None
    best, best_score = None, 0.0
    for key, answer in FAQ:
        k = _tokenise(key)
        if not k:
            continue
        score = len(q & k) / (len(q | k) ** 0.5)
        if score > best_score:
            best, best_score = answer, score
    return best if best_score >= 0.45 else None


@dataclass(slots=True)
class AssistantReply:
    answer: str
    source: str
    suggestions: list[str]


SUGGESTIONS_BY_ROLE: dict[str, list[str]] = {
    UserRole.HOUSE_OWNER: [
        "When will my waste be collected?",
        "How should I separate my waste?",
        "How much waste did my household produce this month?",
    ],
    UserRole.VAN_DRIVER: [
        "How much capacity do I have left?",
        "Which pickup should I do next?",
        "How many trips do I have left today?",
    ],
    UserRole.STS_MANAGER: [
        "When will my station fill up?",
        "Should I request a truck now?",
        "How many vans are inbound?",
    ],
    UserRole.LANDFILL_MANAGER: [
        "Which station needs a truck most urgently?",
        "Which trucks still have driving hours left?",
        "What is our fuel cost per tonne today?",
    ],
    UserRole.AREA_HEAD: [
        "What is the average wait time in my area?",
        "Are there any flagged trips to review?",
        "Which houses have been waiting longest?",
    ],
    UserRole.ADMIN: [
        "Which area collected the most waste last month?",
        "How much waste is unaccounted for?",
        "Show the daily collection trend",
    ],
}


async def answer(question: str, *, role: str, context: dict[str, Any]) -> AssistantReply:
    from app.ai.orchestrator import orchestrator

    canned = faq_answer(question)

    def _fallback() -> str:
        if canned:
            return canned
        summary = _context_summary(role, context)
        return (
            f"{summary} For anything more specific, use the dashboard panels — they update "
            "live. You can also rephrase your question with a bit more detail."
        )

    result = await orchestrator.generate(
        system=(
            ROLE_PERSONA.get(role, ROLE_PERSONA[UserRole.HOUSE_OWNER])
            + " Answer in at most three sentences. Use only the live context provided; if "
            "the context does not contain the answer, say what the user should open instead. "
            "Never invent numbers."
        ),
        prompt=f"Live context: {context}\n\nQuestion: {question}",
        fallback=_fallback,
        temperature=0.4,
    )
    return AssistantReply(
        answer=result.content,
        source=result.source,
        suggestions=SUGGESTIONS_BY_ROLE.get(role, [])[:3],
    )


def _context_summary(role: str, ctx: dict[str, Any]) -> str:
    if role == UserRole.HOUSE_OWNER:
        if ctx.get("active_request"):
            return f"You have an active pickup request ({ctx['active_request']})."
        return "You have no active pickup request right now."
    if role == UserRole.VAN_DRIVER:
        return (
            f"Your van is carrying {ctx.get('van_load_kg', 0)} kg with "
            f"{ctx.get('remaining_capacity_kg', 0)} kg of space and "
            f"{ctx.get('trips_remaining', 0)} trip(s) left today."
        )
    if role == UserRole.STS_MANAGER:
        return f"Your station is {ctx.get('fill_pct', 0)}% full."
    if role == UserRole.LANDFILL_MANAGER:
        return (
            f"{ctx.get('idle_trucks', 0)} truck(s) are idle and "
            f"{ctx.get('open_requests', 0)} station request(s) are open."
        )
    return "Here is the current picture from your dashboard."


# ---------------------------------------------------------------------------
# Complaint triage
# ---------------------------------------------------------------------------

_TRIAGE_RULES: list[tuple[str, ComplaintCategory, Priority]] = [
    (r"\b(hazard\w*|chemical\w*|medical|syringe\w*|batter(y|ies)|toxic|fire|burning)",
     ComplaintCategory.OTHER, Priority.URGENT),
    (r"\b(drain\w*|sewer\w*|clog\w*|block(ed|age)|water.?logg\w*|flood\w*)",
     ComplaintCategory.CLOGGED_DRAIN, Priority.HIGH),
    (r"\b(overflow\w*|spill\w*|scatter\w*|pile[ds]?\b|heap\w*|bin is full|dustbin full)",
     ComplaintCategory.OVERFLOWING_BIN, Priority.HIGH),
    (r"\b(not collect\w*|miss(ed|ing)|didn.?t come|no van|never came|skipp?\w*|"
     r"waiting for (days|a week))",
     ComplaintCategory.MISSED_PICKUP, Priority.HIGH),
    (r"\b(smell\w*|odour\w*|odor\w*|stink\w*|stench)", ComplaintCategory.ODOUR, Priority.NORMAL),
    (r"\b(rude\w*|behaviour|behavior|driver|staff|worker|impolite|shout\w*)",
     ComplaintCategory.STAFF_BEHAVIOUR, Priority.NORMAL),
]


@dataclass(slots=True)
class Triage:
    category: ComplaintCategory
    priority: Priority
    summary: str
    confidence: float
    source: str


def heuristic_triage(body: str) -> Triage:
    text = body.lower()
    for pattern, category, priority in _TRIAGE_RULES:
        if re.search(pattern, text):
            if re.search(r"\b(week|days|repeated|again|third time|many times)\b", text):
                priority = Priority.URGENT if priority == Priority.HIGH else Priority.HIGH
            return Triage(
                category=category,
                priority=priority,
                summary=_shorten(body),
                confidence=0.62,
                source="fallback",
            )
    return Triage(
        category=ComplaintCategory.OTHER,
        priority=Priority.NORMAL,
        summary=_shorten(body),
        confidence=0.4,
        source="fallback",
    )


def _shorten(body: str, limit: int = 140) -> str:
    clean = " ".join(body.split())
    return clean if len(clean) <= limit else clean[: limit - 1].rsplit(" ", 1)[0] + "…"


async def triage_complaint(body: str) -> Triage:
    from app.ai.orchestrator import cache_key, orchestrator

    baseline = heuristic_triage(body)

    result = await orchestrator.generate(
        system=(
            "You triage citizen waste-management complaints. Reply with strict JSON:\n"
            '{"category": one of ["MISSED_PICKUP","OVERFLOWING_BIN","CLOGGED_DRAIN",'
            '"ODOUR","STAFF_BEHAVIOUR","OTHER"], '
            '"priority": one of ["LOW","NORMAL","HIGH","URGENT"], '
            '"summary": one neutral sentence under 140 characters, '
            '"confidence": number 0-1}\n'
            "Escalate to URGENT only for health or safety risks."
        ),
        prompt=f"Complaint: {body}",
        fallback=lambda: "",
        json_mode=True,
        temperature=0.1,
        cache=cache_key("triage", body.lower().strip()[:200]),
    )

    if result.source != "fallback" and result.data:
        d = result.data
        try:
            return Triage(
                category=ComplaintCategory(str(d.get("category", baseline.category))),
                priority=Priority(str(d.get("priority", baseline.priority))),
                summary=_shorten(str(d.get("summary") or baseline.summary)),
                confidence=float(d.get("confidence", 0.85)),
                source=result.source,
            )
        except (ValueError, TypeError):
            return baseline
    return baseline


# ---------------------------------------------------------------------------
# Daily operations briefing
# ---------------------------------------------------------------------------

async def daily_briefing(stats: dict[str, Any], scope: str = "the city") -> tuple[str, str]:
    from app.ai.orchestrator import cache_key, orchestrator

    def _fallback() -> str:
        return (
            f"Yesterday across {scope}: {stats.get('total_kg', 0):,.0f} kg collected over "
            f"{stats.get('collections', 0)} pickups, average wait "
            f"{stats.get('avg_wait_hours', 0):.1f} h. "
            f"{stats.get('open_anomalies', 0)} anomalies remain open and "
            f"{stats.get('pending_requests', 0)} requests are pending. "
            f"{stats.get('stations_near_full', 0)} station(s) are above their dispatch "
            "threshold and should be watched today."
        )

    result = await orchestrator.generate(
        system=(
            "You write a three-sentence morning operations briefing for a city waste "
            "department. Sentence 1: what happened. Sentence 2: the biggest risk today. "
            "Sentence 3: the single most valuable action. Use the numbers given. No lists."
        ),
        prompt=f"Scope: {scope}\nMetrics: {stats}",
        fallback=_fallback,
        temperature=0.35,
        cache=cache_key("briefing", scope, str(sorted(stats.items()))[:300]),
    )
    return result.content, result.source
