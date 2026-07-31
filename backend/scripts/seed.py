"""Seed New Dhaka with a realistic, reproducible 30-day operating history.

Creates 6 areas, 12 transfer stations, 2 landfills, 40 vans, 18 trucks,
600 houses and ~30 days of collections, hauls, custody events, anomalies and
complaints — so every dashboard shows real, defensible numbers on first run.

    python -m scripts.seed              # seed (idempotent, skips if data exists)
    python -m scripts.seed --reset      # drop everything and reseed
    python -m scripts.seed --days 60    # longer history
"""
from __future__ import annotations

import argparse
import asyncio
import random
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select, text  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.security import chain_hash, hash_password  # noqa: E402
from app.models import (  # noqa: E402
    Anomaly,
    Area,
    Collection,
    Complaint,
    CustodyEvent,
    House,
    Landfill,
    PickupRequest,
    STSFillSnapshot,
    Truck,
    TruckRequest,
    TruckTrip,
    User,
    Van,
    VanTrip,
)
from app.models.enums import (  # noqa: E402
    AnomalyType,
    ComplaintCategory,
    ComplaintStatus,
    CustodyStage,
    Priority,
    RequestStatus,
    Severity,
    TripStatus,
    TruckStatus,
    TruckTripStatus,
    UserRole,
    VanStatus,
    WasteCategory,
)
from app.models.sts import STS  # noqa: E402
from app.optimization.fuel import leg_fuel_litres  # noqa: E402
from app.optimization.geo import road_distance_km  # noqa: E402

SEED = 20260731
random.seed(SEED)

DEMO_PASSWORD = "Nirmol@2026"

# Six wards of New Dhaka, positioned on a realistic Dhaka-like grid.
AREAS = [
    ("Uttara North", "UTN", 23.8759, 90.3795, 412_000),
    ("Mirpur Central", "MRC", 23.8223, 90.3654, 538_000),
    ("Gulshan Banani", "GLB", 23.7925, 90.4078, 296_000),
    ("Dhanmondi West", "DMW", 23.7461, 90.3742, 355_000),
    ("Motijheel South", "MTS", 23.7330, 90.4172, 421_000),
    ("Jatrabari East", "JTE", 23.7104, 90.4348, 467_000),
]

LANDFILLS = [
    ("Matuail Sanitary Landfill", "LF-MAT", 23.6902, 90.4611, 900_000),
    ("Aminbazar Landfill", "LF-AMB", 23.7845, 90.3186, 640_000),
]

STREETS = [
    "Shaheed Sarani", "Green Road", "Lake Circus", "Bijoy Sarani", "Kemal Ataturk Avenue",
    "Rokeya Sarani", "Progoti Sarani", "Elephant Road", "Satmasjid Road", "Airport Road",
    "New Eskaton", "Tejgaon Link Road", "Hatirjheel Lane", "Purana Paltan", "Shantinagar Road",
]

FIRST = [
    "Ayesha", "Rafiq", "Nusrat", "Tanvir", "Farhana", "Imran", "Sadia", "Kamrul", "Mitali",
    "Shahin", "Rumana", "Jubayer", "Nabila", "Hasib", "Sumaiya", "Arif", "Tahmina", "Rashed",
    "Lamia", "Mahmud", "Sabrina", "Naimul", "Priya", "Zahid", "Ruma", "Sohel", "Nadia",
    "Faisal", "Shirin", "Anik", "Tasnim", "Rezaul", "Munira", "Shafiq", "Bithi", "Omar",
]
LAST = [
    "Rahman", "Chowdhury", "Islam", "Hossain", "Ahmed", "Karim", "Begum", "Siddique", "Bhuiyan",
    "Talukder", "Mia", "Sarker", "Haque", "Alam", "Khan", "Uddin", "Akter", "Molla",
]

COMPLAINT_TEXTS = [
    ("The bin at the corner of our lane has been overflowing since Tuesday and the smell is "
     "getting into the houses.", ComplaintCategory.OVERFLOWING_BIN, Priority.HIGH),
    ("No van has come to our street for four days. We are keeping the bags inside the house.",
     ComplaintCategory.MISSED_PICKUP, Priority.HIGH),
    ("The drain in front of house 214 is blocked with waste and water is standing.",
     ComplaintCategory.CLOGGED_DRAIN, Priority.HIGH),
    ("There is a very bad smell near the transfer station in the afternoon.",
     ComplaintCategory.ODOUR, Priority.NORMAL),
    ("The collection crew arrived at 5 in the morning and woke the whole building.",
     ComplaintCategory.STAFF_BEHAVIOUR, Priority.LOW),
    ("Someone dumped construction rubble at the corner plot. It has been there a week.",
     ComplaintCategory.OTHER, Priority.NORMAL),
    ("Waste was collected today but they left half the bags behind.",
     ComplaintCategory.MISSED_PICKUP, Priority.NORMAL),
    ("The bin lid is broken so dogs scatter the rubbish every night.",
     ComplaintCategory.OVERFLOWING_BIN, Priority.NORMAL),
]


def jitter(base: float, spread: float) -> float:
    return round(base + random.uniform(-spread, spread), 6)


def person() -> str:
    return f"{random.choice(FIRST)} {random.choice(LAST)}"


def slugify(name: str, n: int) -> str:
    return f"{name.lower().replace(' ', '.')}{n}@nirmol.gov.bd"


class Seeder:
    def __init__(self, db, days: int) -> None:
        self.db = db
        self.days = days
        self.now = datetime.now(UTC)
        self.chain_hashes: dict = {}
        self.counts: dict[str, int] = {}
        self.demo_resident: str | None = None
        self.demo_house: str | None = None

    def bump(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n

    # ------------------------------------------------------------------
    async def event(
        self,
        *,
        chain_id,
        stage: CustodyStage,
        entity_type: str,
        entity_id,
        actor_id=None,
        kg: float = 0.0,
        lat: float | None = None,
        lng: float | None = None,
        at: datetime | None = None,
        payload: dict | None = None,
    ) -> None:
        import json

        prev = self.chain_hashes.get(chain_id)
        body = json.dumps(
            {
                "chain": str(chain_id),
                "stage": str(stage),
                "entity": f"{entity_type}:{entity_id}",
                "actor": str(actor_id) if actor_id else None,
                "kg": float(kg),
                "payload": payload or {},
            },
            sort_keys=True,
            default=str,
        )
        h = chain_hash(prev, body)
        self.chain_hashes[chain_id] = h
        self.db.add(
            CustodyEvent(
                chain_id=chain_id,
                stage=stage,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_id=actor_id,
                kg_delta=Decimal(str(round(kg, 2))),
                lat=Decimal(str(lat)) if lat is not None else None,
                lng=Decimal(str(lng)) if lng is not None else None,
                payload=payload,
                prev_hash=prev,
                hash=h,
                occurred_at=at or self.now,
            )
        )
        self.bump("custody_events")

    # ------------------------------------------------------------------
    async def build_registry(self):
        print("  · areas, landfills and staff")
        admin = User(
            email="admin@nirmol.gov.bd",
            password_hash=hash_password(DEMO_PASSWORD),
            full_name="Nasrin Sultana",
            phone="+8801700000001",
            role=UserRole.ADMIN,
        )
        self.db.add(admin)
        await self.db.flush()

        areas: list[Area] = []
        for name, code, lat, lng, pop in AREAS:
            area = Area(
                name=name, code=code, center_lat=Decimal(str(lat)),
                center_lng=Decimal(str(lng)), population=pop,
            )
            self.db.add(area)
            areas.append(area)
        await self.db.flush()

        heads: list[User] = []
        for area in areas:
            head = User(
                email=f"areahead.{area.code.lower()}@nirmol.gov.bd",
                password_hash=hash_password(DEMO_PASSWORD),
                full_name=person(),
                phone=f"+88017{random.randint(10000000, 99999999)}",
                role=UserRole.AREA_HEAD,
                area_id=area.id,
            )
            self.db.add(head)
            heads.append(head)
        await self.db.flush()
        for area, head in zip(areas, heads, strict=True):
            area.head_user_id = head.id

        landfills: list[Landfill] = []
        for name, code, lat, lng, cap in LANDFILLS:
            lf = Landfill(
                name=name, code=code, capacity_tonnes=Decimal(str(cap)),
                current_tonnes=Decimal(str(round(cap * random.uniform(0.28, 0.44), 2))),
                lat=Decimal(str(lat)), lng=Decimal(str(lng)),
            )
            self.db.add(lf)
            landfills.append(lf)
        await self.db.flush()

        for lf in landfills:
            mgr = User(
                email=f"landfill.{lf.code.split('-')[1].lower()}@nirmol.gov.bd",
                password_hash=hash_password(DEMO_PASSWORD),
                full_name=person(),
                phone=f"+88017{random.randint(10000000, 99999999)}",
                role=UserRole.LANDFILL_MANAGER,
                landfill_id=lf.id,
            )
            self.db.add(mgr)
            await self.db.flush()
            lf.manager_id = mgr.id

        # Two stations per area.
        stations: list[STS] = []
        for area in areas:
            for n in (1, 2):
                sts = STS(
                    name=f"{area.name} STS {n}",
                    code=f"{area.code}-S{n}",
                    area_id=area.id,
                    capacity_kg=Decimal(str(random.choice([6_000, 8_000, 10_000, 12_000]))),
                    current_load_kg=Decimal("0"),
                    lat=Decimal(str(jitter(float(area.center_lat), 0.012))),
                    lng=Decimal(str(jitter(float(area.center_lng), 0.012))),
                    fill_threshold_pct=random.choice([75.0, 80.0, 85.0]),
                )
                self.db.add(sts)
                stations.append(sts)
        await self.db.flush()

        for sts in stations:
            mgr = User(
                email=f"sts.{sts.code.lower().replace('-', '.')}@nirmol.gov.bd",
                password_hash=hash_password(DEMO_PASSWORD),
                full_name=person(),
                phone=f"+88017{random.randint(10000000, 99999999)}",
                role=UserRole.STS_MANAGER,
                sts_id=sts.id,
                area_id=sts.area_id,
            )
            self.db.add(mgr)
            await self.db.flush()
            sts.manager_id = mgr.id

        print("  · vans and trucks")
        vans: list[Van] = []
        van_no = 1000
        for sts in stations:
            for _ in range(random.randint(3, 4)):
                van_no += 1
                driver = User(
                    email=f"driver{van_no}@nirmol.gov.bd",
                    password_hash=hash_password(DEMO_PASSWORD),
                    full_name=person(),
                    phone=f"+88017{random.randint(10000000, 99999999)}",
                    role=UserRole.VAN_DRIVER,
                    area_id=sts.area_id,
                    trust_score=round(random.uniform(88, 100), 1),
                )
                self.db.add(driver)
                await self.db.flush()
                cap = random.choice([800, 1000, 1200, 1500])
                van = Van(
                    reg_number=f"DHK-VN-{van_no}",
                    sts_id=sts.id,
                    driver_id=driver.id,
                    capacity_kg=Decimal(str(cap)),
                    current_load_kg=Decimal("0"),
                    status=VanStatus.IDLE,
                    fuel_per_km_empty=round(random.uniform(0.11, 0.16), 3),
                    fuel_per_km_full=round(random.uniform(0.19, 0.26), 3),
                    avg_speed_kmph=round(random.uniform(15, 22), 1),
                    lat=sts.lat,
                    lng=sts.lng,
                )
                self.db.add(van)
                vans.append(van)

        trucks: list[Truck] = []
        truck_no = 500
        for lf in landfills:
            for _ in range(9):
                truck_no += 1
                driver = User(
                    email=f"truckdriver{truck_no}@nirmol.gov.bd",
                    password_hash=hash_password(DEMO_PASSWORD),
                    full_name=person(),
                    phone=f"+88017{random.randint(10000000, 99999999)}",
                    role=UserRole.VAN_DRIVER,
                    trust_score=round(random.uniform(90, 100), 1),
                )
                self.db.add(driver)
                await self.db.flush()
                cap = random.choice([3500, 5000, 6500, 8000, 10_000])
                empty = round(random.uniform(0.24, 0.32), 3)
                truck = Truck(
                    reg_number=f"DHK-TR-{truck_no}",
                    landfill_id=lf.id,
                    driver_id=driver.id,
                    capacity_kg=Decimal(str(cap)),
                    current_load_kg=Decimal("0"),
                    status=TruckStatus.IDLE,
                    fuel_per_km_empty=empty,
                    fuel_per_km_full=round(empty + random.uniform(0.18, 0.28), 3),
                    avg_speed_kmph=round(random.uniform(26, 38), 1),
                    lat=lf.lat,
                    lng=lf.lng,
                )
                self.db.add(truck)
                trucks.append(truck)
        await self.db.flush()

        print("  · houses and residents")
        houses: list[House] = []
        hn = 0
        for area in areas:
            for _ in range(100):
                hn += 1
                owner = User(
                    email=slugify(random.choice(FIRST).lower() + "." + random.choice(LAST).lower(), hn),
                    password_hash=hash_password(DEMO_PASSWORD),
                    full_name=person(),
                    phone=f"+88017{random.randint(10000000, 99999999)}",
                    role=UserRole.HOUSE_OWNER,
                    area_id=area.id,
                )
                self.db.add(owner)
                await self.db.flush()
                size = random.randint(2, 9)
                house = House(
                    house_code=f"{area.code}-H{hn:04d}",
                    owner_id=owner.id,
                    area_id=area.id,
                    address=f"House {random.randint(1, 240)}, Road {random.randint(1, 28)}, "
                            f"{random.choice(STREETS)}, {area.name}",
                    lat=Decimal(str(jitter(float(area.center_lat), 0.018))),
                    lng=Decimal(str(jitter(float(area.center_lng), 0.018))),
                    household_size=size,
                    avg_daily_kg=Decimal(str(round(size * random.uniform(2.4, 4.8), 2))),
                )
                self.db.add(house)
                houses.append(house)
        await self.db.flush()

        self.bump("areas", len(areas))
        self.bump("stations", len(stations))
        self.bump("vans", len(vans))
        self.bump("trucks", len(trucks))
        self.bump("houses", len(houses))
        self.bump("landfills", len(landfills))

        return admin, areas, stations, vans, landfills, trucks, houses

    # ------------------------------------------------------------------
    async def simulate(self, areas, stations, vans, landfills, trucks, houses):
        """Replay `days` of operations so every chart has real history."""
        print(f"  · simulating {self.days} days of operations")

        by_area_houses: dict = {}
        for h in houses:
            by_area_houses.setdefault(h.area_id, []).append(h)
        by_area_sts: dict = {}
        for s in stations:
            by_area_sts.setdefault(s.area_id, []).append(s)
        by_sts_vans: dict = {}
        for v in vans:
            by_sts_vans.setdefault(v.sts_id, []).append(v)
        trucks_by_lf: dict = {}
        for t in trucks:
            trucks_by_lf.setdefault(t.landfill_id, []).append(t)

        sts_load: dict = {s.id: 0.0 for s in stations}
        managers = {
            s.id: s.manager_id for s in stations
        }

        for day_offset in range(self.days, 0, -1):
            day_start = (self.now - timedelta(days=day_offset)).replace(
                hour=5, minute=30, second=0, microsecond=0
            )
            weekday = day_start.weekday()
            # Fridays are lighter in Dhaka; Saturdays heavier.
            day_factor = 0.72 if weekday == 4 else 1.18 if weekday == 5 else 1.0

            for area in areas:
                area_houses = by_area_houses[area.id]
                area_sts = by_area_sts[area.id]

                for sts in area_sts:
                    for van in by_sts_vans.get(sts.id, []):
                        trips_today = 1 if random.random() < 0.28 else 2
                        for trip_no in range(1, trips_today + 1):
                            await self._simulate_van_trip(
                                van, sts, area_houses, day_start, trip_no,
                                day_factor, sts_load, managers,
                            )

                    # Haul out whenever the station passes its dispatch threshold.
                    cap = float(sts.capacity_kg)
                    lf = min(
                        landfills,
                        key=lambda site: road_distance_km(
                            float(sts.lat), float(sts.lng),
                            float(site.lat), float(site.lng),
                        ),
                    )
                    guard = 0
                    while (
                        sts_load[sts.id] >= cap * (sts.fill_threshold_pct / 100.0)
                        and guard < 4
                    ):
                        guard += 1
                        await self._simulate_haul(
                            sts, lf, trucks_by_lf[lf.id], sts_load, day_start, managers
                        )

            if day_offset % 7 == 0:
                await self.db.flush()

        # Persist the final station loads and take a fill snapshot series.
        for sts in stations:
            sts.current_load_kg = Decimal(str(round(max(0.0, sts_load[sts.id]), 2)))
            base = sts_load[sts.id]
            for h in range(24, 0, -1):
                load = max(0.0, base - h * random.uniform(120, 420))
                self.db.add(
                    STSFillSnapshot(
                        sts_id=sts.id,
                        load_kg=Decimal(str(round(load, 2))),
                        fill_pct=round(load / float(sts.capacity_kg) * 100, 2),
                        inflow_rate_kg_h=round(random.uniform(140, 460), 2),
                        captured_at=self.now - timedelta(hours=h),
                    )
                )
                self.bump("snapshots")
        await self.db.flush()

    async def _simulate_van_trip(
        self, van, sts, area_houses, day_start, trip_no, day_factor, sts_load, managers
    ):
        start = day_start + timedelta(
            hours=(0 if trip_no == 1 else 5) + random.uniform(0, 2.5)
        )
        driver_id = van.driver_id
        capacity = float(van.capacity_kg)

        trip = VanTrip(
            van_id=van.id,
            driver_id=driver_id,
            sts_id=sts.id,
            trip_number=trip_no,
            status=TripStatus.CONFIRMED,
            started_at=start,
        )
        self.db.add(trip)
        await self.db.flush()

        stops = random.sample(area_houses, k=min(len(area_houses), random.randint(8, 18)))
        total = 0.0
        distance = 0.0
        cursor = (float(sts.lat), float(sts.lng))
        at = start

        for house in stops:
            kg = round(float(house.avg_daily_kg) * day_factor * random.uniform(0.55, 1.85), 2)
            # Occasional genuine outlier — gives the anomaly detector something real.
            if random.random() < 0.012:
                kg = round(kg * random.uniform(3.2, 6.0), 2)
            if total + kg > capacity:
                break

            requested_at = start - timedelta(hours=random.uniform(1.5, 14))
            req = PickupRequest(
                house_id=house.id,
                area_id=house.area_id,
                sts_id=sts.id,
                status=RequestStatus.COMPLETED,
                priority=random.choices(
                    [Priority.LOW, Priority.NORMAL, Priority.HIGH, Priority.URGENT],
                    weights=[8, 70, 18, 4],
                )[0],
                category=random.choices(
                    [
                        WasteCategory.ORGANIC, WasteCategory.MIXED,
                        WasteCategory.RECYCLABLE, WasteCategory.E_WASTE,
                        WasteCategory.HAZARDOUS,
                    ],
                    weights=[46, 34, 16, 3, 1],
                )[0],
                est_kg=Decimal(str(round(kg * random.uniform(0.8, 1.2), 2))),
                requested_at=requested_at,
                claimed_at=start,
                completed_at=at,
                claimed_by_van_id=van.id,
                claimed_by_trip_id=trip.id,
            )
            self.db.add(req)
            await self.db.flush()
            self.bump("requests")

            await self.event(
                chain_id=req.id, stage=CustodyStage.HOUSE_REQUEST,
                entity_type="pickup_request", entity_id=req.id, actor_id=house.owner_id,
                kg=float(req.est_kg), lat=float(house.lat), lng=float(house.lng),
                at=requested_at, payload={"house_code": house.house_code},
            )

            leg = road_distance_km(cursor[0], cursor[1], float(house.lat), float(house.lng))
            distance += leg
            at += timedelta(minutes=leg * 3.4 + random.uniform(2, 6))
            cursor = (float(house.lat), float(house.lng))

            coll = Collection(
                van_trip_id=trip.id,
                house_id=house.id,
                request_id=req.id,
                logged_kg=Decimal(str(kg)),
                category=req.category,
                lat=house.lat,
                lng=house.lng,
                collected_at=at,
            )
            self.db.add(coll)
            await self.db.flush()
            total += kg
            self.bump("collections")

            await self.event(
                chain_id=req.id, stage=CustodyStage.VAN_COLLECT,
                entity_type="collection", entity_id=coll.id, actor_id=driver_id,
                kg=kg, lat=float(house.lat), lng=float(house.lng), at=at,
                payload={"house_code": house.house_code, "van": van.reg_number},
            )

        if total <= 0:
            trip.status = TripStatus.CLOSED
            return

        back = road_distance_km(cursor[0], cursor[1], float(sts.lat), float(sts.lng))
        distance += back
        returned = at + timedelta(minutes=back * 3.4)

        # The STS scale rarely matches the driver's tally exactly.
        variance_pct = random.gauss(-0.6, 2.4)
        if random.random() < 0.045:  # occasional real discrepancy
            variance_pct = random.choice([-1, 1]) * random.uniform(7, 22)
        confirmed = round(max(0.0, total * (1 + variance_pct / 100)), 2)
        flagged = abs(variance_pct) > 5.0

        trip.collected_kg = Decimal(str(round(total, 2)))
        trip.confirmed_kg = Decimal(str(confirmed))
        trip.variance_kg = Decimal(str(round(confirmed - total, 2)))
        trip.is_flagged = flagged
        trip.status = TripStatus.FLAGGED if flagged else TripStatus.CONFIRMED
        trip.distance_km = round(distance, 3)
        trip.fuel_litres = round(
            leg_fuel_litres(distance, total / 2, capacity,
                            van.fuel_per_km_empty, van.fuel_per_km_full), 4
        )
        trip.returned_at = returned
        trip.confirmed_at = returned + timedelta(minutes=random.uniform(4, 18))
        if flagged:
            trip.flag_reason = (
                f"Station scale differs from declared weight by "
                f"{abs(confirmed - total):.1f} kg ({abs(variance_pct):.1f}%)."
            )

        await self.event(
            chain_id=trip.id, stage=CustodyStage.VAN_ARRIVE_STS,
            entity_type="van_trip", entity_id=trip.id, actor_id=driver_id,
            kg=total, at=returned, payload={"van": van.reg_number},
        )
        await self.event(
            chain_id=trip.id, stage=CustodyStage.STS_CONFIRM,
            entity_type="van_trip", entity_id=trip.id, actor_id=managers.get(sts.id),
            kg=confirmed, lat=float(sts.lat), lng=float(sts.lng), at=trip.confirmed_at,
            payload={
                "declared_kg": round(total, 2),
                "confirmed_kg": confirmed,
                "flagged": flagged,
            },
        )

        if flagged:
            self.db.add(
                Anomaly(
                    type=AnomalyType.WEIGHT_VARIANCE,
                    severity=(
                        Severity.CRITICAL if abs(variance_pct) > 25
                        else Severity.HIGH if abs(variance_pct) > 15
                        else Severity.MEDIUM
                    ),
                    entity_type="van_trip",
                    entity_id=trip.id,
                    related_user_id=driver_id,
                    area_id=sts.area_id,
                    title=f"Weight mismatch of {abs(confirmed - total):.1f} kg "
                          f"({abs(variance_pct):.1f}%)",
                    detail=trip.flag_reason,
                    expected_value=Decimal(str(round(total, 2))),
                    observed_value=Decimal(str(confirmed)),
                    z_score=round(abs(variance_pct) / 5.0, 3),
                    ai_explanation=(
                        "The weight recorded at the station differs from the amount the driver "
                        "logged at the doorstep beyond the accepted tolerance. Common causes are "
                        "spillage in transit, scale calibration drift, or an unrecorded stop."
                    ),
                    ai_recommendation=(
                        "Confirm the route taken with the driver and check the station scale's "
                        "calibration log. If the same vehicle recurs, schedule a supervised trip."
                    ),
                    ai_source="fallback",
                    is_resolved=random.random() < 0.55,
                    detected_at=trip.confirmed_at,
                )
            )
            self.bump("anomalies")

        sts_load[sts.id] = min(float(sts.capacity_kg), sts_load[sts.id] + confirmed)
        self.bump("van_trips")

    async def _simulate_haul(self, sts, landfill, fleet, sts_load, day_start, managers):
        pending = sts_load[sts.id]
        if pending < 500:
            return

        candidates = [t for t in fleet if float(t.capacity_kg) >= pending * 0.55]
        if not candidates:
            candidates = fleet
        truck = random.choice(candidates)

        one_way = road_distance_km(
            float(landfill.lat), float(landfill.lng), float(sts.lat), float(sts.lng)
        )
        payload = min(pending, float(truck.capacity_kg))
        dispatched = day_start + timedelta(hours=random.uniform(7, 12))
        drive = one_way / truck.avg_speed_kmph

        req = TruckRequest(
            sts_id=sts.id,
            landfill_id=landfill.id,
            requested_by=managers.get(sts.id),
            pending_kg=Decimal(str(round(pending, 2))),
            sts_fill_pct=round(pending / float(sts.capacity_kg) * 100, 2),
            status=RequestStatus.COMPLETED,
            priority=Priority.HIGH if pending / float(sts.capacity_kg) > 0.9 else Priority.NORMAL,
            requested_at=dispatched - timedelta(minutes=random.uniform(15, 70)),
            dispatched_at=dispatched,
        )
        self.db.add(req)
        await self.db.flush()
        self.bump("truck_requests")

        await self.event(
            chain_id=req.id, stage=CustodyStage.STS_REQUEST_TRUCK,
            entity_type="truck_request", entity_id=req.id, actor_id=managers.get(sts.id),
            kg=pending, lat=float(sts.lat), lng=float(sts.lng), at=req.requested_at,
            payload={"sts_code": sts.code, "fill_pct": req.sts_fill_pct},
        )

        arrive = dispatched + timedelta(hours=drive)
        loaded_at = arrive + timedelta(minutes=random.uniform(14, 34))
        depart = loaded_at + timedelta(minutes=random.uniform(4, 12))
        entry = depart + timedelta(hours=drive * 1.08)
        received_at = entry + timedelta(minutes=random.uniform(8, 22))
        exit_at = received_at + timedelta(minutes=random.uniform(5, 15))

        loss_pct = random.gauss(0.4, 0.9)
        if random.random() < 0.02:
            loss_pct = random.uniform(11, 26)
        received = round(max(0.0, payload * (1 - loss_pct / 100)), 2)

        fuel = round(
            leg_fuel_litres(one_way, 0, float(truck.capacity_kg),
                            truck.fuel_per_km_empty, truck.fuel_per_km_full)
            + leg_fuel_litres(one_way, payload, float(truck.capacity_kg),
                              truck.fuel_per_km_empty, truck.fuel_per_km_full),
            4,
        )
        duration = round((exit_at - dispatched).total_seconds() / 3600, 3)
        flagged = (payload - received) / payload * 100 > 10 if payload else False

        trip = TruckTrip(
            truck_id=truck.id,
            truck_request_id=req.id,
            sts_id=sts.id,
            landfill_id=landfill.id,
            dispatched_by=landfill.manager_id,
            status=TruckTripStatus.COMPLETED,
            loaded_kg=Decimal(str(round(payload, 2))),
            received_kg=Decimal(str(received)),
            variance_kg=Decimal(str(round(received - payload, 2))),
            is_flagged=flagged,
            distance_km=round(one_way * 2, 3),
            fuel_litres=fuel,
            predicted_fuel_litres=round(fuel * random.uniform(0.94, 1.07), 4),
            duration_hours=min(8.0, duration),
            dispatched_at=dispatched,
            arrived_sts_at=arrive,
            loaded_at=loaded_at,
            departed_sts_at=depart,
            entered_landfill_at=entry,
            received_at=received_at,
            exited_landfill_at=exit_at,
        )
        self.db.add(trip)
        await self.db.flush()
        self.bump("truck_trips")

        for stage, ts, kg in (
            (CustodyStage.TRUCK_DISPATCH, dispatched, 0.0),
            (CustodyStage.TRUCK_ARRIVE_STS, arrive, 0.0),
            (CustodyStage.TRUCK_LOAD, loaded_at, payload),
            (CustodyStage.TRUCK_DEPART_STS, depart, 0.0),
            (CustodyStage.LANDFILL_ENTRY, entry, 0.0),
            (CustodyStage.LANDFILL_RECEIVE, received_at, received),
            (CustodyStage.LANDFILL_EXIT, exit_at, 0.0),
        ):
            await self.event(
                chain_id=req.id, stage=stage, entity_type="truck_trip",
                entity_id=trip.id, actor_id=landfill.manager_id, kg=kg, at=ts,
                payload={"truck": truck.reg_number},
            )

        if flagged:
            self.db.add(
                Anomaly(
                    type=AnomalyType.GHOST_TRIP,
                    severity=Severity.CRITICAL if loss_pct > 20 else Severity.HIGH,
                    entity_type="truck_trip",
                    entity_id=trip.id,
                    area_id=sts.area_id,
                    title=f"{payload - received:.0f} kg unaccounted between STS and landfill",
                    detail=(
                        f"{payload:.0f} kg was loaded at {sts.code} but only {received:.0f} kg "
                        f"was weighed in at {landfill.code}."
                    ),
                    expected_value=Decimal(str(round(payload, 2))),
                    observed_value=Decimal(str(received)),
                    z_score=round(loss_pct / 10, 3),
                    ai_explanation=(
                        "The weighbridge reading at the landfill is materially lower than the "
                        "amount loaded at the station, indicating loss along the haul or a "
                        "recording error at one of the two scales."
                    ),
                    ai_recommendation=(
                        "Freeze the trip record and reconcile the station loading log against "
                        "the landfill weighbridge ticket before closing the chain."
                    ),
                    ai_source="fallback",
                    detected_at=received_at,
                )
            )
            self.bump("anomalies")

        sts_load[sts.id] = max(0.0, sts_load[sts.id] - payload)
        sts.last_emptied_at = exit_at

    # ------------------------------------------------------------------
    async def live_state(self, stations, vans, houses, areas):
        """Leave the city in an interesting *current* state for the demo."""
        print("  · setting up the live demo state")

        # A handful of pending requests so the driver queue is populated.
        for area in areas:
            area_houses = [h for h in houses if h.area_id == area.id]
            nearest = min(
                [s for s in stations if s.area_id == area.id],
                key=lambda s: 0,
            )
            for house in random.sample(area_houses, k=random.randint(4, 9)):
                requested = self.now - timedelta(hours=random.uniform(0.4, 16))
                hours = (self.now - requested).total_seconds() / 3600
                req = PickupRequest(
                    house_id=house.id,
                    area_id=area.id,
                    sts_id=nearest.id,
                    status=RequestStatus.PENDING,
                    priority=(
                        Priority.URGENT if hours > 12
                        else Priority.HIGH if hours > 7
                        else Priority.NORMAL
                    ),
                    category=random.choice(list(WasteCategory)),
                    est_kg=Decimal(str(round(float(house.avg_daily_kg) * random.uniform(0.8, 1.6), 2))),
                    requested_at=requested,
                )
                self.db.add(req)
                await self.db.flush()
                self.bump("pending_requests")
                await self.event(
                    chain_id=req.id, stage=CustodyStage.HOUSE_REQUEST,
                    entity_type="pickup_request", entity_id=req.id,
                    actor_id=house.owner_id, kg=float(req.est_kg),
                    lat=float(house.lat), lng=float(house.lng), at=requested,
                    payload={"house_code": house.house_code},
                )

        # A few vans mid-route, and one trip awaiting confirmation per area.
        today = date.today()
        for van in random.sample(vans, k=max(4, len(vans) // 5)):
            van.status = VanStatus.COLLECTING
            van.trips_today = 1
            van.trips_date = today
            van.current_load_kg = Decimal(
                str(round(float(van.capacity_kg) * random.uniform(0.25, 0.7), 2))
            )
            trip = VanTrip(
                van_id=van.id,
                driver_id=van.driver_id,
                sts_id=van.sts_id,
                trip_number=1,
                status=TripStatus.ACTIVE,
                collected_kg=van.current_load_kg,
                started_at=self.now - timedelta(minutes=random.randint(25, 130)),
            )
            self.db.add(trip)
            self.bump("active_trips")

        for van in random.sample([v for v in vans if v.status == VanStatus.IDLE], k=4):
            van.status = VanStatus.UNLOADING
            van.trips_today = 1
            van.trips_date = today
            kg = round(float(van.capacity_kg) * random.uniform(0.6, 0.95), 2)
            van.current_load_kg = Decimal(str(kg))
            self.db.add(
                VanTrip(
                    van_id=van.id,
                    driver_id=van.driver_id,
                    sts_id=van.sts_id,
                    trip_number=1,
                    status=TripStatus.AWAITING_CONFIRMATION,
                    collected_kg=Decimal(str(kg)),
                    started_at=self.now - timedelta(hours=random.uniform(2, 4)),
                    returned_at=self.now - timedelta(minutes=random.randint(3, 25)),
                )
            )
            self.bump("awaiting_confirmation")

        # Open truck requests for whichever stations are actually near full.
        for sts in stations:
            if sts.fill_pct >= sts.fill_threshold_pct:
                lf_id = (
                    await self.db.execute(select(Landfill.id).limit(1))
                ).scalar_one()
                self.db.add(
                    TruckRequest(
                        sts_id=sts.id,
                        landfill_id=lf_id,
                        requested_by=sts.manager_id,
                        pending_kg=sts.current_load_kg,
                        sts_fill_pct=sts.fill_pct,
                        status=RequestStatus.PENDING,
                        priority=Priority.URGENT if sts.fill_pct > 92 else Priority.HIGH,
                        requested_at=self.now - timedelta(minutes=random.randint(5, 90)),
                    )
                )
                self.bump("open_truck_requests")

        # Complaints across the city.
        for _ in range(random.randint(18, 26)):
            house = random.choice(houses)
            body, category, priority = random.choice(COMPLAINT_TEXTS)
            created = self.now - timedelta(days=random.uniform(0, 20))
            resolved = random.random() < 0.5
            self.db.add(
                Complaint(
                    house_id=house.id,
                    area_id=house.area_id,
                    raised_by=house.owner_id,
                    category=category,
                    priority=priority,
                    body=body,
                    ai_summary=body[:130],
                    ai_confidence=round(random.uniform(0.62, 0.94), 2),
                    ai_source="fallback",
                    status=ComplaintStatus.RESOLVED if resolved else ComplaintStatus.TRIAGED,
                    created_at=created,
                    resolved_at=created + timedelta(hours=random.uniform(4, 60)) if resolved else None,
                )
            )
            self.bump("complaints")

        await self.db.flush()

    # ------------------------------------------------------------------
    async def run(self):
        admin, areas, stations, vans, landfills, trucks, houses = await self.build_registry()
        # Remember one resident so the summary can print a usable login.
        first_house = houses[0]
        owner = await self.db.get(User, first_house.owner_id)
        self.demo_resident = owner.email if owner else None
        self.demo_house = first_house.house_code
        await self.simulate(areas, stations, vans, landfills, trucks, houses)
        await self.live_state(stations, vans, houses, areas)
        await self.db.commit()
        return admin


async def already_seeded() -> bool:
    async with SessionLocal() as db:
        try:
            n = (await db.execute(select(func.count(Area.id)))).scalar_one()
            return bool(n)
        except Exception:
            return False


async def main(reset: bool, days: int) -> None:
    print("\n  Nirmol — seeding New Dhaka\n" + "  " + "-" * 44)

    if reset:
        print("  · dropping existing schema")
        async with engine.begin() as conn:
            # On PostgreSQL the migration adds objects that depend on these
            # tables (a materialised view and an append-only trigger). They
            # must go first, or DROP TABLE is refused.
            if conn.dialect.name == "postgresql":
                for stmt in (
                    "DROP MATERIALIZED VIEW IF EXISTS mv_daily_area_kpis CASCADE",
                    "DROP TRIGGER IF EXISTS trg_custody_immutable ON custody_events",
                ):
                    await conn.execute(text(stmt))
            await conn.run_sync(Base.metadata.drop_all)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if reset and conn.dialect.name == "postgresql":
            # Restore the append-only guarantee that the migration installs.
            await conn.execute(
                text(
                    "CREATE OR REPLACE FUNCTION nirmol_custody_immutable() "
                    "RETURNS trigger AS $$ BEGIN RAISE EXCEPTION "
                    "'custody_events is append-only; % is not permitted', TG_OP; "
                    "END; $$ LANGUAGE plpgsql"
                )
            )

    if not reset and await already_seeded():
        print("  Database already contains data — use --reset to rebuild.\n")
        return

    async with SessionLocal() as db:
        seeder = Seeder(db, days)
        await seeder.run()
        resident = seeder.demo_resident or "(see the users table)"

    print("  " + "-" * 44)
    for key in sorted(seeder.counts):
        print(f"  {key:.<28}{seeder.counts[key]:>10,}")
    print("  " + "-" * 44)
    print(f"""
  Demo accounts (password: {DEMO_PASSWORD})

    City admin ........ admin@nirmol.gov.bd
    Area head ......... areahead.utn@nirmol.gov.bd
    STS manager ....... sts.utn.s1@nirmol.gov.bd
    Landfill manager .. landfill.mat@nirmol.gov.bd
    Van driver ........ driver1001@nirmol.gov.bd
    Resident .......... {resident}
""")
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the Nirmol database")
    parser.add_argument("--reset", action="store_true", help="drop and rebuild everything")
    parser.add_argument("--days", type=int, default=30, help="days of history to simulate")
    args = parser.parse_args()
    asyncio.run(main(args.reset, args.days))
