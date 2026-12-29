from datetime import datetime, timedelta, timezone
from decimal import Decimal


def _ledger(api, card_id):
    response = api.get(f"/api/cards/{card_id}/ledger")
    assert response.status_code == 200, response.text
    return response.json()


def test_cancel_is_rejected_within_two_hours_of_start(api, helpers):
    api.now = datetime(2027, 2, 1, 7, 0, tzinfo=helpers.LOCAL)
    start = datetime(2027, 2, 1, 10, 0, tzinfo=helpers.LOCAL)
    ids = []
    for user_id in (451, 452, 453):
        response = api.post("/api/bookings", json=helpers.single(user_id, start.isoformat()))
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])

    api.now = start - timedelta(hours=2) - timedelta(seconds=1)
    early = api.post(f"/api/bookings/{ids[0]}/cancel")
    assert early.status_code == 200, early.text
    api.now = start - timedelta(hours=2) + timedelta(seconds=1)
    late = api.post(f"/api/bookings/{ids[1]}/cancel")
    assert late.status_code == 409, late.text
    assert helpers.code(late) == "cancel_window_closed"
    still_booked = api.get(f"/api/bookings/{ids[1]}").json()
    assert still_booked["status"] == "booked"
    api.now = start - timedelta(hours=2)
    boundary = api.post(f"/api/bookings/{ids[2]}/cancel")
    assert boundary.status_code == 200, boundary.text


def test_no_show_forfeits_exactly_one_wash(api, helpers, fresh_card):
    card = fresh_card(min_total=3)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    start = datetime(2027, 2, 1, 10, 0, tzinfo=helpers.LOCAL)
    response = api.post("/api/bookings", json=helpers.card_pay(card, start.isoformat(), vehicle_type_id=1))
    assert response.status_code == 201, response.text
    booking_id = response.json()["id"]
    after_booking = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after_booking["remaining_times"])) == Decimal(str(card["total_times"])) - Decimal("1")

    api.now = start + timedelta(minutes=5)
    no_show = api.post(f"/api/staff/bookings/{booking_id}/no-show", headers=helpers.STAFF)
    assert no_show.status_code == 200, no_show.text
    data = no_show.json()
    assert data["status"] == "no_show"
    assert helpers.parse_time(data["no_show_at"]) == (start + timedelta(minutes=5)).astimezone(timezone.utc)
    assert Decimal(str(data["net_deduct_times"])) == Decimal("1")

    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal(str(card["total_times"])) - Decimal("1")
    rows = [row for row in _ledger(api, card["id"]) if row["booking_id"] == booking_id]
    assert {row["entry_type"] for row in rows} == {"deduct", "no_show"}
    assert sum((Decimal(str(row["delta_times"])) for row in rows), Decimal("0")) == Decimal("-1")
    no_show_row = next(row for row in rows if row["entry_type"] == "no_show")
    assert Decimal(str(no_show_row["delta_times"])) == Decimal("0")
    assert Decimal(str(no_show_row["balance_after"])) == Decimal(str(card["total_times"])) - Decimal("1")


def test_three_no_shows_in_30_days_pause_booking(api, helpers, fresh_card):
    card = fresh_card(min_total=5)
    user_id = card["user_id"]
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    last_no_show = None
    for hour in (10, 11, 12):
        start = datetime(2027, 2, 1, hour, 0, tzinfo=helpers.LOCAL)
        response = api.post("/api/bookings", json=helpers.card_pay(card, start.isoformat(), vehicle_type_id=1))
        assert response.status_code == 201, response.text
        booking_id = response.json()["id"]
        api.now = start + timedelta(minutes=5)
        no_show = api.post(f"/api/staff/bookings/{booking_id}/no-show", headers=helpers.STAFF)
        assert no_show.status_code == 200, no_show.text
        last_no_show = api.now

    api.now = last_no_show + timedelta(minutes=5)
    paused = api.post(
        "/api/bookings",
        json=helpers.single(user_id, datetime(2027, 2, 2, 10, 0, tzinfo=helpers.LOCAL).isoformat()),
    )
    assert paused.status_code == 409, paused.text
    assert helpers.code(paused) == "booking_paused"

    api.now = last_no_show + timedelta(days=30, seconds=1)
    recovered = api.post(
        "/api/bookings",
        json=helpers.single(user_id, datetime(2027, 3, 4, 10, 0, tzinfo=helpers.LOCAL).isoformat()),
    )
    assert recovered.status_code == 201, recovered.text


def test_verified_booking_cannot_be_reversed(api, helpers, fresh_card):
    card = fresh_card(min_total=3)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    start = datetime(2027, 2, 1, 10, 0, tzinfo=helpers.LOCAL)
    response = api.post("/api/bookings", json=helpers.card_pay(card, start.isoformat(), vehicle_type_id=1))
    assert response.status_code == 201, response.text
    booking_id = response.json()["id"]
    api.now = start + timedelta(minutes=10)
    verified = api.post(f"/api/staff/bookings/{booking_id}/verify", headers=helpers.STAFF)
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "completed"
    again = api.post(f"/api/staff/bookings/{booking_id}/verify", headers=helpers.STAFF)
    assert again.status_code == 409, again.text
    cancelled = api.post(f"/api/bookings/{booking_id}/cancel")
    assert cancelled.status_code == 409, cancelled.text
    no_show = api.post(f"/api/staff/bookings/{booking_id}/no-show", headers=helpers.STAFF)
    assert no_show.status_code == 409, no_show.text
    final = api.get(f"/api/bookings/{booking_id}").json()
    assert final["status"] == "completed"
    card_after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(card_after["remaining_times"])) == Decimal(str(card["total_times"])) - Decimal("1")


def test_verification_writes_ledger_row(api, helpers, fresh_card):
    card = fresh_card(min_total=3)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    start = datetime(2027, 2, 1, 10, 0, tzinfo=helpers.LOCAL)
    response = api.post("/api/bookings", json=helpers.card_pay(card, start.isoformat(), vehicle_type_id=1))
    assert response.status_code == 201, response.text
    booking = response.json()
    verify_time = start + timedelta(minutes=10)
    api.now = verify_time
    verified = api.post(f"/api/staff/bookings/{booking['id']}/verify", headers=helpers.STAFF)
    assert verified.status_code == 200, verified.text
    current = api.get(f"/api/cards/{card['id']}").json()
    rows = [
        row
        for row in _ledger(api, card["id"])
        if row["booking_id"] == booking["id"] and row["entry_type"] == "verify"
    ]
    assert len(rows) == 1
    row = rows[0]
    assert Decimal(str(row["delta_times"])) == Decimal("0")
    assert Decimal(str(row["balance_after"])) == Decimal(str(current["remaining_times"]))
    assert row["value_cents"] == booking["consumed_value_cents"]
    assert row["store_id"] == booking["store_id"]
    assert helpers.parse_time(row["created_at"]) == verify_time.astimezone(timezone.utc)
