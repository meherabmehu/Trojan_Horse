"""The hard operational rules from the problem statement.

These tests are the contract: if any of them fails, the system is allowing
something the mayor's specification forbids.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.core.errors import (
    DrivingHoursExceeded,
    STSOverCapacity,
    TripLimitReached,
    TruckOverCapacity,
    VanOverCapacity,
)
from app.services.policies import CapacityGuard, HoursPolicy, TripPolicy


class FakeVan:
    def __init__(self, capacity=500.0, load=0.0, trips=0, trips_date=None):
        self.id = "van-1"
        self.reg_number = "TEST-VAN-1"
        self.capacity_kg = Decimal(str(capacity))
        self.current_load_kg = Decimal(str(load))
        self.trips_today = trips
        self.trips_date = trips_date


class FakeTruck:
    def __init__(self, capacity=8000.0, load=0.0, hours=0.0, hours_date=None):
        self.id = "truck-1"
        self.reg_number = "TEST-TRK-1"
        self.capacity_kg = Decimal(str(capacity))
        self.current_load_kg = Decimal(str(load))
        self.hours_driven_today = hours
        self.hours_date = hours_date


class FakeSTS:
    def __init__(self, capacity=5000.0, load=0.0):
        self.id = "sts-1"
        self.code = "TW-S1"
        self.capacity_kg = Decimal(str(capacity))
        self.current_load_kg = Decimal(str(load))


# --------------------------------------------------------------- capacity

def test_van_accepts_load_within_capacity():
    van = FakeVan(capacity=500, load=300)
    assert CapacityGuard.check_van(van, 150) == 450.0


def test_van_rejects_load_over_capacity():
    van = FakeVan(capacity=500, load=480)
    with pytest.raises(VanOverCapacity) as exc:
        CapacityGuard.check_van(van, 50)
    detail = exc.value.detail
    assert detail["code"] == "VAN_OVER_CAPACITY"
    assert detail["details"]["available_kg"] == 20.0


def test_van_rejects_exactly_one_kg_over():
    van = FakeVan(capacity=500, load=500)
    with pytest.raises(VanOverCapacity):
        CapacityGuard.check_van(van, 1)


def test_van_allows_filling_to_the_brim():
    van = FakeVan(capacity=500, load=400)
    assert CapacityGuard.check_van(van, 100) == 500.0


def test_van_rejects_non_positive_weight():
    with pytest.raises(VanOverCapacity):
        CapacityGuard.check_van(FakeVan(), 0)


def test_truck_payload_limit_enforced():
    truck = FakeTruck(capacity=8000, load=7500)
    with pytest.raises(TruckOverCapacity):
        CapacityGuard.check_truck(truck, 600)


def test_sts_capacity_limit_enforced():
    sts = FakeSTS(capacity=5000, load=4900)
    with pytest.raises(STSOverCapacity):
        CapacityGuard.check_sts(sts, 200)


# ------------------------------------------------------- two trips per day

def test_first_two_trips_are_allowed():
    today = date.today()
    van = FakeVan(trips=0, trips_date=today)
    assert TripPolicy.register_trip(van, today) == 1
    assert TripPolicy.register_trip(van, today) == 2


def test_third_trip_is_refused_no_exceptions():
    today = date.today()
    van = FakeVan(trips=2, trips_date=today)
    with pytest.raises(TripLimitReached) as exc:
        TripPolicy.assert_can_start(van, today)
    assert exc.value.detail["details"]["max_trips"] == 2


def test_trip_counter_rolls_over_at_midnight():
    today = date.today()
    van = FakeVan(trips=2, trips_date=today - timedelta(days=1))
    assert TripPolicy.register_trip(van, today) == 1
    assert van.trips_date == today


def test_trips_remaining_reports_correctly():
    today = date.today()
    assert TripPolicy.remaining(FakeVan(trips=0, trips_date=today), today) == 2
    assert TripPolicy.remaining(FakeVan(trips=1, trips_date=today), today) == 1
    assert TripPolicy.remaining(FakeVan(trips=2, trips_date=today), today) == 0
    # Yesterday's usage does not count against today.
    stale = FakeVan(trips=2, trips_date=today - timedelta(days=3))
    assert TripPolicy.remaining(stale, today) == 2


# ------------------------------------------------ eight driving hours a day

def test_truck_may_drive_within_the_daily_limit():
    today = date.today()
    truck = FakeTruck(hours=3.0, hours_date=today)
    assert HoursPolicy.assert_can_drive(truck, 4.0, today) == pytest.approx(5.0)


def test_truck_refused_beyond_eight_hours():
    today = date.today()
    truck = FakeTruck(hours=7.5, hours_date=today)
    with pytest.raises(DrivingHoursExceeded) as exc:
        HoursPolicy.assert_can_drive(truck, 1.0, today)
    assert exc.value.detail["details"]["max_hours"] == 8.0


def test_hours_are_booked_and_capped():
    today = date.today()
    truck = FakeTruck(hours=0.0, hours_date=today)
    HoursPolicy.book_hours(truck, 3.25, today)
    assert truck.hours_driven_today == pytest.approx(3.25)
    HoursPolicy.book_hours(truck, 4.0, today)
    assert truck.hours_driven_today == pytest.approx(7.25)
    assert HoursPolicy.remaining(truck, today) == pytest.approx(0.75)


def test_hours_reset_on_a_new_day():
    today = date.today()
    truck = FakeTruck(hours=8.0, hours_date=today - timedelta(days=1))
    assert HoursPolicy.remaining(truck, today) == 8.0
