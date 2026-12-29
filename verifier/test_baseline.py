from datetime import datetime, timedelta, timezone

from conftest import LOCAL


def test_baseline_single_booking_success(api, helpers):
    response = api.post("/api/bookings", json=helpers.single(451, helpers.slot(2027, 2, 1, 10)))
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["status"] == "booked"
    assert data["payment_method"] == "single"
    assert data["price_cents"] == 3500
    assert data["store_id"] == 1
    assert data["user_id"] == 451
    expected_start = datetime(2027, 2, 1, 10, 0, tzinfo=LOCAL).astimezone(timezone.utc)
    assert helpers.parse_time(data["start_at"]) == expected_start
    cancelled = api.post(f"/api/bookings/{data['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text


def test_baseline_cancel_releases_bay(api, helpers):
    start_at = helpers.slot(2027, 2, 1, 11)
    created = []
    for user_id in (452, 453, 454):
        response = api.post("/api/bookings", json=helpers.single(user_id, start_at))
        assert response.status_code == 201, response.text
        created.append(response.json()["id"])
    full = api.post("/api/bookings", json=helpers.single(455, start_at))
    assert full.status_code in (400, 409), full.text
    assert api.post(f"/api/bookings/{created[0]}/cancel").status_code == 200
    rebooked = api.post("/api/bookings", json=helpers.single(455, start_at))
    assert rebooked.status_code == 201, rebooked.text
    created.append(rebooked.json()["id"])
    for booking_id in created:
        api.post(f"/api/bookings/{booking_id}/cancel")


def test_baseline_reschedule_moves_booking(api, helpers):
    first = api.post("/api/bookings", json=helpers.single(456, helpers.slot(2027, 2, 1, 12)))
    assert first.status_code == 201, first.text
    booking_id = first.json()["id"]
    moved = api.post(
        f"/api/bookings/{booking_id}/reschedule",
        json={"new_start_at": helpers.slot(2027, 2, 1, 14)},
    )
    assert moved.status_code == 200, moved.text
    expected = datetime(2027, 2, 1, 14, 0, tzinfo=LOCAL).astimezone(timezone.utc)
    assert helpers.parse_time(moved.json()["start_at"]) == expected
    assert helpers.parse_time(moved.json()["end_at"]) == expected + timedelta(hours=1)
    old_slot = api.post("/api/bookings", json=helpers.single(457, helpers.slot(2027, 2, 1, 12)))
    assert old_slot.status_code == 201, old_slot.text
    api.post(f"/api/bookings/{booking_id}/cancel")
    api.post(f"/api/bookings/{old_slot.json()['id']}/cancel")


def test_baseline_price_display(api):
    for store_id, level in ((1, "A"), (5, "B")):
        response = api.get(f"/api/stores/{store_id}/price", params={"vehicle_type_id": 1})
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["store_id"] == store_id
        assert data["store_level"] == level
        assert data["price_cents"] == 3500
        assert data["currency"] == "CNY"
    suv = api.get("/api/stores/1/price", params={"vehicle_type_id": 2})
    assert suv.status_code == 200
    assert suv.json()["price_cents"] == 4500


def test_baseline_admin_list(api, helpers):
    forbidden = api.get("/api/admin/bookings", params={"store_id": 1})
    assert forbidden.status_code == 403
    response = api.get("/api/admin/bookings", params={"store_id": 1, "limit": 5}, headers=helpers.STAFF)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["limit"] == 5
    assert data["total"] >= 1
    assert len(data["items"]) == min(5, data["total"])
    assert all(item["store_id"] == 1 for item in data["items"])
    assert all("status" in item for item in data["items"])
