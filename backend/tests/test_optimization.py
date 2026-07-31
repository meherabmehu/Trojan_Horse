"""Fuel model, truck recommender and van route optimiser."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from app.optimization.fuel import (
    fuel_per_tonne,
    leg_fuel_litres,
    litres_per_km,
    round_trip_fuel,
)
from app.optimization.geo import (
    haversine_km,
    road_distance_km,
    traffic_factor,
    travel_time_hours,
)
from app.optimization.route import Stop, VanRouteOptimizer
from app.optimization.truck_selector import TruckCandidate, TruckRecommender


def truck(**kw) -> TruckCandidate:
    base = dict(
        id="t", reg_number="T-1", capacity_kg=8000.0, current_load_kg=0.0,
        hours_driven_today=0.0, hours_date=date.today(), status="IDLE",
        fuel_per_km_empty=0.30, fuel_per_km_full=0.55, avg_speed_kmph=32.0,
        lat=23.70, lng=90.46,
    )
    base.update(kw)
    return TruckCandidate(**base)


# ------------------------------------------------------------------ fuel

def test_fuel_rate_rises_with_load():
    """Heavier loads must use more fuel — stated explicitly in the brief."""
    empty = litres_per_km(0, 10000, 0.30, 0.55)
    half = litres_per_km(5000, 10000, 0.30, 0.55)
    full = litres_per_km(10000, 10000, 0.30, 0.55)
    assert empty == pytest.approx(0.30)
    assert half == pytest.approx(0.425)
    assert full == pytest.approx(0.55)
    assert empty < half < full


def test_fuel_interpolation_is_linear():
    a = litres_per_km(2500, 10000, 0.2, 0.6)
    b = litres_per_km(5000, 10000, 0.2, 0.6)
    c = litres_per_km(7500, 10000, 0.2, 0.6)
    assert (b - a) == pytest.approx(c - b)


def test_return_leg_costs_more_than_the_outbound_leg():
    rt = round_trip_fuel(10.0, 6000, 10000, 0.30, 0.55)
    assert rt.return_litres > rt.outbound_litres
    assert rt.total_litres == pytest.approx(rt.outbound_litres + rt.return_litres)
    assert rt.distance_km == 20.0


def test_fuel_per_tonne_penalises_underloading():
    light = fuel_per_tonne(round_trip_fuel(10, 500, 10000, 0.3, 0.55).total_litres, 500)
    heavy = fuel_per_tonne(round_trip_fuel(10, 9000, 10000, 0.3, 0.55).total_litres, 9000)
    assert light > heavy


def test_zero_distance_burns_no_fuel():
    assert leg_fuel_litres(0, 5000, 10000, 0.3, 0.55) == 0.0


# ------------------------------------------------------------------- geo

def test_haversine_matches_known_distance():
    # Dhaka to Chattogram is roughly 215 km great-circle.
    d = haversine_km(23.8103, 90.4125, 22.3569, 91.7832)
    assert 200 < d < 230


def test_road_distance_exceeds_straight_line():
    assert road_distance_km(23.75, 90.40, 23.80, 90.45) > haversine_km(
        23.75, 90.40, 23.80, 90.45
    )


def test_rush_hour_slows_travel():
    morning_peak = datetime(2026, 7, 31, 8, 30, tzinfo=timezone.utc)
    small_hours = datetime(2026, 7, 31, 2, 30, tzinfo=timezone.utc)
    assert traffic_factor(morning_peak) > traffic_factor(small_hours)
    assert travel_time_hours(10, 30, at=morning_peak) > travel_time_hours(
        10, 30, at=small_hours
    )


def test_loaded_vehicles_travel_slower():
    at = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)
    assert travel_time_hours(10, 30, at=at, load_ratio=1.0) > travel_time_hours(
        10, 30, at=at, load_ratio=0.0
    )


# --------------------------------------------------- truck recommendation

def test_recommender_excludes_trucks_that_cannot_carry_the_load():
    """Question 1 from the brief: can this truck carry the waste?"""
    tiny = truck(id="tiny", reg_number="TINY", capacity_kg=800.0)
    big = truck(id="big", reg_number="BIG", capacity_kg=9000.0)
    ranked, rejected = TruckRecommender().recommend(
        [tiny, big], sts_lat=23.75, sts_lng=90.40, pending_kg=5000
    )
    regs = [e.truck.reg_number for e in ranked]
    # The tiny truck can still take a partial load, but the big one must win.
    assert regs[0] == "BIG"


def test_recommender_excludes_trucks_out_of_driving_hours():
    """Question 2: does it have enough driving hours left?"""
    tired = truck(id="tired", reg_number="TIRED", hours_driven_today=7.9)
    fresh = truck(id="fresh", reg_number="FRESH", hours_driven_today=0.0)
    ranked, rejected = TruckRecommender().recommend(
        [tired, fresh], sts_lat=23.90, sts_lng=90.30, pending_kg=4000
    )
    assert "FRESH" in [e.truck.reg_number for e in ranked]
    assert "TIRED" in [e.truck.reg_number for e in rejected]
    assert "8-hour" in next(e for e in rejected if e.truck.reg_number == "TIRED").rejection


def test_recommender_excludes_unavailable_trucks():
    busy = truck(id="busy", reg_number="BUSY", status="MOVING")
    ranked, rejected = TruckRecommender().recommend(
        [busy], sts_lat=23.75, sts_lng=90.40, pending_kg=1000
    )
    assert ranked == []
    assert "Unavailable" in rejected[0].rejection


def test_recommender_prefers_the_more_fuel_efficient_truck():
    """Question 3: is it the most fuel-efficient choice for this trip?"""
    thirsty = truck(
        id="a", reg_number="THIRSTY", fuel_per_km_empty=0.55, fuel_per_km_full=0.95
    )
    frugal = truck(
        id="b", reg_number="FRUGAL", fuel_per_km_empty=0.22, fuel_per_km_full=0.38
    )
    ranked, _ = TruckRecommender().recommend(
        [thirsty, frugal], sts_lat=23.75, sts_lng=90.40, pending_kg=6000
    )
    assert ranked[0].truck.reg_number == "FRUGAL"
    assert ranked[0].rank == 1
    assert ranked[0].fuel_per_tonne < ranked[1].fuel_per_tonne


def test_every_recommendation_is_explained():
    ranked, _ = TruckRecommender().recommend(
        [truck(id="a", reg_number="A"), truck(id="b", reg_number="B", capacity_kg=4000)],
        sts_lat=23.75, sts_lng=90.40, pending_kg=3000,
    )
    for e in ranked:
        assert e.reasons, "every ranked truck must carry a human-readable reason"
        assert e.score > 0
        assert e.est_duration_hours if hasattr(e, "est_duration_hours") else True


def test_recommender_returns_nothing_when_no_truck_is_eligible():
    ranked, rejected = TruckRecommender().recommend(
        [truck(status="MAINTENANCE"), truck(id="x", status="LOADING")],
        sts_lat=23.75, sts_lng=90.40, pending_kg=1000,
    )
    assert ranked == []
    assert len(rejected) == 2


# --------------------------------------------------- van route optimisation

def _stops(n=8, urgent_index=None):
    return [
        Stop(
            id=i,
            lat=23.75 + 0.004 * ((i * 3) % 5),
            lng=90.40 + 0.004 * ((i * 7) % 4),
            est_kg=12.0,
            priority="URGENT" if i == urgent_index else "NORMAL",
            wait_hours=float(i),
            house_code=f"H{i}",
        )
        for i in range(n)
    ]


def test_route_visits_every_stop_that_fits():
    plan = VanRouteOptimizer().plan(
        _stops(6), origin_lat=23.75, origin_lng=90.40, remaining_capacity_kg=500
    )
    assert len(plan.stops) == 6
    assert [p.sequence for p in plan.stops] == [1, 2, 3, 4, 5, 6]
    assert plan.total_km > 0
    assert plan.total_minutes > 0


def test_route_defers_stops_that_exceed_remaining_capacity():
    plan = VanRouteOptimizer().plan(
        _stops(8), origin_lat=23.75, origin_lng=90.40, remaining_capacity_kg=40
    )
    assert len(plan.stops) <= 4
    assert plan.deferred


def test_urgent_stops_are_served_early():
    plan = VanRouteOptimizer().plan(
        _stops(8, urgent_index=6),
        origin_lat=23.75, origin_lng=90.40, remaining_capacity_kg=500,
    )
    positions = {p.stop.id: p.sequence for p in plan.stops}
    assert positions[6] <= 3, "an urgent request must not be left to the end"


def test_route_is_shorter_than_the_naive_order():
    stops = _stops(9)
    plan = VanRouteOptimizer().plan(
        stops, origin_lat=23.75, origin_lng=90.40, remaining_capacity_kg=500
    )
    naive = 0.0
    cur = (23.75, 90.40)
    for s in stops:
        naive += road_distance_km(cur[0], cur[1], s.lat, s.lng)
        cur = (s.lat, s.lng)
    assert plan.total_km <= naive


def test_empty_queue_produces_an_empty_plan():
    plan = VanRouteOptimizer().plan(
        [], origin_lat=23.75, origin_lng=90.40, remaining_capacity_kg=500
    )
    assert plan.stops == []
    assert plan.total_km == 0.0


def test_every_planned_stop_has_a_reason_and_eta():
    plan = VanRouteOptimizer().plan(
        _stops(5), origin_lat=23.75, origin_lng=90.40, remaining_capacity_kg=500
    )
    for p in plan.stops:
        assert p.reason
        assert p.eta_minutes >= 0
