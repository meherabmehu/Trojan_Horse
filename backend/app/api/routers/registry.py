"""Digital-twin registry CRUD: areas, houses, STS, vans, landfills, trucks, users.

Referential rules from the problem statement are enforced here *and* in the
database: a van must belong to a valid STS; a truck must belong to an
existing landfill.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.deps import (
    CurrentUser,
    DbSession,
    require_roles,
    visibility_filter,
)
from app.core.errors import Conflict, NotFound, ValidationError
from app.core.security import hash_password
from app.models.area import Area
from app.models.enums import RequestStatus, UserRole
from app.models.house import House
from app.models.landfill import Landfill, Truck
from app.models.operations import PickupRequest
from app.models.sts import STS
from app.models.user import User
from app.models.van import Van
from app.schemas.auth import RegisterRequest, UserOut, UserUpdate
from app.schemas.common import Message
from app.schemas.registry import (
    AreaCreate,
    AreaOut,
    AreaSummary,
    AreaUpdate,
    HouseCreate,
    HouseOut,
    HouseUpdate,
    LandfillCreate,
    LandfillOut,
    LandfillUpdate,
    STSCreate,
    STSOut,
    STSUpdate,
    TruckCreate,
    TruckOut,
    TruckUpdate,
    VanCreate,
    VanOut,
    VanUpdate,
)

router = APIRouter(tags=["registry"])

AdminOnly = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
AdminOrAreaHead = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.AREA_HEAD))]


def _apply(obj, payload) -> None:
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)


# =========================================================== Areas

@router.get("/areas", response_model=list[AreaSummary])
async def list_areas(user: CurrentUser, db: DbSession) -> list[AreaSummary]:
    stmt = visibility_filter(select(Area), user, Area).order_by(Area.code)
    areas = (await db.execute(stmt)).scalars().all()

    house_counts = dict((await db.execute(
        select(House.area_id, func.count(House.id)).group_by(House.area_id))).all())
    sts_counts = dict((await db.execute(
        select(STS.area_id, func.count(STS.id)).group_by(STS.area_id))).all())
    van_counts = dict((await db.execute(
        select(STS.area_id, func.count(Van.id)).join(Van, Van.sts_id == STS.id)
        .group_by(STS.area_id))).all())
    pending = dict((await db.execute(
        select(PickupRequest.area_id, func.count(PickupRequest.id))
        .where(PickupRequest.status == RequestStatus.PENDING)
        .group_by(PickupRequest.area_id))).all())

    return [
        AreaSummary(
            **AreaOut.model_validate(a).model_dump(),
            house_count=int(house_counts.get(a.id, 0)),
            sts_count=int(sts_counts.get(a.id, 0)),
            van_count=int(van_counts.get(a.id, 0)),
            pending_requests=int(pending.get(a.id, 0)),
        )
        for a in areas
    ]


@router.post("/areas", response_model=AreaOut, status_code=status.HTTP_201_CREATED)
async def create_area(payload: AreaCreate, user: AdminOnly, db: DbSession) -> AreaOut:
    area = Area(**payload.model_dump())
    db.add(area)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("An area with this name or code already exists") from None
    await db.refresh(area)
    return AreaOut.model_validate(area)


@router.patch("/areas/{area_id}", response_model=AreaOut)
async def update_area(area_id: uuid.UUID, payload: AreaUpdate, user: AdminOnly, db: DbSession) -> AreaOut:
    area = await db.get(Area, area_id)
    if area is None:
        raise NotFound("Area not found") from None
    _apply(area, payload)
    await db.commit()
    await db.refresh(area)
    return AreaOut.model_validate(area)


@router.delete("/areas/{area_id}", response_model=Message)
async def delete_area(area_id: uuid.UUID, user: AdminOnly, db: DbSession) -> Message:
    area = await db.get(Area, area_id)
    if area is None:
        raise NotFound("Area not found") from None
    try:
        await db.delete(area)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("This area still has houses or stations attached") from None
    return Message(message="Area removed")


# =========================================================== Houses

@router.get("/houses", response_model=list[HouseOut])
async def list_houses(
    user: CurrentUser,
    db: DbSession,
    area_id: uuid.UUID | None = None,
    q: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[HouseOut]:
    stmt = visibility_filter(select(House), user, House)
    if area_id:
        stmt = stmt.where(House.area_id == area_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            func.lower(House.house_code).like(like) | func.lower(House.address).like(like)
        )
    stmt = stmt.order_by(House.house_code).limit(limit)
    return [HouseOut.model_validate(h) for h in (await db.execute(stmt)).scalars().all()]


@router.post("/houses", response_model=HouseOut, status_code=status.HTTP_201_CREATED)
async def create_house(payload: HouseCreate, user: AdminOrAreaHead, db: DbSession) -> HouseOut:
    if await db.get(Area, payload.area_id) is None:
        raise ValidationError("The specified area does not exist") from None
    house = House(**payload.model_dump())
    db.add(house)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("A house with this code already exists") from None
    await db.refresh(house)
    return HouseOut.model_validate(house)


@router.patch("/houses/{house_id}", response_model=HouseOut)
async def update_house(
    house_id: uuid.UUID, payload: HouseUpdate, user: AdminOrAreaHead, db: DbSession
) -> HouseOut:
    house = await db.get(House, house_id)
    if house is None:
        raise NotFound("House not found") from None
    _apply(house, payload)
    await db.commit()
    await db.refresh(house)
    return HouseOut.model_validate(house)


@router.delete("/houses/{house_id}", response_model=Message)
async def delete_house(house_id: uuid.UUID, user: AdminOnly, db: DbSession) -> Message:
    house = await db.get(House, house_id)
    if house is None:
        raise NotFound("House not found") from None
    await db.delete(house)
    await db.commit()
    return Message(message="House removed")


# =========================================================== STS

@router.get("/sts", response_model=list[STSOut])
async def list_sts(user: CurrentUser, db: DbSession, area_id: uuid.UUID | None = None) -> list[STSOut]:
    stmt = visibility_filter(select(STS), user, STS)
    if area_id:
        stmt = stmt.where(STS.area_id == area_id)
    stations = (await db.execute(stmt.order_by(STS.code))).scalars().all()
    return [
        STSOut(
            **{
                k: v
                for k, v in STSOut.model_validate(s).model_dump().items()
                if k not in ("fill_pct", "available_kg")
            },
            fill_pct=s.fill_pct,
            available_kg=s.available_kg,
        )
        for s in stations
    ]


@router.post("/sts", response_model=STSOut, status_code=status.HTTP_201_CREATED)
async def create_sts(payload: STSCreate, user: AdminOnly, db: DbSession) -> STSOut:
    if await db.get(Area, payload.area_id) is None:
        raise ValidationError("The specified area does not exist") from None
    sts = STS(**payload.model_dump())
    db.add(sts)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("A station with this name or code already exists") from None
    await db.refresh(sts)
    out = STSOut.model_validate(sts).model_dump()
    out.update(fill_pct=sts.fill_pct, available_kg=sts.available_kg)
    return STSOut(**out)


@router.patch("/sts/{sts_id}", response_model=STSOut)
async def update_sts(
    sts_id: uuid.UUID,
    payload: STSUpdate,
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.AREA_HEAD, UserRole.STS_MANAGER))],
    db: DbSession,
) -> STSOut:
    sts = await db.get(STS, sts_id)
    if sts is None:
        raise NotFound("Station not found") from None
    if user.role == UserRole.STS_MANAGER and sts.manager_id != user.id:
        raise Conflict("You can only update your own station") from None
    _apply(sts, payload)
    await db.commit()
    await db.refresh(sts)
    out = STSOut.model_validate(sts).model_dump()
    out.update(fill_pct=sts.fill_pct, available_kg=sts.available_kg)
    return STSOut(**out)


@router.delete("/sts/{sts_id}", response_model=Message)
async def delete_sts(sts_id: uuid.UUID, user: AdminOnly, db: DbSession) -> Message:
    sts = await db.get(STS, sts_id)
    if sts is None:
        raise NotFound("Station not found") from None
    try:
        await db.delete(sts)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("This station still has vans assigned to it") from None
    return Message(message="Station removed")


# =========================================================== Vans

def _van_out(van: Van, driver_name: str | None = None) -> VanOut:
    today = date.today()
    return VanOut(
        id=van.id,
        reg_number=van.reg_number,
        sts_id=van.sts_id,
        driver_id=van.driver_id,
        capacity_kg=float(van.capacity_kg),
        current_load_kg=float(van.current_load_kg),
        load_pct=van.load_pct,
        available_kg=van.available_kg,
        status=van.status,
        trips_today=van.trips_today if van.trips_date == today else 0,
        trips_remaining=van.trips_remaining(today),
        fuel_per_km_empty=van.fuel_per_km_empty,
        fuel_per_km_full=van.fuel_per_km_full,
        lat=float(van.lat) if van.lat is not None else None,
        lng=float(van.lng) if van.lng is not None else None,
        driver_name=driver_name,
    )


@router.get("/vans", response_model=list[VanOut])
async def list_vans(user: CurrentUser, db: DbSession, sts_id: uuid.UUID | None = None) -> list[VanOut]:
    stmt = visibility_filter(
        select(Van, User.full_name).outerjoin(User, User.id == Van.driver_id), user, Van
    )
    if sts_id:
        stmt = stmt.where(Van.sts_id == sts_id)
    rows = (await db.execute(stmt.order_by(Van.reg_number))).all()
    return [_van_out(v, name) for v, name in rows]


@router.post("/vans", response_model=VanOut, status_code=status.HTTP_201_CREATED)
async def create_van(payload: VanCreate, user: AdminOrAreaHead, db: DbSession) -> VanOut:
    # Rule: "when someone creates a van, it must belong to a valid STS".
    sts = await db.get(STS, payload.sts_id)
    if sts is None:
        raise ValidationError(
            "A van must belong to a valid transfer station",
            details={"field": "sts_id", "value": str(payload.sts_id)},
        ) from None
    if payload.driver_id and await db.get(User, payload.driver_id) is None:
        raise ValidationError("The specified driver does not exist") from None

    van = Van(**payload.model_dump())
    db.add(van)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("A van with this registration number already exists") from None
    await db.refresh(van)
    return _van_out(van)


@router.patch("/vans/{van_id}", response_model=VanOut)
async def update_van(
    van_id: uuid.UUID, payload: VanUpdate, user: AdminOrAreaHead, db: DbSession
) -> VanOut:
    van = await db.get(Van, van_id)
    if van is None:
        raise NotFound("Van not found") from None
    if payload.sts_id and await db.get(STS, payload.sts_id) is None:
        raise ValidationError("A van must belong to a valid transfer station") from None
    _apply(van, payload)
    await db.commit()
    await db.refresh(van)
    return _van_out(van)


@router.delete("/vans/{van_id}", response_model=Message)
async def delete_van(van_id: uuid.UUID, user: AdminOnly, db: DbSession) -> Message:
    van = await db.get(Van, van_id)
    if van is None:
        raise NotFound("Van not found") from None
    await db.delete(van)
    await db.commit()
    return Message(message="Van removed")


# =========================================================== Landfills

@router.get("/landfills", response_model=list[LandfillOut])
async def list_landfills(user: CurrentUser, db: DbSession) -> list[LandfillOut]:
    stmt = visibility_filter(select(Landfill), user, Landfill).order_by(Landfill.code)
    items = (await db.execute(stmt)).scalars().all()
    return [
        LandfillOut(
            **{
                k: v
                for k, v in LandfillOut.model_validate(lf).model_dump().items()
                if k != "fill_pct"
            },
            fill_pct=lf.fill_pct,
        )
        for lf in items
    ]


@router.post("/landfills", response_model=LandfillOut, status_code=status.HTTP_201_CREATED)
async def create_landfill(payload: LandfillCreate, user: AdminOnly, db: DbSession) -> LandfillOut:
    lf = Landfill(**payload.model_dump())
    db.add(lf)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("A landfill with this name or code already exists") from None
    await db.refresh(lf)
    out = LandfillOut.model_validate(lf).model_dump()
    out["fill_pct"] = lf.fill_pct
    return LandfillOut(**out)


@router.patch("/landfills/{landfill_id}", response_model=LandfillOut)
async def update_landfill(
    landfill_id: uuid.UUID, payload: LandfillUpdate, user: AdminOnly, db: DbSession
) -> LandfillOut:
    lf = await db.get(Landfill, landfill_id)
    if lf is None:
        raise NotFound("Landfill not found") from None
    _apply(lf, payload)
    await db.commit()
    await db.refresh(lf)
    out = LandfillOut.model_validate(lf).model_dump()
    out["fill_pct"] = lf.fill_pct
    return LandfillOut(**out)


# =========================================================== Trucks

def _truck_out(truck: Truck, driver_name: str | None = None) -> TruckOut:
    today = date.today()
    return TruckOut(
        id=truck.id,
        reg_number=truck.reg_number,
        landfill_id=truck.landfill_id,
        driver_id=truck.driver_id,
        capacity_kg=float(truck.capacity_kg),
        current_load_kg=float(truck.current_load_kg),
        load_pct=truck.load_pct,
        status=truck.status,
        hours_driven_today=truck.hours_driven_today if truck.hours_date == today else 0.0,
        hours_remaining=truck.hours_remaining(today),
        fuel_per_km_empty=truck.fuel_per_km_empty,
        fuel_per_km_full=truck.fuel_per_km_full,
        avg_speed_kmph=truck.avg_speed_kmph,
        lat=float(truck.lat) if truck.lat is not None else None,
        lng=float(truck.lng) if truck.lng is not None else None,
        driver_name=driver_name,
    )


@router.get("/trucks", response_model=list[TruckOut])
async def list_trucks(
    user: CurrentUser, db: DbSession, landfill_id: uuid.UUID | None = None
) -> list[TruckOut]:
    stmt = visibility_filter(
        select(Truck, User.full_name).outerjoin(User, User.id == Truck.driver_id), user, Truck
    )
    if landfill_id:
        stmt = stmt.where(Truck.landfill_id == landfill_id)
    rows = (await db.execute(stmt.order_by(Truck.reg_number))).all()
    return [_truck_out(t, name) for t, name in rows]


@router.post("/trucks", response_model=TruckOut, status_code=status.HTTP_201_CREATED)
async def create_truck(
    payload: TruckCreate,
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.LANDFILL_MANAGER))],
    db: DbSession,
) -> TruckOut:
    # Rule: "when they add a truck, it must belong to an existing landfill".
    landfill = await db.get(Landfill, payload.landfill_id)
    if landfill is None:
        raise ValidationError(
            "A truck must belong to an existing landfill",
            details={"field": "landfill_id", "value": str(payload.landfill_id)},
        ) from None
    truck = Truck(**payload.model_dump())
    db.add(truck)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("A truck with this registration number already exists") from None
    await db.refresh(truck)
    return _truck_out(truck)


@router.patch("/trucks/{truck_id}", response_model=TruckOut)
async def update_truck(
    truck_id: uuid.UUID,
    payload: TruckUpdate,
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.LANDFILL_MANAGER))],
    db: DbSession,
) -> TruckOut:
    truck = await db.get(Truck, truck_id)
    if truck is None:
        raise NotFound("Truck not found") from None
    if payload.landfill_id and await db.get(Landfill, payload.landfill_id) is None:
        raise ValidationError("A truck must belong to an existing landfill") from None
    _apply(truck, payload)
    await db.commit()
    await db.refresh(truck)
    return _truck_out(truck)


@router.delete("/trucks/{truck_id}", response_model=Message)
async def delete_truck(truck_id: uuid.UUID, user: AdminOnly, db: DbSession) -> Message:
    truck = await db.get(Truck, truck_id)
    if truck is None:
        raise NotFound("Truck not found") from None
    await db.delete(truck)
    await db.commit()
    return Message(message="Truck removed")


# =========================================================== Users

@router.get("/users", response_model=list[UserOut])
async def list_users(
    user: AdminOrAreaHead,
    db: DbSession,
    role: UserRole | None = None,
    area_id: uuid.UUID | None = None,
    q: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
) -> list[UserOut]:
    stmt = select(User)
    if user.role == UserRole.AREA_HEAD:
        stmt = stmt.where(User.area_id == user.area_id)
    if role:
        stmt = stmt.where(User.role == role)
    if area_id:
        stmt = stmt.where(User.area_id == area_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(User.full_name).like(like) | func.lower(User.email).like(like))
    rows = (await db.execute(stmt.order_by(User.full_name).limit(limit))).scalars().all()
    return [UserOut.model_validate(u) for u in rows]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(payload: RegisterRequest, user: AdminOnly, db: DbSession) -> UserOut:
    """Administrators provision staff accounts with any role."""
    exists = (
        await db.execute(select(User.id).where(User.email == payload.email.lower()))
    ).scalar_one_or_none()
    if exists:
        raise Conflict("An account with this email already exists") from None

    new_user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        role=payload.role,
        area_id=payload.area_id,
        sts_id=payload.sts_id,
        landfill_id=payload.landfill_id,
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return UserOut.model_validate(new_user)


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID, payload: UserUpdate, user: AdminOnly, db: DbSession
) -> UserOut:
    target = await db.get(User, user_id)
    if target is None:
        raise NotFound("User not found") from None
    _apply(target, payload)
    await db.commit()
    await db.refresh(target)
    return UserOut.model_validate(target)


@router.delete("/users/{user_id}", response_model=Message)
async def deactivate_user(user_id: uuid.UUID, user: AdminOnly, db: DbSession) -> Message:
    target = await db.get(User, user_id)
    if target is None:
        raise NotFound("User not found") from None
    if target.id == user.id:
        raise Conflict("You cannot deactivate your own account") from None
    target.is_active = False
    await db.commit()
    return Message(message="Account deactivated")
