"""Geospatial helpers: distance, travel time and dead-reckoned positions."""
from __future__ import annotations

import math
from datetime import datetime, time, timezone

EARTH_RADIUS_KM = 6371.0088

# Urban road networks are never straight lines. This detour factor converts
# great-circle distance into a realistic driving distance for dense Dhaka-like
# street grids (calibrated against OSM routing samples).
ROAD_DETOUR_FACTOR = 1.35


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlam = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def road_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Estimated driving distance (great-circle inflated by the detour factor)."""
    return round(haversine_km(lat1, lng1, lat2, lng2) * ROAD_DETOUR_FACTOR, 3)


# ---------------------------------------------------------------------------
# Traffic model — "not just shortest, but fastest considering conditions"
# ---------------------------------------------------------------------------

# Multiplier applied to free-flow travel time, by hour of day (local time).
# Peaks mirror New Dhaka's morning (8-10) and evening (17-20) rush.
_TRAFFIC_BY_HOUR: dict[int, float] = {
    0: 0.75, 1: 0.70, 2: 0.70, 3: 0.70, 4: 0.75, 5: 0.85,
    6: 1.00, 7: 1.25, 8: 1.60, 9: 1.55, 10: 1.30, 11: 1.20,
    12: 1.25, 13: 1.20, 14: 1.15, 15: 1.20, 16: 1.35, 17: 1.65,
    18: 1.70, 19: 1.50, 20: 1.25, 21: 1.05, 22: 0.90, 23: 0.80,
}


def traffic_factor(at: datetime | None = None) -> float:
    at = at or datetime.now(timezone.utc)
    return _TRAFFIC_BY_HOUR.get(at.hour, 1.0)


def travel_time_hours(
    distance_km: float,
    avg_speed_kmph: float,
    *,
    at: datetime | None = None,
    load_ratio: float = 0.0,
) -> float:
    """Congestion- and load-aware travel time.

    A fully loaded vehicle accelerates and climbs slower, costing roughly 12%
    additional time over the same route.
    """
    if avg_speed_kmph <= 0:
        return 0.0
    base = distance_km / avg_speed_kmph
    load_penalty = 1.0 + 0.12 * max(0.0, min(1.0, load_ratio))
    return round(base * traffic_factor(at) * load_penalty, 4)


def interpolate_position(
    start: tuple[float, float],
    end: tuple[float, float],
    progress: float,
) -> tuple[float, float]:
    """Dead-reckoned position for the live map (progress in 0..1)."""
    p = max(0.0, min(1.0, progress))
    return (
        round(start[0] + (end[0] - start[0]) * p, 6),
        round(start[1] + (end[1] - start[1]) * p, 6),
    )


def bearing_deg(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compass bearing, used to rotate the vehicle marker on the map."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return round((math.degrees(math.atan2(y, x)) + 360) % 360, 1)


def distance_matrix(points: list[tuple[float, float]]) -> list[list[float]]:
    n = len(points)
    m = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            d = road_distance_km(*points[i], *points[j])
            m[i][j] = m[j][i] = d
    return m


def is_peak_hour(at: datetime | None = None) -> bool:
    return traffic_factor(at) >= 1.4
