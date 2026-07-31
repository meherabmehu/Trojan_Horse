"""Test fixtures — an isolated in-memory city for every test module."""
from __future__ import annotations

import asyncio
import os
from decimal import Decimal

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault("AI_ENABLED", "false")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("APP_ENV", "test")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.core.database import Base, get_db  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Area, House, Landfill, STS, Truck, User, Van  # noqa: E402
from app.models.enums import UserRole  # noqa: E402

PASSWORD = "TestPass123"


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session_factory(engine):
    return async_sessionmaker(bind=engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def db(session_factory):
    async with session_factory() as s:
        yield s


@pytest_asyncio.fixture
async def city(db):
    """A minimal but complete city: 1 area, 1 STS, 1 van, 1 landfill, 2 trucks, 3 houses."""
    admin = User(
        email="admin@test.gov", password_hash=hash_password(PASSWORD),
        full_name="City Admin", role=UserRole.ADMIN,
    )
    db.add(admin)
    await db.flush()

    area = Area(
        name="Test Ward", code="TW", center_lat=Decimal("23.75"),
        center_lng=Decimal("90.40"), population=10000,
    )
    db.add(area)
    await db.flush()

    head = User(
        email="head@test.gov", password_hash=hash_password(PASSWORD),
        full_name="Area Head", role=UserRole.AREA_HEAD, area_id=area.id,
    )
    db.add(head)

    sts = STS(
        name="Test Station", code="TW-S1", area_id=area.id,
        capacity_kg=Decimal("5000"), current_load_kg=Decimal("0"),
        lat=Decimal("23.752"), lng=Decimal("90.402"), fill_threshold_pct=80.0,
    )
    db.add(sts)
    await db.flush()

    manager = User(
        email="sts@test.gov", password_hash=hash_password(PASSWORD),
        full_name="STS Manager", role=UserRole.STS_MANAGER,
        sts_id=sts.id, area_id=area.id,
    )
    driver = User(
        email="driver@test.gov", password_hash=hash_password(PASSWORD),
        full_name="Van Driver", role=UserRole.VAN_DRIVER, area_id=area.id,
    )
    db.add_all([manager, driver])
    await db.flush()
    sts.manager_id = manager.id

    van = Van(
        reg_number="TEST-VAN-1", sts_id=sts.id, driver_id=driver.id,
        capacity_kg=Decimal("500"), current_load_kg=Decimal("0"),
        lat=sts.lat, lng=sts.lng,
    )
    db.add(van)

    landfill = Landfill(
        name="Test Landfill", code="TW-LF", capacity_tonnes=Decimal("100000"),
        current_tonnes=Decimal("0"), lat=Decimal("23.70"), lng=Decimal("90.46"),
    )
    db.add(landfill)
    await db.flush()

    lf_manager = User(
        email="landfill@test.gov", password_hash=hash_password(PASSWORD),
        full_name="Landfill Manager", role=UserRole.LANDFILL_MANAGER,
        landfill_id=landfill.id,
    )
    db.add(lf_manager)
    await db.flush()
    landfill.manager_id = lf_manager.id

    big = Truck(
        reg_number="TEST-TRK-BIG", landfill_id=landfill.id,
        capacity_kg=Decimal("10000"), current_load_kg=Decimal("0"),
        fuel_per_km_empty=0.30, fuel_per_km_full=0.55, avg_speed_kmph=32,
        lat=landfill.lat, lng=landfill.lng,
    )
    small = Truck(
        reg_number="TEST-TRK-SML", landfill_id=landfill.id,
        capacity_kg=Decimal("2000"), current_load_kg=Decimal("0"),
        fuel_per_km_empty=0.22, fuel_per_km_full=0.36, avg_speed_kmph=34,
        lat=landfill.lat, lng=landfill.lng,
    )
    db.add_all([big, small])

    houses = []
    for i in range(1, 4):
        owner = User(
            email=f"owner{i}@test.gov", password_hash=hash_password(PASSWORD),
            full_name=f"Resident {i}", role=UserRole.HOUSE_OWNER, area_id=area.id,
        )
        db.add(owner)
        await db.flush()
        h = House(
            house_code=f"TW-H{i:03d}", owner_id=owner.id, area_id=area.id,
            address=f"House {i}, Test Road",
            lat=Decimal(str(23.750 + i * 0.002)), lng=Decimal(str(90.400 + i * 0.002)),
            household_size=4, avg_daily_kg=Decimal("8"),
        )
        db.add(h)
        houses.append(h)

    await db.commit()
    return {
        "admin": admin, "head": head, "area": area, "sts": sts, "manager": manager,
        "driver": driver, "van": van, "landfill": landfill, "lf_manager": lf_manager,
        "truck_big": big, "truck_small": small, "houses": houses,
    }


@pytest_asyncio.fixture
async def client(session_factory, city):
    async def _override():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = _override
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test/api/v1") as c:
        yield c
    app.dependency_overrides.clear()


async def login(client: AsyncClient, email: str) -> str:
    r = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["tokens"]["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
