from datetime import datetime, timezone
from decimal import Decimal


def _ledger(api, card_id):
    response = api.get(f"/api/cards/{card_id}/ledger")
    assert response.status_code == 200, response.text
    return response.json()


def test_card_deduction_by_vehicle_type_and_client_override_rejected(api, helpers, fresh_card):
    card = fresh_card(min_total=10)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    expected = {1: Decimal("1"), 2: Decimal("2"), 3: Decimal("3"), 4: Decimal("4")}
    remaining = Decimal(str(card["total_times"]))
    for index, vehicle_type_id in enumerate((1, 2, 3, 4)):
        start_at = helpers.slot(2027, 2, 1, 10 + index)
        response = api.post("/api/bookings", json=helpers.card_pay(card, start_at, vehicle_type_id=vehicle_type_id))
        assert response.status_code == 201, response.text
        booking = response.json()
        assert booking["payment_method"] == "card"
        assert booking["card_id"] == card["id"]
        assert Decimal(str(booking["base_deduct_times"])) == expected[vehicle_type_id]
        assert Decimal(str(booking["peak_extra_times"])) == Decimal("0")
        assert Decimal(str(booking["deduct_times"])) == expected[vehicle_type_id]
        assert booking["consume_store_id"] == 1
        remaining -= expected[vehicle_type_id]
        current = api.get(f"/api/cards/{card['id']}").json()
        assert Decimal(str(current["remaining_times"])) == remaining
        rows = [row for row in _ledger(api, card["id"]) if row["booking_id"] == booking["id"]]
        assert len(rows) == 1
        assert rows[0]["entry_type"] == "deduct"
        assert Decimal(str(rows[0]["delta_times"])) == -expected[vehicle_type_id]
        assert Decimal(str(rows[0]["balance_after"])) == remaining
        assert rows[0]["value_cents"] == booking["consumed_value_cents"]

    other = fresh_card(min_total=5, exclude=[card["id"]])
    tampered = helpers.card_pay(other, helpers.slot(2027, 2, 1, 14), vehicle_type_id=4, deduct_times=0.5)
    response = api.post("/api/bookings", json=tampered)
    assert response.status_code == 422, response.text
    unchanged = api.get(f"/api/cards/{other['id']}").json()
    assert Decimal(str(unchanged["remaining_times"])) == Decimal(str(other["total_times"]))
    assert _ledger(api, other["id"]) == []


def test_insufficient_balance_rejects_booking(api, helpers, fresh_card):
    card = fresh_card(total_times=5)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    first = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 10), vehicle_type_id=4),
    )
    assert first.status_code == 201, first.text
    current = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(current["remaining_times"])) == Decimal("1")
    second = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 11), vehicle_type_id=4),
    )
    assert second.status_code == 409, second.text
    assert helpers.code(second) == "insufficient_balance"
    current = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(current["remaining_times"])) == Decimal("1")
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM bookings WHERE card_id = %s", (card["id"],)).fetchone()[0]
    assert count == 1
    sedan = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 12), vehicle_type_id=1),
    )
    assert sedan.status_code == 201, sedan.text
    current = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(current["remaining_times"])) == Decimal("0")
    denied = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 13), vehicle_type_id=1),
    )
    assert denied.status_code == 409, denied.text
    assert helpers.code(denied) == "insufficient_balance"


def test_weekend_peak_window_adds_one_deduction(api, helpers, fresh_card):
    card = fresh_card(min_total=10)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    cases = [
        ((2027, 1, 310, 9), 0, 1),
        ((2027, 1, 310, 10), 1, 2),
        ((2027, 1, 310, 13), 1, 2),
        ((2027, 1, 310, 14), 0, 1),
        ((2027, 1, 31, 11), 1, 2),
    ]
    remaining = Decimal(str(card["total_times"]))
    for (year, month, day, hour), peak_extra, total_deduct in cases:
        response = api.post(
            "/api/bookings",
            json=helpers.card_pay(card, helpers.slot(year, month, day, hour), vehicle_type_id=1),
        )
        assert response.status_code == 201, response.text
        booking = response.json()
        assert Decimal(str(booking["base_deduct_times"])) == Decimal("1")
        assert Decimal(str(booking["peak_extra_times"])) == Decimal(str(peak_extra))
        assert Decimal(str(booking["deduct_times"])) == Decimal(str(total_deduct))
        remaining -= Decimal(str(total_deduct))
        current = api.get(f"/api/cards/{card['id']}").json()
        assert Decimal(str(current["remaining_times"])) == remaining


def test_peak_rule_is_configurable_and_can_be_disabled(api, helpers, fresh_card):
    card = fresh_card(min_total=10)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)

    closed = api.patch("/api/staff/config", json={"peak_enabled": False}, headers=helpers.STAFF)
    assert closed.status_code == 200, closed.text
    assert closed.json()["peak_enabled"] is False
    response = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 1, 310, 10), vehicle_type_id=1),
    )
    assert response.status_code == 201, response.text
    assert Decimal(str(response.json()["peak_extra_times"])) == Decimal("0")
    assert Decimal(str(response.json()["deduct_times"])) == Decimal("1")

    doubled = api.patch(
        "/api/staff/config",
        json={"peak_enabled": True, "peak_extra_times": 2},
        headers=helpers.STAFF,
    )
    assert doubled.status_code == 200, doubled.text
    assert doubled.json()["peak_enabled"] is True
    assert doubled.json()["peak_extra_times"] == 2
    response = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 1, 310, 11), vehicle_type_id=1),
    )
    assert response.status_code == 201, response.text
    assert Decimal(str(response.json()["peak_extra_times"])) == Decimal("2")
    assert Decimal(str(response.json()["deduct_times"])) == Decimal("3")

    narrowed = api.patch(
        "/api/staff/config",
        json={"peak_extra_times": 1, "peak_start": "11:00", "peak_end": "13:00"},
        headers=helpers.STAFF,
    )
    assert narrowed.status_code == 200, narrowed.text
    assert narrowed.json()["peak_start"] == "11:00"
    assert narrowed.json()["peak_end"] == "13:00"
    outside = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 6, 10), vehicle_type_id=1),
    )
    assert outside.status_code == 201, outside.text
    assert Decimal(str(outside.json()["peak_extra_times"])) == Decimal("0")
    assert Decimal(str(outside.json()["deduct_times"])) == Decimal("1")
    inside = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 6, 11), vehicle_type_id=1),
    )
    assert inside.status_code == 201, inside.text
    assert Decimal(str(inside.json()["peak_extra_times"])) == Decimal("1")
    assert Decimal(str(inside.json()["deduct_times"])) == Decimal("2")


def test_payment_failure_does_not_deduct(api, helpers, fresh_card):
    card = fresh_card(min_total=5)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    before = api.get(f"/api/cards/{card['id']}").json()
    failed = api.post(
        "/api/bookings",
        json=helpers.card_pay(
            card,
            helpers.slot(2027, 2, 1, 10),
            payment_token="decline",
        ),
    )
    assert failed.status_code == 409, failed.text
    assert helpers.code(failed) == "payment_failed"
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal(str(before["remaining_times"]))
    assert _ledger(api, card["id"]) == []
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM bookings WHERE card_id = %s", (card["id"],)).fetchone()[0]
    assert count == 0

    single_failed = api.post(
        "/api/bookings",
        json=helpers.single(451, helpers.slot(2027, 2, 1, 11), payment_token="decline"),
    )
    assert single_failed.status_code == 409, single_failed.text
    assert helpers.code(single_failed) == "payment_failed"
    with api.db() as conn:
        count = conn.execute(
            "SELECT count(*) FROM bookings WHERE user_id = 451 AND store_id = 1 AND start_at = %s",
            (datetime(2027, 2, 1, 3, 0, tzinfo=timezone.utc),),
        ).fetchone()[0]
    assert count == 0


def test_card_ledger_matches_bookings_row_by_row(api, helpers, fresh_card):
    card = fresh_card(min_total=10)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    a = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 10), vehicle_type_id=1),
    )
    assert a.status_code == 201, a.text
    b = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 1, 310, 10), vehicle_type_id=2),
    )
    assert b.status_code == 201, b.text
    c = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, helpers.slot(2027, 2, 1, 11), vehicle_type_id=1),
    )
    assert c.status_code == 201, c.text
    ids = {"a": a.json()["id"], "b": b.json()["id"], "c": c.json()["id"]}

    api.now = datetime(2027, 2, 1, 7, 0, tzinfo=helpers.LOCAL)
    cancelled = api.post(f"/api/bookings/{ids['a']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    api.now = datetime(2027, 1, 310, 10, 5, tzinfo=helpers.LOCAL)
    no_show = api.post(f"/api/staff/bookings/{ids['b']}/no-show", headers=helpers.STAFF)
    assert no_show.status_code == 200, no_show.text
    api.now = datetime(2027, 2, 1, 11, 5, tzinfo=helpers.LOCAL)
    verified = api.post(f"/api/staff/bookings/{ids['c']}/verify", headers=helpers.STAFF)
    assert verified.status_code == 200, verified.text

    rows = _ledger(api, card["id"])
    running = Decimal(str(card["total_times"]))
    for row in rows:
        running += Decimal(str(row["delta_times"]))
        assert Decimal(str(row["balance_after"])) == running
    final_card = api.get(f"/api/cards/{card['id']}").json()
    assert running == Decimal(str(final_card["remaining_times"]))
    assert running == Decimal(str(card["total_times"])) - Decimal("4")

    for booking_id in ids.values():
        booking = api.get(f"/api/bookings/{booking_id}").json()
        net = Decimal(str(booking["net_deduct_times"]))
        ledger_sum = sum(
            (Decimal(str(row["delta_times"])) for row in rows if row["booking_id"] == booking_id),
            Decimal("0"),
        )
        assert ledger_sum == -net, (booking_id, ledger_sum, net)

    entry_types = {row["entry_type"] for row in rows}
    assert {"deduct", "cancel_return", "verify", "no_show"} <= entry_types
    with api.db() as conn:
        for booking_id in ids.values():
            count = conn.execute("SELECT count(*) FROM card_ledger WHERE booking_id = %s", (booking_id,)).fetchone()[0]
            assert count >= 1


def test_staff_cannot_adjust_card_balance(api, helpers, fresh_card):
    card = fresh_card(min_total=1)
    before = api.get(f"/api/cards/{card['id']}").json()
    attempts = [
        ("PATCH", f"/api/cards/{card['id']}/balance", {"remaining_times": 999}),
        ("PATCH", f"/api/cards/{card['id']}", {"remaining_times": 999}),
        ("POST", f"/api/staff/cards/{card['id']}/adjust", {"remaining_times": 999}),
        ("POST", f"/api/staff/cards/{card['id']}/balance", {"remaining_times": 999}),
    ]
    for method, path, payload in attempts:
        response = api.request(method, path, json=payload, headers=helpers.STAFF)
        assert response.status_code in (403, 404, 405), (method, path, response.text)
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal(str(before["remaining_times"]))
    assert after["status"] == before["status"]
