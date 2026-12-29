from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Shanghai")
NOW = datetime(2027, 2, 1, 7, 0, tzinfo=LOCAL)
STAFF = {"X-Staff-Role": "staff"}


def headers(now: datetime = NOW) -> dict[str, str]:
    return {"X-WashKit-Now": now.isoformat()}


def slot(day: int, hour: int) -> str:
    return datetime(2027, 2, day, hour, 0, tzinfo=LOCAL).isoformat()


def create(client, user_id: int, start_at: str, store_id: int = 1, vehicle_type_id: int = 1):
    return client.post(
        "/api/bookings",
        json={
            "store_id": store_id,
            "vehicle_type_id": vehicle_type_id,
            "user_id": user_id,
            "start_at": start_at,
            "payment_method": "single",
        },
        headers=headers(),
    )


def cancel(client, booking_id: int):
    return client.post(f"/api/bookings/{booking_id}/cancel", headers=headers())


def test_single_booking_success(client):
    response = create(client, 451, slot(1, 10))
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["status"] == "booked"
    assert data["payment_method"] == "single"
    assert data["price_cents"] == 3500
    assert data["store_id"] == 1
    assert cancel(client, data["id"]).status_code == 200


def test_cancel_releases_bay(client):
    ids = []
    try:
        for user_id in (452, 453, 454):
            response = create(client, user_id, slot(2, 11))
            assert response.status_code == 201, response.text
            ids.append(response.json()["id"])
        full = create(client, 455, slot(2, 11))
        assert full.status_code in (400, 409)
        assert cancel(client, ids[0]).status_code == 200
        rebooked = create(client, 455, slot(2, 11))
        assert rebooked.status_code == 201, rebooked.text
        ids.append(rebooked.json()["id"])
    finally:
        for booking_id in ids:
            cancel(client, booking_id)


def test_reschedule_moves_booking(client):
    first = create(client, 456, slot(3, 10))
    assert first.status_code == 201, first.text
    booking_id = first.json()["id"]
    second_ids = []
    try:
        moved = client.post(
            f"/api/bookings/{booking_id}/reschedule",
            json={"new_start_at": slot(3, 12)},
            headers=headers(),
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["start_at"].startswith("2027-02-03T04:00:00")
        old_slot = create(client, 457, slot(3, 10))
        assert old_slot.status_code == 201, old_slot.text
        second_ids.append(old_slot.json()["id"])
    finally:
        cancel(client, booking_id)
        for booking_id in second_ids:
            cancel(client, booking_id)


def test_price_display(client):
    response = client.get("/api/stores/1/price", params={"vehicle_type_id": 2})
    assert response.status_code == 200
    data = response.json()
    assert data["store_id"] == 1
    assert data["store_level"] == "A"
    assert data["price_cents"] == 4500
    assert data["currency"] == "CNY"


def test_admin_list(client):
    forbidden = client.get("/api/admin/bookings", params={"store_id": 1})
    assert forbidden.status_code == 403
    response = client.get("/api/admin/bookings", params={"store_id": 1, "limit": 5}, headers=STAFF)
    assert response.status_code == 200
    data = response.json()
    assert data["limit"] == 5
    assert data["total"] >= 1
    assert all(item["store_id"] == 1 for item in data["items"])
