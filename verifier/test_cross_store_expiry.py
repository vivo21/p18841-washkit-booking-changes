from datetime import datetime, timedelta, timezone
from decimal import Decimal


def _ledger(api, card_id):
    response = api.get(f"/api/cards/{card_id}/ledger")
    assert response.status_code == 200, response.text
    return response.json()


def test_a_level_store_deducts_one(api, helpers, fresh_card):
    card = fresh_card(min_total=2)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    remaining = Decimal(str(card["total_times"]))
    for store_id, hour in ((1, 10), (2, 11)):
        response = api.post(
            "/api/bookings",
            json=helpers.card_pay(card, helpers.slot(2027, 2, 1, hour), store_id=store_id, vehicle_type_id=1),
        )
        assert response.status_code == 201, response.text
        booking = response.json()
        assert booking["consume_store_id"] == store_id
        assert Decimal(str(booking["base_deduct_times"])) == Decimal("1")
        assert Decimal(str(booking["peak_extra_times"])) == Decimal("0")
        assert Decimal(str(booking["deduct_times"])) == Decimal("1")
        assert booking["consumed_value_cents"] == helpers.ratio_cents(card["paid_cents"], 1, card["total_times"])
        remaining -= Decimal("1")
        current = api.get(f"/api/cards/{card['id']}").json()
        assert Decimal(str(current["remaining_times"])) == remaining
        rows = [row for row in _ledger(api, card["id"]) if row["booking_id"] == booking["id"]]
        assert len(rows) == 1
        assert Decimal(str(rows[0]["delta_times"])) == Decimal("-1")
        assert Decimal(str(rows[0]["balance_after"])) == remaining


def test_b_level_store_converts_by_1_5_and_rounds_to_cents(api, helpers, fresh_cards):
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    candidates = fresh_cards(min_total=5)
    chosen = None
    for candidate in candidates:
        raw = Decimal(str(candidate["paid_cents"])) * Decimal("1.5") / Decimal(str(candidate["total_times"]))
        if raw % Decimal("1") == Decimal("0.5"):
            chosen = candidate
            break
    assert chosen is not None, "seed must contain a clean card whose 1.5x conversion lands on half a cent"
    card = chosen
    raw_sedan = Decimal(str(card["paid_cents"])) * Decimal("1.5") / Decimal(str(card["total_times"]))
    remaining = Decimal(str(card["total_times"]))

    sedan = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 10), store_id=5, vehicle_type_id=1),
    )
    assert sedan.status_code == 201, sedan.text
    booking = sedan.json()
    assert Decimal(str(booking["base_deduct_times"])) == Decimal("1")
    assert Decimal(str(booking["peak_extra_times"])) == Decimal("0")
    assert Decimal(str(booking["deduct_times"])) == Decimal("1.5")
    assert booking["consumed_value_cents"] == helpers.ratio_cents(card["paid_cents"], "1.5", card["total_times"])
    assert booking["consumed_value_cents"] == int(raw_sedan) + 1
    remaining -= Decimal("1.5")
    current = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(current["remaining_times"])) == remaining

    suv = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 11), store_id=5, vehicle_type_id=2),
    )
    assert suv.status_code == 201, suv.text
    booking2 = suv.json()
    assert Decimal(str(booking2["base_deduct_times"])) == Decimal("2")
    assert Decimal(str(booking2["deduct_times"])) == Decimal("3")
    assert booking2["consumed_value_cents"] == helpers.ratio_cents(card["paid_cents"], 3, card["total_times"])
    remaining -= Decimal("3")
    current = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(current["remaining_times"])) == remaining
    rows = _ledger(api, card["id"])
    by_booking = {row["booking_id"]: row for row in rows}
    assert Decimal(str(by_booking[booking["id"]]["delta_times"])) == Decimal("-1.5")
    assert by_booking[booking["id"]]["value_cents"] == booking["consumed_value_cents"]
    assert Decimal(str(by_booking[booking2["id"]]["delta_times"])) == Decimal("-3")
    assert by_booking[booking2["id"]]["value_cents"] == booking2["consumed_value_cents"]


def test_cross_store_booking_records_original_and_consuming_store(api, helpers, fresh_card):
    card = fresh_card(min_total=3)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    home = card["home_store_id"]
    store_id = 5 if home != 5 else 6
    response = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 10), store_id=store_id, vehicle_type_id=1),
    )
    assert response.status_code == 201, response.text
    booking = response.json()
    assert booking["store_id"] == store_id
    assert booking["consume_store_id"] == store_id
    assert booking["original_store_id"] == home
    assert booking["card_home_store_id"] == home
    assert booking["card_id"] == card["id"]
    assert Decimal(str(booking["deduct_times"])) == Decimal("1.5")
    current = api.get(f"/api/cards/{card['id']}").json()
    assert current["home_store_id"] == home
    assert Decimal(str(current["remaining_times"])) == Decimal(str(card["total_times"])) - Decimal("1.5")


def test_expiring_soon_marker_uses_30_day_window(api, helpers, fresh_card):
    card = fresh_card(min_total=1)
    expires = card["expires_at"]
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)

    api.now = expires - timedelta(days=10)
    response = api.get(f"/api/cards/{card['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["expiring_soon"] is True
    assert response.json()["expired"] is False

    api.now = expires - timedelta(days=30)
    data = api.get(f"/api/cards/{card['id']}").json()
    assert data["expiring_soon"] is True
    assert data["expired"] is False

    api.now = expires - timedelta(days=31)
    data = api.get(f"/api/cards/{card['id']}").json()
    assert data["expiring_soon"] is False
    assert data["expired"] is False

    api.now = expires
    data = api.get(f"/api/cards/{card['id']}").json()
    assert data["expired"] is True
    assert data["expiring_soon"] is False

    api.now = expires + timedelta(seconds=1)
    data = api.get(f"/api/cards/{card['id']}").json()
    assert data["expired"] is True
    assert data["expiring_soon"] is False


def test_expired_card_cannot_be_booked_but_stays_queryable(api, helpers, fresh_card):
    card = fresh_card(min_total=1)
    expires = card["expires_at"]
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    api.now = expires + timedelta(days=1)
    queried = api.get(f"/api/cards/{card['id']}")
    assert queried.status_code == 200, queried.text
    data = queried.json()
    assert data["expired"] is True
    assert Decimal(str(data["remaining_times"])) == Decimal(str(card["total_times"]))
    slot = (api.now + timedelta(days=2)).astimezone(helpers.LOCAL).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    assert slot > api.now.astimezone(helpers.LOCAL)
    response = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, slot.isoformat(), store_id=1, vehicle_type_id=1),
    )
    assert response.status_code == 409, response.text
    assert helpers.code(response) == "card_expired"
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM bookings WHERE card_id = %s", (card["id"],)).fetchone()[0]
    assert count == 0
    after = api.get(f"/api/cards/{card['id']}").json()
    assert after["expired"] is True
    assert Decimal(str(after["remaining_times"])) == Decimal(str(card["total_times"]))
