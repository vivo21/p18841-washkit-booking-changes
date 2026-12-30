from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Shanghai")
NOW = datetime(2027, 2, 1, 7, 0, tzinfo=LOCAL)


def clock_headers() -> dict[str, str]:
    return {"X-WashKit-Now": NOW.isoformat()}


def test_card_booking_deducts_by_vehicle_type(client):
    response = client.post(
        "/api/bookings",
        json={
            "store_id": 1,
            "vehicle_type_id": 2,
            "user_id": 401,
            "start_at": "2027-02-05T10:00:00+08:00",
            "payment_method": "card",
            "card_id": 1901,
        },
        headers=clock_headers(),
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["payment_method"] == "card"
    assert data["deduct_times"] == 2.0
    assert data["peak_extra_times"] == 0.0
    cancel = client.post(f"/api/bookings/{data['id']}/cancel", headers=clock_headers())
    assert cancel.status_code == 200, cancel.text


def test_peak_extra_is_server_computed(client):
    response = client.post(
        "/api/bookings",
        json={
            "store_id": 1,
            "vehicle_type_id": 1,
            "user_id": 402,
            "start_at": "2027-02-06T10:00:00+08:00",
            "payment_method": "card",
            "card_id": 1902,
        },
        headers=clock_headers(),
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["base_deduct_times"] == 1.0
    assert data["peak_extra_times"] == 1.0
    assert data["deduct_times"] == 2.0
    cancel = client.post(f"/api/bookings/{data['id']}/cancel", headers=clock_headers())
    assert cancel.status_code == 200, cancel.text
