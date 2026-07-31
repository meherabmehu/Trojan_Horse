"""End-to-end workflow: House -> Van -> STS -> Truck -> Landfill.

This module walks the exact journey the problem statement describes and
asserts that every rule holds along the way.
"""
from __future__ import annotations

import pytest

from tests.conftest import auth, login


async def tokens(client):
    return {
        "admin": await login(client, "admin@test.gov"),
        "owner": await login(client, "owner1@test.gov"),
        "driver": await login(client, "driver@test.gov"),
        "sts": await login(client, "sts@test.gov"),
        "landfill": await login(client, "landfill@test.gov"),
    }


# =========================================== Chapter 2: House to STS

async def test_house_owner_can_request_a_pickup(client, city):
    t = await tokens(client)
    r = await client.post(
        "/pickup-requests",
        headers=auth(t["owner"]),
        json={"est_kg": 12.5, "category": "ORGANIC", "note": "Two bags at the gate"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "PENDING"
    assert body["est_kg"] == 12.5


async def test_a_house_cannot_have_two_open_requests(client, city):
    t = await tokens(client)
    await client.post("/pickup-requests", headers=auth(t["owner"]), json={"est_kg": 10})
    second = await client.post(
        "/pickup-requests", headers=auth(t["owner"]), json={"est_kg": 8}
    )
    assert second.status_code == 409
    assert second.json()["code"] == "DUPLICATE_REQUEST"


async def test_request_appears_in_the_driver_queue_for_that_area(client, city):
    """'That request should appear to van drivers in the same area.'"""
    t = await tokens(client)
    await client.post("/pickup-requests", headers=auth(t["owner"]), json={"est_kg": 15})
    r = await client.get("/driver/queue", headers=auth(t["driver"]))
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) >= 1
    first = body["items"][0]
    assert first["house_code"] == "TW-H001"
    assert first["sequence"] == 1
    assert first["reason"], "the queue must explain its ordering to the driver"
    assert body["van"]["trips_remaining"] == 2


async def test_driver_can_collect_and_the_van_load_rises(client, city):
    t = await tokens(client)
    await client.post("/pickup-requests", headers=auth(t["owner"]), json={"est_kg": 20})
    queue = (await client.get("/driver/queue", headers=auth(t["driver"]))).json()
    item = queue["items"][0]

    trip = await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    assert trip.status_code == 201
    trip_id = trip.json()["id"]

    r = await client.post(
        f"/van-trips/{trip_id}/collect",
        headers=auth(t["driver"]),
        json={"house_id": item["house_id"], "logged_kg": 18.0, "request_id": item["id"]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["van_load_kg"] == 18.0
    assert body["remaining_capacity_kg"] == 482.0
    assert body["collection"]["logged_kg"] == 18.0


async def test_collection_notifies_the_house_owner_immediately(client, city):
    """'The house owner gets a notification confirming the pickup.'"""
    t = await tokens(client)
    await client.post("/pickup-requests", headers=auth(t["owner"]), json={"est_kg": 20})
    queue = (await client.get("/driver/queue", headers=auth(t["driver"]))).json()
    item = queue["items"][0]
    trip_id = (
        await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    ).json()["id"]
    await client.post(
        f"/van-trips/{trip_id}/collect",
        headers=auth(t["driver"]),
        json={"house_id": item["house_id"], "logged_kg": 18.0, "request_id": item["id"]},
    )

    notes = await client.get("/notifications", headers=auth(t["owner"]))
    assert notes.status_code == 200
    titles = [n["title"] for n in notes.json()]
    assert "Waste collected" in titles


async def test_van_refuses_a_load_beyond_its_capacity(client, city):
    """'Each van has a maximum capacity. Once it's full, it can't collect more.'"""
    t = await tokens(client)
    trip_id = (
        await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    ).json()["id"]
    house_id = city["houses"][0].id

    ok = await client.post(
        f"/van-trips/{trip_id}/collect",
        headers=auth(t["driver"]),
        json={"house_id": str(house_id), "logged_kg": 480},
    )
    assert ok.status_code == 200

    over = await client.post(
        f"/van-trips/{trip_id}/collect",
        headers=auth(t["driver"]),
        json={"house_id": str(city["houses"][1].id), "logged_kg": 50},
    )
    assert over.status_code == 409
    assert over.json()["code"] == "VAN_OVER_CAPACITY"
    assert over.json()["details"]["available_kg"] == 20.0


async def test_van_is_limited_to_two_trips_per_day(client, city):
    """'Each van can make only two trips per day — no exceptions.'"""
    t = await tokens(client)
    house_id = str(city["houses"][0].id)

    for _ in range(2):
        trip = await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
        assert trip.status_code == 201
        tid = trip.json()["id"]
        await client.post(
            f"/van-trips/{tid}/collect",
            headers=auth(t["driver"]),
            json={"house_id": house_id, "logged_kg": 25},
        )
        await client.post(f"/van-trips/{tid}/return", headers=auth(t["driver"]))
        await client.post(
            f"/van-trips/{tid}/confirm", headers=auth(t["sts"]), json={"confirmed_kg": 25}
        )

    third = await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    assert third.status_code == 409
    assert third.json()["code"] == "TRIP_LIMIT_REACHED"


# =========================================== Reconciliation & flagging

async def test_matching_weights_confirm_cleanly(client, city):
    t = await tokens(client)
    tid = (
        await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    ).json()["id"]
    await client.post(
        f"/van-trips/{tid}/collect",
        headers=auth(t["driver"]),
        json={"house_id": str(city["houses"][0].id), "logged_kg": 100},
    )
    await client.post(f"/van-trips/{tid}/return", headers=auth(t["driver"]))

    r = await client.post(
        f"/van-trips/{tid}/confirm", headers=auth(t["sts"]), json={"confirmed_kg": 99}
    )
    assert r.status_code == 200
    assert r.json()["flagged"] is False
    assert r.json()["trip"]["status"] == "CONFIRMED"


async def test_a_large_weight_difference_is_flagged(client, city):
    """'If there's a difference … the manager can flag it.'"""
    t = await tokens(client)
    tid = (
        await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    ).json()["id"]
    await client.post(
        f"/van-trips/{tid}/collect",
        headers=auth(t["driver"]),
        json={"house_id": str(city["houses"][0].id), "logged_kg": 100},
    )
    await client.post(f"/van-trips/{tid}/return", headers=auth(t["driver"]))

    r = await client.post(
        f"/van-trips/{tid}/confirm", headers=auth(t["sts"]), json={"confirmed_kg": 70}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["flagged"] is True
    assert body["anomaly_id"]
    assert body["trip"]["status"] == "FLAGGED"
    assert body["trip"]["variance_kg"] == -30.0

    anomalies = await client.get("/anomalies", headers=auth(t["admin"]))
    types = [a["type"] for a in anomalies.json()]
    assert "WEIGHT_VARIANCE" in types


async def test_confirmed_weight_enters_the_station_not_the_declared_one(client, city):
    t = await tokens(client)
    tid = (
        await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    ).json()["id"]
    await client.post(
        f"/van-trips/{tid}/collect",
        headers=auth(t["driver"]),
        json={"house_id": str(city["houses"][0].id), "logged_kg": 200},
    )
    await client.post(f"/van-trips/{tid}/return", headers=auth(t["driver"]))
    await client.post(
        f"/van-trips/{tid}/confirm", headers=auth(t["sts"]), json={"confirmed_kg": 180}
    )

    live = await client.get("/sts/live", headers=auth(t["sts"]))
    assert live.json()["current_load_kg"] == 180.0


# =========================================== Chapter 3: the control room

async def test_control_room_reports_the_live_picture(client, city):
    t = await tokens(client)
    await client.post("/pickup-requests", headers=auth(t["owner"]), json={"est_kg": 10})
    await client.post("/van-trips/start", headers=auth(t["driver"]), json={})

    r = await client.get("/sts/dashboard", headers=auth(t["sts"]))
    assert r.status_code == 200
    body = r.json()
    assert body["station"]["waiting_houses"] >= 1
    assert body["station"]["vans_collecting"] >= 1
    assert body["vans"], "the van board must list the station's vans"
    assert body["waiting"], "waiting houses must be listed"
    assert "fill_pct" in body["station"]


# =========================================== Chapter 4: STS to landfill

async def _fill_station(client, t, city, kg=4200):
    """Load the station close to its 5 000 kg capacity."""
    tid = (
        await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    ).json()["id"]
    await client.post(
        f"/van-trips/{tid}/collect",
        headers=auth(t["driver"]),
        json={"house_id": str(city["houses"][0].id), "logged_kg": 450},
    )
    await client.post(f"/van-trips/{tid}/return", headers=auth(t["driver"]))
    await client.post(
        f"/van-trips/{tid}/confirm", headers=auth(t["sts"]), json={"confirmed_kg": kg}
    )


async def test_sts_manager_can_request_a_truck(client, city):
    t = await tokens(client)
    await _fill_station(client, t, city)
    r = await client.post("/truck-requests", headers=auth(t["sts"]), json={})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "PENDING"
    assert body["pending_kg"] > 0
    assert body["sts_fill_pct"] > 80


async def test_a_station_cannot_raise_two_open_truck_requests(client, city):
    t = await tokens(client)
    await _fill_station(client, t, city)
    await client.post("/truck-requests", headers=auth(t["sts"]), json={})
    dup = await client.post("/truck-requests", headers=auth(t["sts"]), json={})
    assert dup.status_code == 409


async def test_recommender_ranks_trucks_with_reasons(client, city):
    t = await tokens(client)
    await _fill_station(client, t, city)
    req = (await client.post("/truck-requests", headers=auth(t["sts"]), json={})).json()

    r = await client.get(
        f"/dispatch/suggest?request_id={req['id']}&explain=false",
        headers=auth(t["landfill"]),
    )
    assert r.status_code == 200
    body = r.json()
    assert body["candidates"], "at least one eligible truck is expected"
    top = body["candidates"][0]
    assert top["rank"] == 1
    assert top["recommended"] is True
    assert top["reasons"]
    assert top["fuel_per_tonne"] > 0
    assert top["hours_remaining"] <= 8.0
    # Ranking must be monotonic in score.
    scores = [c["score"] for c in body["candidates"]]
    assert scores == sorted(scores, reverse=True)


async def test_full_dispatch_chain_is_logged_end_to_end(client, city):
    """Arrival, amount loaded, departure — then entry, received, exit."""
    t = await tokens(client)
    await _fill_station(client, t, city)
    req = (await client.post("/truck-requests", headers=auth(t["sts"]), json={})).json()
    sug = (
        await client.get(
            f"/dispatch/suggest?request_id={req['id']}&explain=false",
            headers=auth(t["landfill"]),
        )
    ).json()
    truck_id = sug["candidates"][0]["truck_id"]

    trip = await client.post(
        "/dispatch",
        headers=auth(t["landfill"]),
        json={"truck_id": truck_id, "truck_request_id": req["id"]},
    )
    assert trip.status_code == 201
    tid = trip.json()["id"]
    assert trip.json()["status"] == "DISPATCHED"

    steps = [
        ("arrive-sts", None, "AT_STS"),
        ("load", {"amount_kg": 1500}, "LOADED"),
        ("depart-sts", None, "DEPARTED_STS"),
        ("landfill-entry", None, "AT_LANDFILL"),
        ("receive", {"amount_kg": 1490}, "RECEIVED"),
        ("exit", None, "COMPLETED"),
    ]
    for endpoint, payload, expected in steps:
        r = await client.post(
            f"/truck-trips/{tid}/{endpoint}", headers=auth(t["landfill"]), json=payload
        )
        assert r.status_code == 200, f"{endpoint} failed: {r.text}"
        body = r.json()
        status = body.get("trip", body)["status"]
        assert status == expected

    final = (
        await client.get("/truck-trips", headers=auth(t["landfill"]))
    ).json()[0]
    assert final["status"] == "COMPLETED"
    assert final["loaded_kg"] == 1500.0
    assert final["received_kg"] == 1490.0
    assert final["fuel_litres"] > 0
    assert final["arrived_sts_at"] and final["departed_sts_at"]
    assert final["entered_landfill_at"] and final["exited_landfill_at"]


async def test_loading_reduces_the_station_load(client, city):
    t = await tokens(client)
    await _fill_station(client, t, city)
    before = (await client.get("/sts/live", headers=auth(t["sts"]))).json()["current_load_kg"]

    req = (await client.post("/truck-requests", headers=auth(t["sts"]), json={})).json()
    sug = (
        await client.get(
            f"/dispatch/suggest?request_id={req['id']}&explain=false",
            headers=auth(t["landfill"]),
        )
    ).json()
    trip = (
        await client.post(
            "/dispatch",
            headers=auth(t["landfill"]),
            json={"truck_id": sug["candidates"][0]["truck_id"], "truck_request_id": req["id"]},
        )
    ).json()
    await client.post(f"/truck-trips/{trip['id']}/arrive-sts", headers=auth(t["landfill"]))
    await client.post(
        f"/truck-trips/{trip['id']}/load",
        headers=auth(t["landfill"]),
        json={"amount_kg": 1000},
    )

    after = (await client.get("/sts/live", headers=auth(t["sts"]))).json()["current_load_kg"]
    assert after == pytest.approx(before - 1000)


async def test_stage_order_is_enforced(client, city):
    """A truck cannot be received at the landfill before it has been loaded."""
    t = await tokens(client)
    await _fill_station(client, t, city)
    req = (await client.post("/truck-requests", headers=auth(t["sts"]), json={})).json()
    sug = (
        await client.get(
            f"/dispatch/suggest?request_id={req['id']}&explain=false",
            headers=auth(t["landfill"]),
        )
    ).json()
    trip = (
        await client.post(
            "/dispatch",
            headers=auth(t["landfill"]),
            json={"truck_id": sug["candidates"][0]["truck_id"], "truck_request_id": req["id"]},
        )
    ).json()

    bad = await client.post(
        f"/truck-trips/{trip['id']}/exit", headers=auth(t["landfill"])
    )
    assert bad.status_code == 409
    assert bad.json()["code"] == "INVALID_STATE_TRANSITION"


# =========================================== Chain of custody

async def test_the_custody_chain_is_complete_and_intact(client, city):
    """'Now everything is tracked. No load is lost.'"""
    t = await tokens(client)
    req = (
        await client.post(
            "/pickup-requests", headers=auth(t["owner"]), json={"est_kg": 30}
        )
    ).json()

    tid = (
        await client.post("/van-trips/start", headers=auth(t["driver"]), json={})
    ).json()["id"]
    await client.post(
        f"/van-trips/{tid}/collect",
        headers=auth(t["driver"]),
        json={
            "house_id": str(city["houses"][0].id),
            "logged_kg": 28.0,
            "request_id": req["id"],
        },
    )

    chain = await client.get(f"/analytics/custody/{req['id']}", headers=auth(t["admin"]))
    assert chain.status_code == 200
    body = chain.json()
    assert body["intact"] is True
    assert body["broken_at"] is None
    stages = [e["stage"] for e in body["events"]]
    assert stages == ["HOUSE_REQUEST", "VAN_COLLECT"]
    assert body["total_kg_in"] == 28.0
    # Every link must reference its predecessor.
    assert body["events"][0]["prev_hash"] is None
    assert body["events"][1]["prev_hash"] == body["events"][0]["hash"]


# =========================================== Registry integrity rules

async def test_a_van_must_belong_to_a_valid_station(client, city):
    """'When someone creates a van, it must belong to a valid STS.'"""
    t = await tokens(client)
    r = await client.post(
        "/vans",
        headers=auth(t["admin"]),
        json={
            "reg_number": "GHOST-VAN",
            "sts_id": "00000000-0000-0000-0000-000000000000",
            "capacity_kg": 500,
        },
    )
    assert r.status_code == 422
    assert r.json()["details"]["field"] == "sts_id"


async def test_a_truck_must_belong_to_an_existing_landfill(client, city):
    """'When they add a truck, it must belong to an existing landfill.'"""
    t = await tokens(client)
    r = await client.post(
        "/trucks",
        headers=auth(t["admin"]),
        json={
            "reg_number": "GHOST-TRUCK",
            "landfill_id": "00000000-0000-0000-0000-000000000000",
            "capacity_kg": 8000,
        },
    )
    assert r.status_code == 422
    assert r.json()["details"]["field"] == "landfill_id"


async def test_valid_van_and_truck_creation_succeeds(client, city):
    t = await tokens(client)
    van = await client.post(
        "/vans",
        headers=auth(t["admin"]),
        json={
            "reg_number": "NEW-VAN-9",
            "sts_id": str(city["sts"].id),
            "capacity_kg": 700,
        },
    )
    assert van.status_code == 201
    assert van.json()["trips_remaining"] == 2

    truck = await client.post(
        "/trucks",
        headers=auth(t["admin"]),
        json={
            "reg_number": "NEW-TRK-9",
            "landfill_id": str(city["landfill"].id),
            "capacity_kg": 9000,
        },
    )
    assert truck.status_code == 201
    assert truck.json()["hours_remaining"] == 8.0
