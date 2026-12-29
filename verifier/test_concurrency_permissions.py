from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal


def test_50_concurrent_bookings_do_not_exceed_bay_capacity(api, helpers):
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    start_at = helpers.slot(2027, 2, 2, 10)

    def submit(user_id):
        return api.post("/api/bookings", json=helpers.single(user_id, start_at))

    with ThreadPoolExecutor(max_workers=50) as pool:
        responses = list(pool.map(submit, range(401, 451)))
    assert len(responses) == 50
    successes = [response for response in responses if response.status_code == 201]
    failures = [response for response in responses if response.status_code == 409]
    assert len(successes) == 3, sorted((response.status_code, response.text[:120]) for response in responses)
    assert len(failures) == 47
    assert all(helpers.code(response) == "slot_full" for response in failures)
    start_utc = datetime(2027, 2, 2, 10, 0, tzinfo=helpers.LOCAL).astimezone(timezone.utc)
    with api.db() as conn:
        occupancy = conn.execute(
            "SELECT count(*) FROM bay_occupancy WHERE store_id = 1 AND slot_start = %s", (start_utc,)
        ).fetchone()[0]
        bookings = conn.execute(
            "SELECT count(*) FROM bookings WHERE store_id = 1 AND start_at = %s AND status = 'booked'",
            (start_utc,),
        ).fetchone()[0]
    assert occupancy == 3
    assert bookings == 3


def test_same_user_same_slot_is_not_double_occupied(api, helpers):
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    start_at = helpers.slot(2027, 2, 2, 11)

    def submit(_index):
        return api.post("/api/bookings", json=helpers.single(451, start_at))

    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(pool.map(submit, range(6)))
    successes = [response for response in responses if response.status_code == 201]
    failures = [response for response in responses if response.status_code != 201]
    assert len(successes) == 1, [(response.status_code, response.text[:120]) for response in responses]
    assert len(failures) == 5
    assert all(response.status_code == 409 for response in failures), [
        (response.status_code, response.text[:120]) for response in failures
    ]
    assert all(helpers.code(response) == "user_slot_conflict" for response in failures)
    start_utc = datetime(2027, 2, 2, 11, 0, tzinfo=helpers.LOCAL).astimezone(timezone.utc)
    with api.db() as conn:
        occupancy = conn.execute(
            "SELECT count(*) FROM bay_occupancy WHERE store_id = 1 AND slot_start = %s", (start_utc,)
        ).fetchone()[0]
        bookings = conn.execute(
            "SELECT count(*) FROM bookings WHERE user_id = 451 AND store_id = 1 AND start_at = %s",
            (start_utc,),
        ).fetchone()[0]
    assert occupancy == 1
    assert bookings == 1


def test_concurrent_card_deductions_never_go_negative(api, helpers, fresh_card):
    card = fresh_card(total_times=5)
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    slots = [helpers.slot(2027, 2, 1, hour) for hour in range(8, 18)]

    def submit(start_at):
        return api.post("/api/bookings", json=helpers.card_pay(card, start_at, vehicle_type_id=1))

    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(submit, slots))
    successes = [response for response in responses if response.status_code == 201]
    failures = [response for response in responses if response.status_code != 201]
    assert len(successes) == 5, [(response.status_code, response.text[:120]) for response in responses]
    assert len(failures) == 5
    assert all(response.status_code == 409 for response in failures), [
        (response.status_code, response.text[:120]) for response in failures
    ]
    assert all(helpers.code(response) == "insufficient_balance" for response in failures)
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal("0")
    with api.db() as conn:
        remaining = conn.execute("SELECT remaining_times FROM cards WHERE id = %s", (card["id"],)).fetchone()[0]
        ledger_sum = conn.execute(
            "SELECT COALESCE(sum(delta_times), 0) FROM card_ledger WHERE card_id = %s", (card["id"],)
        ).fetchone()[0]
        ledger_rows = conn.execute(
            "SELECT count(*) FROM card_ledger WHERE card_id = %s", (card["id"],)
        ).fetchone()[0]
        booking_count = conn.execute(
            "SELECT count(*) FROM bookings WHERE card_id = %s", (card["id"],)
        ).fetchone()[0]
    assert Decimal(str(remaining)) == Decimal("0")
    assert Decimal(str(ledger_sum)) == Decimal("-5")
    assert ledger_rows == 5
    assert booking_count == 5


def test_direct_api_price_override_is_rejected(api, helpers, fresh_card):
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    slot_a = datetime(2027, 2, 2, 12, 0, tzinfo=helpers.LOCAL)
    single = api.post(
        "/api/bookings",
        json=helpers.single(452, slot_a.isoformat(), price_cents=1),
    )
    assert single.status_code == 422, single.text
    slot_b = datetime(2027, 2, 2, 13, 0, tzinfo=helpers.LOCAL)
    card = fresh_card(total_times=5)
    card_response = api.post(
        "/api/bookings",
        json=helpers.card_pay(card, slot_b.isoformat(), price_cents=1),
    )
    assert card_response.status_code == 422, card_response.text
    after = api.get(f"/api/cards/{card['id']}").json()
    assert Decimal(str(after["remaining_times"])) == Decimal(str(card["total_times"]))
    with api.db() as conn:
        single_count = conn.execute(
            "SELECT count(*) FROM bookings WHERE user_id = 452 AND store_id = 1 AND start_at = %s",
            (slot_a.astimezone(timezone.utc),),
        ).fetchone()[0]
        ledger_count = conn.execute(
            "SELECT count(*) FROM card_ledger WHERE card_id = %s", (card["id"],)
        ).fetchone()[0]
        card_bookings = conn.execute(
            "SELECT count(*) FROM bookings WHERE card_id = %s", (card["id"],)
        ).fetchone()[0]
    assert single_count == 0
    assert ledger_count == 0
    assert card_bookings == 0


def test_error_codes_are_409_and_422(api, helpers):
    api.now = datetime(2026, 12, 29, 9, 0, tzinfo=helpers.LOCAL)
    invalid = api.post(
        "/api/bookings",
        json=helpers.single(456, "2027-02-02T09:30:00+08:00"),
    )
    assert invalid.status_code == 422, invalid.text
    start_at = helpers.slot(2027, 2, 2, 13)
    for user_id in (401, 402, 403):
        response = api.post("/api/bookings", json=helpers.single(user_id, start_at))
        assert response.status_code == 201, response.text
    fourth = api.post("/api/bookings", json=helpers.single(404, start_at))
    assert fourth.status_code == 409, fourth.text
    assert helpers.code(fourth) == "slot_full"
