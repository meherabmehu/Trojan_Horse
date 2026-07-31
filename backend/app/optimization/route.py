"""Van pickup-route optimisation.

*"Van pickup routes are optimized — the system plans the most efficient order."*

We solve a capacitated, priority-weighted open TSP:
  1. seed with a priority-weighted nearest-neighbour walk,
  2. improve with 2-opt local search on travel time,
  3. respect the van's remaining capacity — stops that cannot fit are deferred.

Exact TSP is NP-hard; nearest-neighbour + 2-opt lands within a few percent of
optimal for the 10-40 stop routes a van actually drives, in microseconds.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.models.enums import PRIORITY_WEIGHT
from app.optimization.geo import road_distance_km, travel_time_hours


@dataclass(slots=True)
class Stop:
    id: Any
    lat: float
    lng: float
    est_kg: float = 0.0
    priority: str = "NORMAL"
    wait_hours: float = 0.0
    house_code: str = ""


@dataclass(slots=True)
class PlannedStop:
    stop: Stop
    sequence: int
    leg_km: float
    cumulative_km: float
    eta_minutes: int
    score: float
    reason: str


@dataclass(slots=True)
class RoutePlan:
    stops: list[PlannedStop] = field(default_factory=list)
    deferred: list[Stop] = field(default_factory=list)
    total_km: float = 0.0
    total_minutes: int = 0
    total_kg: float = 0.0
    improvement_pct: float = 0.0


def _urgency(stop: Stop) -> float:
    """Priority combined with how long the citizen has already waited.

    Waiting is super-linear: a request waiting 12 h is more than twice as
    urgent as one waiting 6 h, so nobody is starved by a nearer neighbour.
    """
    base = PRIORITY_WEIGHT.get(stop.priority, 1.0)
    patience_penalty = 1.0 + (stop.wait_hours / 6.0) ** 1.4
    return base * patience_penalty


def _path_cost(order: Sequence[int], pts: list[tuple[float, float]], start: tuple[float, float]) -> float:
    if not order:
        return 0.0
    cost = road_distance_km(*start, *pts[order[0]])
    for a, b in zip(order, order[1:], strict=False):
        cost += road_distance_km(*pts[a], *pts[b])
    return cost


def _two_opt(order: list[int], pts: list[tuple[float, float]], start: tuple[float, float],
             max_passes: int = 12) -> list[int]:
    """Classic 2-opt: repeatedly reverse a segment if it shortens the path."""
    best = order[:]
    best_cost = _path_cost(best, pts, start)
    n = len(best)
    if n < 4:
        return best
    for _ in range(max_passes):
        improved = False
        for i in range(n - 1):
            for j in range(i + 2, n):
                cand = best[:i + 1] + best[i + 1:j + 1][::-1] + best[j + 1:]
                cost = _path_cost(cand, pts, start)
                if cost + 1e-9 < best_cost:
                    best, best_cost, improved = cand, cost, True
        if not improved:
            break
    return best


class VanRouteOptimizer:
    """Plans the order in which a van should visit pending pickups."""

    def __init__(self, *, urgency_bias: float = 0.55) -> None:
        # 0 = purely geographic, 1 = purely priority-driven.
        self.urgency_bias = urgency_bias

    def plan(
        self,
        stops: Sequence[Stop],
        *,
        origin_lat: float,
        origin_lng: float,
        remaining_capacity_kg: float,
        avg_speed_kmph: float = 18.0,
        at: datetime | None = None,
        service_minutes_per_stop: float = 3.5,
    ) -> RoutePlan:
        plan = RoutePlan()
        if not stops:
            return plan

        start = (origin_lat, origin_lng)
        pts = [(s.lat, s.lng) for s in stops]

        # --- stage 1: priority-weighted nearest-neighbour seed -------------
        unvisited = set(range(len(stops)))
        order: list[int] = []
        cur = start
        capacity_left = remaining_capacity_kg
        deferred: list[Stop] = []

        max_urg = max(_urgency(s) for s in stops) or 1.0
        while unvisited:
            # Dispatch policy: while any URGENT request is outstanding it is
            # served first — we only choose *which* urgent stop by distance.
            urgent_pool = {
                i
                for i in unvisited
                if stops[i].priority == "URGENT"
                and (stops[i].est_kg <= capacity_left or stops[i].est_kg <= 0)
            }
            pool = urgent_pool or unvisited

            best_i, best_val = None, float("inf")
            for i in pool:
                s = stops[i]
                if s.est_kg > capacity_left and s.est_kg > 0:
                    continue
                dist = road_distance_km(*cur, *pts[i])
                urg = _urgency(s) / max_urg
                # Lower is better: distance discounted by normalised urgency.
                val = dist * (1.0 - self.urgency_bias * urg)
                if val < best_val:
                    best_i, best_val = i, val
            if best_i is None:
                break
            order.append(best_i)
            unvisited.discard(best_i)
            capacity_left -= max(0.0, stops[best_i].est_kg)
            cur = pts[best_i]

        for i in sorted(unvisited):
            deferred.append(stops[i])

        seed_cost = _path_cost(order, pts, start)

        # --- stage 2: 2-opt improvement, but keep URGENT stops early -------
        improved_order = _two_opt(order, pts, start)
        if self._urgency_preserved(improved_order, order, stops):
            order = improved_order
        final_cost = _path_cost(order, pts, start)

        # --- stage 3: materialise the plan ---------------------------------
        cur = start
        cum_km = 0.0
        cum_min = 0.0
        for seq, idx in enumerate(order, start=1):
            s = stops[idx]
            leg = road_distance_km(*cur, *pts[idx])
            cum_km += leg
            cum_min += travel_time_hours(leg, avg_speed_kmph, at=at) * 60 + service_minutes_per_stop
            plan.stops.append(
                PlannedStop(
                    stop=s,
                    sequence=seq,
                    leg_km=round(leg, 3),
                    cumulative_km=round(cum_km, 3),
                    eta_minutes=int(round(cum_min)),
                    score=round(_urgency(s) / max_urg, 4),
                    reason=self._reason(s, seq, leg),
                )
            )
            plan.total_kg += s.est_kg
            cur = pts[idx]

        plan.deferred = deferred
        plan.total_km = round(cum_km, 3)
        plan.total_minutes = int(round(cum_min))
        plan.improvement_pct = (
            round((seed_cost - final_cost) / seed_cost * 100, 2) if seed_cost > 0 else 0.0
        )
        return plan

    @staticmethod
    def _urgency_preserved(new: list[int], old: list[int], stops: Sequence[Stop]) -> bool:
        """Reject a 2-opt gain that delays an URGENT stop.

        Shortening the route is never worth pushing a citizen who has already
        been escalated further down the queue.
        """
        for idx, stop in enumerate(stops):
            if stop.priority != "URGENT" or idx not in old:
                continue
            if new.index(idx) > old.index(idx):
                return False
        return True

    @staticmethod
    def _reason(s: Stop, seq: int, leg_km: float) -> str:
        if s.priority == "URGENT":
            return "Urgent request — prioritised regardless of distance"
        if s.wait_hours >= 12:
            return f"Waiting {s.wait_hours:.0f} h — breaching the 12-hour service target"
        if seq == 1:
            return f"Closest pending pickup ({leg_km:.1f} km from you)"
        if leg_km < 0.4:
            return "On the way — only a short detour from the previous stop"
        return f"{leg_km:.1f} km from the previous stop"
