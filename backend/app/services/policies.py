"""Hard operational policies from the problem statement.

These are the rules that must never be violated, whatever the UI does:

  * a van may never exceed its capacity
  * a van may make at most TWO trips per day — "no exceptions"
  * a truck may never exceed its payload
  * a truck may never drive more than EIGHT hours in a day
  * an STS may never be loaded beyond capacity

Each guard is applied inside the same transaction as the mutation, on a
row locked with SELECT … FOR UPDATE, so concurrent requests cannot race past
the limit. The database CHECK constraints are the final backstop.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.config import settings
from app.core.errors import (
    DrivingHoursExceeded,
    STSOverCapacity,
    TripLimitReached,
    TruckOverCapacity,
    VanOverCapacity,
)
from app.models.landfill import Truck
from app.models.sts import STS
from app.models.van import Van


class CapacityGuard:
    """Prevents any vehicle or station from being overloaded."""

    @staticmethod
    def check_van(van: Van, additional_kg: float) -> float:
        current = float(van.current_load_kg)
        capacity = float(van.capacity_kg)
        if additional_kg <= 0:
            raise VanOverCapacity("Collected weight must be greater than zero")
        if current + additional_kg > capacity + 1e-6:
            raise VanOverCapacity(
                f"Van {van.reg_number} can only take {capacity - current:.1f} kg more "
                f"(carrying {current:.1f} of {capacity:.1f} kg). Return to the station to unload.",
                details={
                    "van_id": str(van.id),
                    "capacity_kg": capacity,
                    "current_load_kg": current,
                    "available_kg": round(capacity - current, 2),
                    "attempted_kg": additional_kg,
                },
            )
        return round(current + additional_kg, 2)

    @staticmethod
    def check_truck(truck: Truck, additional_kg: float) -> float:
        current = float(truck.current_load_kg)
        capacity = float(truck.capacity_kg)
        if current + additional_kg > capacity + 1e-6:
            raise TruckOverCapacity(
                f"Truck {truck.reg_number} can only take {capacity - current:.1f} kg more "
                f"(payload limit {capacity:.1f} kg).",
                details={
                    "truck_id": str(truck.id),
                    "capacity_kg": capacity,
                    "current_load_kg": current,
                    "available_kg": round(capacity - current, 2),
                    "attempted_kg": additional_kg,
                },
            )
        return round(current + additional_kg, 2)

    @staticmethod
    def check_sts(sts: STS, additional_kg: float) -> float:
        current = float(sts.current_load_kg)
        capacity = float(sts.capacity_kg)
        if current + additional_kg > capacity + 1e-6:
            raise STSOverCapacity(
                f"Station {sts.code} has only {capacity - current:.1f} kg of space left. "
                "Dispatch a truck before accepting more waste.",
                details={
                    "sts_id": str(sts.id),
                    "capacity_kg": capacity,
                    "current_load_kg": current,
                    "available_kg": round(capacity - current, 2),
                    "attempted_kg": additional_kg,
                },
            )
        return round(current + additional_kg, 2)


class TripPolicy:
    """Enforces the two-trips-per-van-per-day rule."""

    max_trips = settings.MAX_VAN_TRIPS_PER_DAY

    @classmethod
    def roll_day(cls, van: Van, today: date) -> None:
        """Reset the counter when the calendar day turns over."""
        if van.trips_date != today:
            van.trips_date = today
            van.trips_today = 0

    @classmethod
    def assert_can_start(cls, van: Van, today: date) -> int:
        cls.roll_day(van, today)
        if van.trips_today >= cls.max_trips:
            raise TripLimitReached(
                f"Van {van.reg_number} has already completed its "
                f"{cls.max_trips} trips for today. Assign another van.",
                details={
                    "van_id": str(van.id),
                    "trips_today": van.trips_today,
                    "max_trips": cls.max_trips,
                },
            )
        return van.trips_today + 1

    @classmethod
    def register_trip(cls, van: Van, today: date) -> int:
        trip_number = cls.assert_can_start(van, today)
        van.trips_today = trip_number
        return trip_number

    @classmethod
    def remaining(cls, van: Van, today: date) -> int:
        used = van.trips_today if van.trips_date == today else 0
        return max(0, cls.max_trips - used)


class HoursPolicy:
    """Enforces the eight-driving-hours-per-truck-per-day rule."""

    max_hours = settings.MAX_TRUCK_HOURS_PER_DAY

    @classmethod
    def roll_day(cls, truck: Truck, today: date) -> None:
        if truck.hours_date != today:
            truck.hours_date = today
            truck.hours_driven_today = 0.0

    @classmethod
    def remaining(cls, truck: Truck, today: date) -> float:
        used = truck.hours_driven_today if truck.hours_date == today else 0.0
        return max(0.0, cls.max_hours - used)

    @classmethod
    def assert_can_drive(cls, truck: Truck, hours_needed: float, today: date) -> float:
        cls.roll_day(truck, today)
        left = cls.remaining(truck, today)
        if hours_needed > left + 1e-6:
            raise DrivingHoursExceeded(
                f"Truck {truck.reg_number} needs {hours_needed:.1f} h for this haul but only "
                f"{left:.1f} h remain of the {cls.max_hours:.0f}-hour daily limit.",
                details={
                    "truck_id": str(truck.id),
                    "hours_needed": round(hours_needed, 2),
                    "hours_remaining": round(left, 2),
                    "max_hours": cls.max_hours,
                },
            )
        return left

    @classmethod
    def book_hours(cls, truck: Truck, hours: float, today: date) -> float:
        cls.assert_can_drive(truck, hours, today)
        truck.hours_driven_today = round(
            min(cls.max_hours, truck.hours_driven_today + hours), 3
        )
        return truck.hours_driven_today


def dec(value: float) -> Decimal:
    """Round a float to the 2-dp Decimal the numeric columns expect."""
    return Decimal(str(round(float(value), 2)))
