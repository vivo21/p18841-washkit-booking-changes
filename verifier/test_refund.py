from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal


def _ledger(api, card_id):
    response = api.get(f"/api/cards/{card_id}/ledger")
    assert response.status_code == 200, response.text
    return response.json()


def _refund(api, card_id, key):
    return api.post(f"/api/cards/{card_id}/refund", headers={"Idempotency-Key": key})


def test_refund_remaining_times_rounded_to_cents(api, helpers, fresh_card):
    card = fresh_card(min_total=5)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    start = datetime(2027, 2, 1, 10, 0, tzinfo=helpers.LOCAL)
    booking = api.post("/api/bookings", json=helpers.card_pay(card, start.isoformat(), vehicle_type_id=1))
    assert booking.status_code == 201, booking.text
    api.now = start + timedelta(minutes=5)
    verified = api.post(f"/api/staff/bookings/{booking.json()['id']}/verify", headers=helpers.STAFF)
    assert verified.status_code == 200, verified.text
    current = api.get(f"/api/cards/{card['id']}").json()
    remaining = Decimal(str(current["remaining_times"]))
    assert remaining == Decimal(str(card["total_times"])) - Decimal("1")
    api.now = start + timedelta(minutes=10)
    expected = helpers.ratio_cents(card["paid_cents"], remaining, card["total_times"])
    response = _refund(api, card["id"], "refund-round-1")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["amount_cents"] == expected
    assert Decimal(str(data["remaining_times"])) == remaining
    assert data["paid_cents"] == card["paid_cents"]
    assert data["card_id"] == card["id"]
    assert data["status"] == "succeeded"
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal("0")
    assert after["status"] == "refunded"
    rows = _ledger(api, card["id"])
    refund_rows = [row for row in rows if row["entry_type"] == "refund"]
    assert len(refund_rows) == 1
    refund_row = refund_rows[0]
    assert Decimal(str(refund_row["delta_times"])) == -remaining
    assert Decimal(str(refund_row["balance_after"])) == Decimal("0")
    assert refund_row["value_cents"] == -expected
    assert refund_row["refund_id"] == data["id"]
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM refunds WHERE card_id = %s", (card["id"],)).fetchone()[0]
        amount = conn.execute("SELECT amount_cents FROM refunds WHERE card_id = %s", (card["id"],)).fetchone()[0]
    assert count == 1
    assert amount == expected


def test_refund_clears_remaining_and_second_refund_conflicts(api, helpers, fresh_card):
    card = fresh_card(min_total=5)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    first = _refund(api, card["id"], "refund-clear-1")
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["amount_cents"] == card["paid_cents"]
    assert Decimal(str(data["remaining_times"])) == Decimal(str(card["total_times"]))
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal("0")
    assert after["status"] == "refunded"
    rows = _ledger(api, card["id"])
    refund_rows = [row for row in rows if row["entry_type"] == "refund"]
    assert len(refund_rows) == 1
    assert Decimal(str(refund_rows[0]["delta_times"])) == -Decimal(str(card["total_times"]))
    assert Decimal(str(refund_rows[0]["balance_after"])) == Decimal("0")
    assert refund_rows[0]["value_cents"] == -card["paid_cents"]

    replay = _refund(api, card["id"], "refund-clear-1")
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == data["id"]
    assert replay.json()["amount_cents"] == data["amount_cents"]
    second = _refund(api, card["id"], "refund-clear-2")
    assert second.status_code == 409, second.text
    assert helpers.code(second) == "card_not_refundable"
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM refunds WHERE card_id = %s", (card["id"],)).fetchone()[0]
    assert count == 1
    final = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(final["remaining_times"])) == Decimal("0")
    assert final["status"] == "refunded"


def test_cross_store_used_times_are_reversed_at_home_store_value(api, helpers, fresh_card):
    card = fresh_card(min_total=5)
    home = card["home_store_id"]
    store_id = 5 if home != 5 else 6
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    start = datetime(2027, 2, 1, 10, 0, tzinfo=helpers.LOCAL)
    response = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, start.isoformat(), store_id=store_id, vehicle_type_id=1),
    )
    assert response.status_code == 201, response.text
    booking = response.json()
    assert booking["original_store_id"] == home
    assert booking["consume_store_id"] == store_id
    assert Decimal(str(booking["deduct_times"])) == Decimal("1.5")
    consumed_value = booking["consumed_value_cents"]
    assert consumed_value == helpers.ratio_cents(card["paid_cents"], "1.5", card["total_times"])
    api.now = start + timedelta(minutes=5)
    verified = api.post(f"/api/staff/bookings/{booking['id']}/verify", headers=helpers.STAFF)
    assert verified.status_code == 200, verified.text
    current = api.get(f"/api/cards/{card['id']}").json()
    remaining = Decimal(str(current["remaining_times"]))
    assert remaining == Decimal(str(card["total_times"])) - Decimal("1.5")
    api.now = start + timedelta(minutes=10)
    expected = helpers.ratio_cents(card["paid_cents"], remaining, card["total_times"])
    refund = _refund(api, card["id"], "refund-cross-1")
    assert refund.status_code == 200, refund.text
    data = refund.json()
    assert data["amount_cents"] == expected
    assert Decimal(str(data["cross_store_used_times"])) == Decimal("1.5")
    assert data["cross_store_value_cents"] == consumed_value
    assert Decimal(str(data["used_times"])) == Decimal("1.5")
    assert data["used_value_cents"] == consumed_value
    assert Decimal(str(data["remaining_times"])) == remaining
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal("0")
    assert after["status"] == "refunded"
    rows = [row for row in _ledger(api, card["id"]) if row["entry_type"] == "refund"]
    assert len(rows) == 1
    assert Decimal(str(rows[0]["delta_times"])) == -remaining
    assert rows[0]["value_cents"] == -expected
    assert Decimal(str(rows[0]["balance_after"])) == Decimal("0")


def test_expired_card_is_not_refundable(api, helpers, fresh_card):
    card = fresh_card(min_total=1)
    expires = card["expires_at"]
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    api.now = expires + timedelta(days=1)
    before = api.get(f"/api/cards/{card['id']}")
    assert before.status_code == 200
    response = _refund(api, card["id"], "refund-expired-1")
    assert response.status_code == 409, response.text
    assert helpers.code(response) == "card_expired"
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM refunds WHERE card_id = %s", (card["id"],)).fetchone()[0]
    assert count == 0
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal(str(card["total_times"]))
    assert after["status"] == "active"


def test_concurrent_duplicate_refunds_only_once(api, helpers, fresh_card, fresh_cards):
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    card1 = fresh_card(min_total=5)
    key = "same-key-concurrent"
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: _refund(api, card1["id"], key), range(8)))
    assert all(response.status_code == 200 for response in responses), [
        (response.status_code, response.text) for response in responses
    ]
    ids = {response.json()["id"] for response in responses}
    amounts = {response.json()["amount_cents"] for response in responses}
    assert len(ids) == 1
    assert len(amounts) == 1
    amount = next(iter(amounts))
    assert amount == card1["paid_cents"]
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM refunds WHERE card_id = %s", (card1["id"],)).fetchone()[0]
        stored = conn.execute("SELECT amount_cents FROM refunds WHERE card_id = %s", (card1["id"],)).fetchone()[0]
    assert count == 1
    assert stored == amount
    card1_after = api.get(f"/api/cards/{card1['id']}").json()
    assert Decimal(str(card1_after["remaining_times"])) == Decimal("0")

    card2 = fresh_card(min_total=5, exclude=[card1["id"]])
    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(
            pool.map(lambda index: _refund(api, card2["id"], f"distinct-key-{index}"), range(6))
        )
    successes = [response for response in responses if response.status_code == 200]
    failures = [response for response in responses if response.status_code != 200]
    assert len(successes) == 1, [(response.status_code, response.text) for response in responses]
    assert all(response.status_code == 409 for response in failures), [
        (response.status_code, response.text) for response in failures
    ]
    with api.db() as conn:
        count = conn.execute("SELECT count(*) FROM refunds WHERE card_id = %s", (card2["id"],)).fetchone()[0]
    assert count == 1
    card2_after = api.get(f"/api/cards/{card2['id']}").json()
    assert Decimal(str(card2_after["remaining_times"])) == Decimal("0")
