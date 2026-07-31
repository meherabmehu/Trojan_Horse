"""Load-dependent fuel model.

The problem statement is explicit: *"Fuel efficiency changes with load —
heavier loads use more fuel."*  We model consumption as a linear interpolation
between the vehicle's empty and fully-laden rates, which matches published
heavy-goods-vehicle consumption curves closely over normal payload ranges.

    litres_per_km(load) = empty + (full - empty) * (load / capacity)
"""
from __future__ import annotations

from dataclasses import dataclass

# Diesel price in BDT per litre — configurable per deployment.
FUEL_PRICE_BDT_PER_LITRE = 109.0


def litres_per_km(load_kg: float, capacity_kg: float, empty_rate: float, full_rate: float) -> float:
    if capacity_kg <= 0:
        return empty_rate
    ratio = max(0.0, min(1.0, load_kg / capacity_kg))
    return empty_rate + (full_rate - empty_rate) * ratio


def leg_fuel_litres(
    distance_km: float,
    load_kg: float,
    capacity_kg: float,
    empty_rate: float,
    full_rate: float,
) -> float:
    """Fuel for a single leg driven at a constant load."""
    return round(distance_km * litres_per_km(load_kg, capacity_kg, empty_rate, full_rate), 4)


@dataclass(slots=True)
class RoundTrip:
    """Fuel accounting for a full landfill -> STS -> landfill haul."""

    distance_km: float
    outbound_litres: float
    return_litres: float

    @property
    def total_litres(self) -> float:
        return round(self.outbound_litres + self.return_litres, 4)

    @property
    def total_cost_bdt(self) -> float:
        return round(self.total_litres * FUEL_PRICE_BDT_PER_LITRE, 2)


def round_trip_fuel(
    one_way_km: float,
    payload_kg: float,
    capacity_kg: float,
    empty_rate: float,
    full_rate: float,
    *,
    start_load_kg: float = 0.0,
) -> RoundTrip:
    """Outbound leg runs (near) empty, the return leg carries the payload."""
    outbound = leg_fuel_litres(one_way_km, start_load_kg, capacity_kg, empty_rate, full_rate)
    back = leg_fuel_litres(
        one_way_km, start_load_kg + payload_kg, capacity_kg, empty_rate, full_rate
    )
    return RoundTrip(distance_km=round(one_way_km * 2, 3), outbound_litres=outbound, return_litres=back)


def fuel_per_tonne(total_litres: float, payload_kg: float) -> float:
    """The efficiency metric the recommender actually optimises."""
    tonnes = payload_kg / 1000.0
    if tonnes <= 0:
        return float("inf")
    return round(total_litres / tonnes, 4)


def cost_bdt(litres: float) -> float:
    return round(litres * FUEL_PRICE_BDT_PER_LITRE, 2)
