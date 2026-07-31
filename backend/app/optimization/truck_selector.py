"""Truck recommendation engine.

The problem statement asks the system to look at all eligible trucks and
suggest the best one, considering three questions:

    1. Can this truck carry the waste?          -> hard feasibility filter
    2. Does it have enough driving hours left?  -> hard feasibility filter
    3. Is it the most fuel-efficient choice?    -> ranking objective

The engine is deliberately *advisory*: it produces a ranked, explained
shortlist. The landfill manager always makes the final decision.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.optimization.fuel import cost_bdt, fuel_per_tonne, round_trip_fuel
from app.optimization.geo import road_distance_km, travel_time_hours

# Fixed overhead per haul: manoeuvring, loading at the STS, weighing and
# unloading at the landfill. Measured from the seeded operational history.
LOADING_OVERHEAD_HOURS = 0.45

# Multi-criteria weights. Fuel dominates (it is the stated objective), but a
# good dispatcher also avoids sending a nearly-out-of-hours truck and prefers
# filling a truck well rather than sending a 20-tonne lorry for 500 kg.
W_FUEL = 0.50
W_UTILISATION = 0.22
W_HOURS_HEADROOM = 0.16
W_PROXIMITY = 0.12


@dataclass(slots=True)
class TruckCandidate:
    """Normalised view of a truck, decoupled from the ORM for easy testing."""

    id: Any
    reg_number: str
    capacity_kg: float
    current_load_kg: float
    hours_driven_today: float
    hours_date: date | None
    status: str
    fuel_per_km_empty: float
    fuel_per_km_full: float
    avg_speed_kmph: float
    lat: float
    lng: float

    def hours_remaining(self, today: date, max_hours: float = 8.0) -> float:
        used = self.hours_driven_today if self.hours_date == today else 0.0
        return max(0.0, max_hours - used)

    @property
    def free_capacity_kg(self) -> float:
        return max(0.0, self.capacity_kg - self.current_load_kg)


@dataclass(slots=True)
class Evaluation:
    truck: TruckCandidate
    feasible: bool
    payload_kg: float = 0.0
    distance_km: float = 0.0
    duration_hours: float = 0.0
    fuel_litres: float = 0.0
    fuel_cost_bdt: float = 0.0
    fuel_per_tonne: float = 0.0
    utilisation_pct: float = 0.0
    hours_remaining: float = 0.0
    score: float = 0.0
    rank: int = 0
    reasons: list[str] = field(default_factory=list)
    rejection: str | None = None


class TruckRecommender:
    def __init__(self, max_hours_per_day: float = 8.0) -> None:
        self.max_hours = max_hours_per_day

    # -- stage 1: hard constraints -----------------------------------------
    def _evaluate(
        self,
        truck: TruckCandidate,
        *,
        sts_lat: float,
        sts_lng: float,
        pending_kg: float,
        today: date,
        at: datetime | None,
    ) -> Evaluation:
        ev = Evaluation(truck=truck, feasible=False)

        one_way = road_distance_km(truck.lat, truck.lng, sts_lat, sts_lng)
        ev.distance_km = round(one_way * 2, 3)
        ev.hours_remaining = truck.hours_remaining(today, self.max_hours)

        # Q1 — can this truck carry the waste?
        payload = min(pending_kg, truck.free_capacity_kg)
        ev.payload_kg = round(payload, 2)
        if truck.status not in ("IDLE",):
            ev.rejection = f"Unavailable — currently {truck.status.replace('_', ' ').lower()}"
            return ev
        if truck.free_capacity_kg <= 0:
            ev.rejection = "No free payload capacity"
            return ev
        if payload <= 0:
            ev.rejection = "Nothing to carry"
            return ev

        # Q2 — does it have enough driving hours left?
        drive_out = travel_time_hours(one_way, truck.avg_speed_kmph, at=at, load_ratio=0.0)
        drive_back = travel_time_hours(
            one_way,
            truck.avg_speed_kmph,
            at=at,
            load_ratio=payload / truck.capacity_kg if truck.capacity_kg else 0,
        )
        ev.duration_hours = round(drive_out + drive_back + LOADING_OVERHEAD_HOURS, 3)
        if ev.duration_hours > ev.hours_remaining:
            ev.rejection = (
                f"Needs {ev.duration_hours:.1f} h but only {ev.hours_remaining:.1f} h "
                f"remain of the 8-hour daily limit"
            )
            return ev

        # Q3 — fuel efficiency for this specific trip.
        rt = round_trip_fuel(
            one_way,
            payload,
            truck.capacity_kg,
            truck.fuel_per_km_empty,
            truck.fuel_per_km_full,
            start_load_kg=truck.current_load_kg,
        )
        ev.fuel_litres = rt.total_litres
        ev.fuel_cost_bdt = cost_bdt(rt.total_litres)
        ev.fuel_per_tonne = fuel_per_tonne(rt.total_litres, payload)
        ev.utilisation_pct = round(
            (truck.current_load_kg + payload) / truck.capacity_kg * 100, 2
        )
        ev.feasible = True
        return ev

    # -- stage 2: normalised multi-criteria scoring -------------------------
    @staticmethod
    def _normalise(values: list[float], *, lower_is_better: bool) -> list[float]:
        if not values:
            return []
        lo, hi = min(values), max(values)
        if hi - lo < 1e-9:
            return [1.0] * len(values)
        if lower_is_better:
            return [(hi - v) / (hi - lo) for v in values]
        return [(v - lo) / (hi - lo) for v in values]

    def recommend(
        self,
        trucks: Iterable[TruckCandidate],
        *,
        sts_lat: float,
        sts_lng: float,
        pending_kg: float,
        today: date | None = None,
        at: datetime | None = None,
        top_n: int = 5,
    ) -> tuple[list[Evaluation], list[Evaluation]]:
        """Returns (ranked_feasible, rejected)."""
        today = today or date.today()
        evaluations = [
            self._evaluate(
                t, sts_lat=sts_lat, sts_lng=sts_lng, pending_kg=pending_kg, today=today, at=at
            )
            for t in trucks
        ]
        feasible = [e for e in evaluations if e.feasible]
        rejected = [e for e in evaluations if not e.feasible]
        if not feasible:
            return [], rejected

        n_fuel = self._normalise([e.fuel_per_tonne for e in feasible], lower_is_better=True)
        n_util = self._normalise([e.utilisation_pct for e in feasible], lower_is_better=False)
        n_hours = self._normalise(
            [e.hours_remaining - e.duration_hours for e in feasible], lower_is_better=False
        )
        n_prox = self._normalise([e.distance_km for e in feasible], lower_is_better=True)

        for i, e in enumerate(feasible):
            e.score = round(
                W_FUEL * n_fuel[i]
                + W_UTILISATION * n_util[i]
                + W_HOURS_HEADROOM * n_hours[i]
                + W_PROXIMITY * n_prox[i],
                4,
            )
            e.reasons = self._explain(e, n_fuel[i], n_util[i], n_prox[i])

        feasible.sort(key=lambda e: (-e.score, e.fuel_per_tonne))
        for i, e in enumerate(feasible, start=1):
            e.rank = i
        return feasible[:top_n], rejected

    @staticmethod
    def _explain(e: Evaluation, n_fuel: float, n_util: float, n_prox: float) -> list[str]:
        r: list[str] = []
        if n_fuel >= 0.85:
            r.append(f"Most fuel-efficient: {e.fuel_per_tonne:.2f} L per tonne hauled")
        elif n_fuel >= 0.5:
            r.append(f"Good fuel economy at {e.fuel_per_tonne:.2f} L/tonne")
        else:
            r.append(f"Higher fuel burn: {e.fuel_per_tonne:.2f} L/tonne")

        if n_util >= 0.8:
            r.append(f"Excellent payload match — leaves at {e.utilisation_pct:.0f}% full")
        elif e.utilisation_pct < 45:
            r.append(f"Under-used: only {e.utilisation_pct:.0f}% of capacity")

        if n_prox >= 0.8:
            r.append(f"Closest available truck ({e.distance_km / 2:.1f} km away)")

        headroom = e.hours_remaining - e.duration_hours
        if headroom < 1.0:
            r.append(f"Tight on hours — only {headroom:.1f} h spare after this trip")
        else:
            r.append(f"{e.hours_remaining:.1f} h of driving time available")
        return r
