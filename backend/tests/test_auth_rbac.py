"""Authentication and the six-role visibility fabric."""
from __future__ import annotations

import pytest

from tests.conftest import PASSWORD, auth, login


async def test_login_returns_a_token_pair(client, city):
    r = await client.post(
        "/auth/login", json={"email": "admin@test.gov", "password": PASSWORD}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["tokens"]["access_token"]
    assert body["tokens"]["refresh_token"]
    assert body["user"]["role"] == "ADMIN"


async def test_login_rejects_a_wrong_password(client, city):
    r = await client.post(
        "/auth/login", json={"email": "admin@test.gov", "password": "wrong-password"}
    )
    assert r.status_code == 401
    assert r.json()["code"] == "UNAUTHORIZED"


async def test_login_rejects_an_unknown_account(client, city):
    r = await client.post(
        "/auth/login", json={"email": "nobody@test.gov", "password": PASSWORD}
    )
    assert r.status_code == 401


async def test_password_is_never_returned(client, city):
    token = await login(client, "admin@test.gov")
    r = await client.get("/auth/me", headers=auth(token))
    assert r.status_code == 200
    assert "password" not in r.text.lower()


async def test_protected_route_requires_a_token(client, city):
    assert (await client.get("/auth/me")).status_code == 401


async def test_garbage_token_is_rejected(client, city):
    r = await client.get("/auth/me", headers=auth("not-a-real-token"))
    assert r.status_code == 401


async def test_refresh_rotates_the_token(client, city):
    r = await client.post(
        "/auth/login", json={"email": "admin@test.gov", "password": PASSWORD}
    )
    old = r.json()["tokens"]["refresh_token"]
    r2 = await client.post("/auth/refresh", json={"refresh_token": old})
    assert r2.status_code == 200
    assert r2.json()["refresh_token"] != old


async def test_reusing_a_rotated_refresh_token_is_detected(client, city):
    r = await client.post(
        "/auth/login", json={"email": "admin@test.gov", "password": PASSWORD}
    )
    old = r.json()["tokens"]["refresh_token"]
    await client.post("/auth/refresh", json={"refresh_token": old})
    replay = await client.post("/auth/refresh", json={"refresh_token": old})
    assert replay.status_code == 401
    assert "reuse" in replay.json()["message"].lower()


async def test_public_registration_cannot_grant_staff_roles(client, city):
    """A self-registering user must never be able to make themselves an admin."""
    r = await client.post(
        "/auth/register",
        json={
            "email": "attacker@test.gov",
            "password": "Password123",
            "full_name": "Opportunist",
            "role": "ADMIN",
        },
    )
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "HOUSE_OWNER"


# ------------------------------------------------------------------ RBAC

async def test_only_admins_may_create_an_area(client, city):
    driver = await login(client, "driver@test.gov")
    r = await client.post(
        "/areas",
        headers=auth(driver),
        json={"name": "Rogue Ward", "code": "RG", "center_lat": 23.7, "center_lng": 90.4},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "FORBIDDEN"


async def test_admin_may_create_an_area(client, city):
    token = await login(client, "admin@test.gov")
    r = await client.post(
        "/areas",
        headers=auth(token),
        json={"name": "New Ward", "code": "NW", "center_lat": 23.7, "center_lng": 90.4},
    )
    assert r.status_code == 201


async def test_house_owner_sees_only_their_own_house(client, city):
    token = await login(client, "owner1@test.gov")
    r = await client.get("/houses", headers=auth(token))
    assert r.status_code == 200
    codes = [h["house_code"] for h in r.json()]
    assert codes == ["TW-H001"]


async def test_admin_sees_every_house(client, city):
    token = await login(client, "admin@test.gov")
    r = await client.get("/houses", headers=auth(token))
    assert len(r.json()) == 3


async def test_driver_cannot_reach_the_admin_user_list(client, city):
    token = await login(client, "driver@test.gov")
    assert (await client.get("/users", headers=auth(token))).status_code == 403


async def test_house_owner_cannot_see_the_city_station_board(client, city):
    token = await login(client, "owner1@test.gov")
    r = await client.get("/landfill/stations", headers=auth(token))
    assert r.status_code == 403


async def test_landfill_manager_sees_only_their_own_trucks(client, city):
    token = await login(client, "landfill@test.gov")
    r = await client.get("/trucks", headers=auth(token))
    assert r.status_code == 200
    assert {t["reg_number"] for t in r.json()} == {"TEST-TRK-BIG", "TEST-TRK-SML"}


async def test_sts_manager_sees_only_their_own_station(client, city):
    token = await login(client, "sts@test.gov")
    r = await client.get("/sts", headers=auth(token))
    assert [s["code"] for s in r.json()] == ["TW-S1"]
