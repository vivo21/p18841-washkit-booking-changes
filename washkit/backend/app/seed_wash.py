from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.orm import Session

from .db import get_engine
from .models import (
    BayOccupancy,
    Booking,
    Card,
    CardLedger,
    Refund,
    Store,
    StoreBay,
    StoreLevelRule,
    User,
    Vehicle,
    VehicleType,
    WashConfig,
)

SEED = 20261229
LOCAL = ZoneInfo("Asia/Shanghai")
SEED_NOW = datetime(2026, 12, 29, 0, 0, tzinfo=LOCAL)
CENT = Decimal("0.01")

STORE_NAMES = [
    "澄光洗车·云栖店",
    "澄光洗车·江湾店",
    "澄光洗车·青禾店",
    "澄光洗车·月湖店",
    "澄光洗车·松间店",
    "澄光洗车·望岳店",
    "澄光洗车·听泉店",
    "澄光洗车·南浦店",
    "澄光洗车·星桥店",
    "澄光洗车·竹屿店",
    "澄光洗车·白鹭店",
    "澄光洗车·鹿鸣店",
]
CITIES = ["上海", "杭州", "苏州", "南京", "宁波", "合肥"]
BAY_COUNTS = [3, 2, 4, 2, 3, 4, 2, 3, 4, 2, 3, 5]
VEHICLE_TYPES = [
    {"id": 1, "code": "sedan", "name": "轿车", "price_cents": 3500, "deduct_times": Decimal("1")},
    {"id": 2, "code": "suv", "name": "SUV", "price_cents": 4500, "deduct_times": Decimal("2")},
    {"id": 3, "code": "mpv", "name": "MPV", "price_cents": 5500, "deduct_times": Decimal("3")},
    {"id": 4, "code": "pickup", "name": "皮卡", "price_cents": 6500, "deduct_times": Decimal("4")},
]
LEVEL_RULES = [
    {"level": "A", "label": "A 级店", "multiplier_bp": 10000},
    {"level": "B", "label": "B 级店", "multiplier_bp": 15000},
    {"level": "C", "label": "C 级店", "multiplier_bp": 20000},
]
CONFIG_ROWS = [
    ("peak_enabled", "true", "周末高峰加扣开关"),
    ("peak_days", "SAT,SUN", "高峰日（SAT/SUN）"),
    ("peak_start", "10:00", "高峰开始（门店本地时间，含）"),
    ("peak_end", "14:00", "高峰结束（门店本地时间，不含）"),
    ("peak_extra_times", "1", "高峰额外扣次"),
    ("expiry_remind_days", "30", "到期前提醒天数"),
    ("no_show_limit", "3", "暂停预约的爽约次数上限"),
    ("no_show_window_days", "30", "爽约统计窗口天数"),
    ("cancel_cutoff_hours", "2", "开洗前不可取消的小时数"),
]
SURNAMES = ["林", "许", "苏", "顾", "陆", "沈", "周", "叶", "江", "程", "唐", "温", "夏", "宋", "乔", "白"]
GIVEN = ["知夏", "初禾", "云舒", "星遥", "清和", "予安", "景行", "南乔", "听澜", "以宁", "书屿", "轻舟", "望舒", "竹青", "明澈", "远山"]
PROVINCES = ["沪", "苏", "浙", "皖", "川", "鄂"]
PLATE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
CARD_TOTALS = [5, 10, 15, 20]
CARD_UNIT_PRICES = [2999, 3499, 3999, 4499]


def round_money(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def round_times(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def local_peak(start_utc: datetime) -> bool:
    local = start_utc.astimezone(LOCAL)
    return local.weekday() in (5, 6) and 10 <= local.hour < 14


def build_dataset(seed_value: int) -> dict:
    if seed_value != SEED:
        raise SystemExit(f"WashKit seed is fixed at {SEED}; got {seed_value}")

    rng_cards = random.Random(SEED)
    rng_plates = random.Random(SEED + 11)
    rng_book = random.Random(SEED + 1)
    rng_occ = random.Random(SEED + 2)

    stores = []
    bays = []
    bay_id = 1
    bay_by_store: dict[int, list[int]] = defaultdict(list)
    for index, name in enumerate(STORE_NAMES, start=1):
        level = "A" if index <= 4 else ("B" if index <= 8 else "C")
        stores.append(
            {
                "id": index,
                "name": name,
                "level": level,
                "city": CITIES[(index - 1) % len(CITIES)],
                "address": f"云栖路{100 + index}号合成物业{index}栋",
            }
        )
        for bay_no in range(1, BAY_COUNTS[index - 1] + 1):
            bays.append({"id": bay_id, "store_id": index, "bay_no": bay_no})
            bay_by_store[index].append(bay_id)
            bay_id += 1
    store_level = {store["id"]: store["level"] for store in stores}
    level_multiplier = {row["level"]: Decimal(row["multiplier_bp"]) / Decimal(10000) for row in LEVEL_RULES}
    vehicle_type_map = {row["id"]: row for row in VEHICLE_TYPES}

    users = []
    for uid in range(1, 501):
        nickname = f"{SURNAMES[(uid - 1) % len(SURNAMES)]}{GIVEN[(uid * 5) % len(GIVEN)]}-{uid:03d}"
        users.append({"id": uid, "nickname": nickname, "phone": f"0000000{uid:04d}"})

    vehicles = []
    vehicles_by_user: dict[int, list[dict]] = defaultdict(list)
    used_plates: set[str] = set()
    for vid in range(1, 601):
        while True:
            plate = (
                rng_plates.choice(PROVINCES)
                + rng_plates.choice("ABCDEFGH")
                + "·"
                + "".join(rng_plates.choice(PLATE_CHARS) for _ in range(5))
            )
            if plate not in used_plates:
                used_plates.add(plate)
                break
        owner = ((vid - 1) % 400) + 1
        vtype = rng_plates.choices([1, 2, 3, 4], weights=[5, 3, 2, 1])[0]
        row = {"id": vid, "user_id": owner, "plate_no": plate, "vehicle_type_id": vtype}
        vehicles.append(row)
        vehicles_by_user[owner].append(row)

    cards_info = []
    refund_rows = []
    refund_ledger_rows = []
    for cid in range(1, 2001):
        total = Decimal(rng_cards.choice(CARD_TOTALS))
        unit = Decimal(rng_cards.choice(CARD_UNIT_PRICES))
        paid = int(total * unit) - rng_cards.randint(0, 499)
        owner = ((cid - 1) % 500) + 1
        home = rng_cards.randint(1, 12)
        if cid <= 1200:
            days = rng_cards.randint(-90, 120)
            if days == 0:
                days = -7
        elif cid <= 1400:
            days = rng_cards.randint(5, 29)
        elif cid <= 1600:
            days = rng_cards.randint(31, 180)
        elif cid <= 1800:
            days = -rng_cards.randint(1, 60)
        elif cid <= 1900:
            days = rng_cards.randint(31, 180)
        else:
            days = rng_cards.randint(45, 180)
        expires = SEED_NOW + timedelta(days=days)
        purchased = expires - timedelta(days=180)
        card = {
            "id": cid,
            "card_no": f"WK{SEED}-{cid:05d}",
            "user_id": owner,
            "home_store_id": home,
            "paid_cents": paid,
            "total_times": total,
            "remaining_times": total,
            "purchased_at": purchased.astimezone(timezone.utc),
            "expires_at": expires.astimezone(timezone.utc),
            "status": "active",
        }
        if cid <= 1200:
            remaining_before = Decimal(rng_cards.randint(1, int(total)))
            amount = round_money(Decimal(paid) * remaining_before / total)
            refund_at = purchased + timedelta(days=rng_cards.randint(1, 75))
            refund_at = min(refund_at, SEED_NOW - timedelta(hours=2))
            if refund_at <= purchased:
                refund_at = purchased + timedelta(hours=1)
            card["status"] = "refunded"
            card["remaining_times"] = Decimal("0")
            refund_rows.append(
                {
                    "id": cid,
                    "card_id": cid,
                    "user_id": owner,
                    "amount_cents": amount,
                    "remaining_times": round_times(remaining_before),
                    "total_times": round_times(total),
                    "paid_cents": paid,
                    "used_times": round_times(total - remaining_before),
                    "used_value_cents": paid - amount,
                    "cross_store_used_times": Decimal("0"),
                    "cross_store_value_cents": 0,
                    "idempotency_key": f"seed-refund-{cid:05d}",
                    "status": "succeeded",
                    "created_at": refund_at.astimezone(timezone.utc),
                }
            )
            refund_ledger_rows.append(
                {
                    "card_id": cid,
                    "booking_id": None,
                    "refund_id": cid,
                    "entry_type": "refund",
                    "delta_times": round_times(-remaining_before),
                    "balance_after": Decimal("0"),
                    "value_cents": -amount,
                    "store_id": home,
                    "created_at": refund_at.astimezone(timezone.utc),
                }
            )
        cards_info.append(card)

    card_by_id = {card["id"]: card for card in cards_info}
    remaining_state = {card["id"]: Decimal(card["total_times"]) for card in cards_info}
    cards_by_user: dict[int, list[dict]] = defaultdict(list)
    for card in cards_info:
        if card["status"] == "active" and (1201 <= card["id"] <= 1400 or 1801 <= card["id"] <= 1900):
            cards_by_user[card["user_id"]].append(card)

    bookings: list[dict] = []
    used_user_slots: set[tuple[int, int, datetime]] = set()
    future_slot_counts: dict[tuple[int, datetime], int] = defaultdict(int)
    rng_outcome = random.Random(SEED + 3)
    while len(bookings) < 9000:
        day_offset = rng_book.randrange(-60, 31)
        day_start = (SEED_NOW + timedelta(days=day_offset)).replace(hour=0, minute=0, second=0, microsecond=0)
        start = day_start + timedelta(hours=rng_book.randrange(8, 20))
        user_id = rng_book.randint(1, 400)
        store_id = rng_book.randint(1, 12)
        if (
            start > SEED_NOW
            and future_slot_counts[(store_id, start)] >= BAY_COUNTS[store_id - 1]
        ):
            continue
        key = (user_id, store_id, start)
        if key in used_user_slots:
            continue
        used_user_slots.add(key)
        if start > SEED_NOW:
            future_slot_counts[(store_id, start)] += 1
        vtype_id = rng_book.choices([1, 2, 3, 4], weights=[5, 3, 2, 1])[0]
        vehicle_candidates = [row for row in vehicles_by_user[user_id] if row["vehicle_type_id"] == vtype_id]
        vehicle_id = rng_book.choice(vehicle_candidates)["id"] if vehicle_candidates else None
        start_utc = start.astimezone(timezone.utc)
        if start > SEED_NOW:
            status = "booked"
            created = SEED_NOW - timedelta(days=rng_book.randint(1, 14), hours=rng_book.randint(1, 20))
        else:
            roll = rng_outcome.random()
            if roll < 0.10:
                status = "cancelled"
            elif roll < 0.20:
                status = "no_show"
            else:
                status = "completed"
            created = start - timedelta(days=rng_book.randint(1, 3), hours=rng_book.randint(0, 5))
        created_utc = created.astimezone(timezone.utc)
        base = Decimal(vehicle_type_map[vtype_id]["deduct_times"])
        base_after = round_times(base * level_multiplier[store_level[store_id]])
        peak_extra = Decimal("1") if local_peak(start_utc) else Decimal("0")
        need = round_times(base_after + peak_extra)

        planned_card_id = None
        if rng_book.random() < 0.60:
            candidates = [
                card
                for card in cards_by_user.get(user_id, [])
                if card["expires_at"] > start_utc and card["expires_at"] > created_utc
            ]
            if candidates:
                planned_card_id = rng_book.choice(candidates)["id"]

        row = {
            "id": len(bookings) + 1,
            "user_id": user_id,
            "store_id": store_id,
            "vehicle_type_id": vtype_id,
            "vehicle_id": vehicle_id,
            "bay_id": None,
            "start_at": start_utc,
            "end_at": (start + timedelta(hours=1)).astimezone(timezone.utc),
            "status": status,
            "payment_method": "single",
            "price_cents": vehicle_type_map[vtype_id]["price_cents"],
            "card_id": None,
            "card_home_store_id": None,
            "base_deduct_times": Decimal("0"),
            "peak_extra_times": Decimal("0"),
            "deduct_times": Decimal("0"),
            "net_deduct_times": Decimal("0"),
            "consumed_value_cents": 0,
            "refund_cents": vehicle_type_map[vtype_id]["price_cents"] if status == "cancelled" else 0,
            "verified_at": (start + timedelta(minutes=10)).astimezone(timezone.utc) if status == "completed" else None,
            "no_show_at": (start + timedelta(minutes=5)).astimezone(timezone.utc) if status == "no_show" else None,
            "cancelled_at": (start - timedelta(hours=3)).astimezone(timezone.utc) if status == "cancelled" else None,
            "created_at": created_utc,
            "updated_at": created_utc,
            "_planned_card_id": planned_card_id,
            "_base": base_after,
            "_peak": peak_extra,
            "_need": need,
            "_value": None,
        }
        if planned_card_id is not None:
            card = card_by_id[planned_card_id]
            row["_value"] = round_money(
                Decimal(card["paid_cents"]) * row["_need"] / Decimal(card["total_times"])
            )
        bookings.append(row)

    booking_map = {row["id"]: row for row in bookings}
    events: list[tuple[datetime, int, int, str]] = []
    for row in bookings:
        if row["_planned_card_id"] is None:
            continue
        bid = row["id"]
        events.append((row["created_at"], bid, 0, "create"))
        if row["status"] == "cancelled":
            events.append((row["cancelled_at"], bid, 1, "cancel"))
        elif row["status"] == "completed":
            events.append((row["verified_at"], bid, 2, "verify"))
        elif row["status"] == "no_show":
            events.append((row["no_show_at"], bid, 2, "no_show"))
    events.sort(key=lambda item: (item[0], item[1], item[2]))

    booking_ledger_rows: list[dict] = []
    for event_time, bid, _order, kind in events:
        row = booking_map[bid]
        cid = row["card_id"] if kind != "create" else None
        if kind == "create":
            card_id = row["_planned_card_id"]
            card = card_by_id[card_id]
            if (
                card["status"] == "active"
                and card["expires_at"] > row["start_at"]
                and remaining_state[card_id] >= row["_need"]
            ):
                remaining_state[card_id] = round_times(remaining_state[card_id] - row["_need"])
                row.update(
                    payment_method="card",
                    price_cents=0,
                    card_id=card_id,
                    card_home_store_id=card["home_store_id"],
                    base_deduct_times=row["_base"],
                    peak_extra_times=row["_peak"],
                    deduct_times=row["_need"],
                    net_deduct_times=row["_need"],
                    consumed_value_cents=row["_value"],
                    refund_cents=0,
                )
                booking_ledger_rows.append(
                    {
                        "card_id": card_id,
                        "booking_id": bid,
                        "refund_id": None,
                        "entry_type": "deduct",
                        "delta_times": round_times(-row["_need"]),
                        "balance_after": remaining_state[card_id],
                        "value_cents": row["_value"],
                        "store_id": row["store_id"],
                        "created_at": event_time,
                    }
                )
            else:
                row.update(
                    payment_method="single",
                    price_cents=vehicle_type_map[row["vehicle_type_id"]]["price_cents"],
                    card_id=None,
                    card_home_store_id=None,
                    base_deduct_times=Decimal("0"),
                    peak_extra_times=Decimal("0"),
                    deduct_times=Decimal("0"),
                    net_deduct_times=Decimal("0"),
                    consumed_value_cents=0,
                    refund_cents=(
                        vehicle_type_map[row["vehicle_type_id"]]["price_cents"]
                        if row["status"] == "cancelled"
                        else 0
                    ),
                )
        elif kind == "cancel":
            if row["payment_method"] == "card":
                cid = row["card_id"]
                remaining_state[cid] = round_times(remaining_state[cid] + row["deduct_times"])
                booking_ledger_rows.append(
                    {
                        "card_id": cid,
                        "booking_id": bid,
                        "refund_id": None,
                        "entry_type": "cancel_return",
                        "delta_times": round_times(row["deduct_times"]),
                        "balance_after": remaining_state[cid],
                        "value_cents": -row["consumed_value_cents"],
                        "store_id": row["store_id"],
                        "created_at": event_time,
                    }
                )
                row["net_deduct_times"] = Decimal("0")
                row["consumed_value_cents"] = 0
                row["refund_cents"] = 0
            else:
                row["refund_cents"] = row["price_cents"]
        elif kind == "verify":
            if row["payment_method"] == "card":
                cid = row["card_id"]
                booking_ledger_rows.append(
                    {
                        "card_id": cid,
                        "booking_id": bid,
                        "refund_id": None,
                        "entry_type": "verify",
                        "delta_times": Decimal("0"),
                        "balance_after": remaining_state[cid],
                        "value_cents": row["consumed_value_cents"],
                        "store_id": row["store_id"],
                        "created_at": event_time,
                    }
                )
            row["verified_at"] = event_time
        elif kind == "no_show":
            if row["payment_method"] == "card":
                cid = row["card_id"]
                booking_ledger_rows.append(
                    {
                        "card_id": cid,
                        "booking_id": bid,
                        "refund_id": None,
                        "entry_type": "no_show",
                        "delta_times": Decimal("0"),
                        "balance_after": remaining_state[cid],
                        "value_cents": row["consumed_value_cents"],
                        "store_id": row["store_id"],
                        "created_at": event_time,
                    }
                )
            row["no_show_at"] = event_time
        row["updated_at"] = event_time

    for row in bookings:
        row.pop("_planned_card_id", None)
        row.pop("_base", None)
        row.pop("_peak", None)
        row.pop("_need", None)
        row.pop("_value", None)
        if row["updated_at"] < row["created_at"]:
            row["updated_at"] = row["created_at"]

    occupied: set[tuple[int, datetime]] = set()
    occupancy_rows: list[dict] = []
    for row in bookings:
        if row["status"] != "booked" or row["start_at"] <= SEED_NOW.astimezone(timezone.utc):
            continue
        store_bays = bay_by_store[row["store_id"]]
        free = [bay for bay in store_bays if (bay, row["start_at"]) not in occupied]
        if not free:
            raise RuntimeError(f"seed capacity exhausted for store {row['store_id']} at {row['start_at']}")
        chosen = rng_occ.choice(free)
        occupied.add((chosen, row["start_at"]))
        row["bay_id"] = chosen
        occupancy_rows.append(
            {
                "store_id": row["store_id"],
                "bay_id": chosen,
                "slot_start": row["start_at"],
                "booking_id": row["id"],
            }
        )

    for card in cards_info:
        if card["status"] == "active":
            card["remaining_times"] = round_times(remaining_state[card["id"]])

    ledger_rows = refund_ledger_rows + booking_ledger_rows
    for index, row in enumerate(ledger_rows, start=1):
        row["id"] = index

    return {
        "stores": stores,
        "store_bays": bays,
        "store_level_rules": LEVEL_RULES,
        "vehicle_types": VEHICLE_TYPES,
        "users": users,
        "vehicles": vehicles,
        "cards": cards_info,
        "refunds": refund_rows,
        "bookings": bookings,
        "bay_occupancy": occupancy_rows,
        "card_ledger": ledger_rows,
        "config": [
            {"key": key, "value": value, "description": description}
            for key, value, description in CONFIG_ROWS
        ],
    }


def seed_database(session: Session, seed_value: int = SEED) -> dict:
    dataset = build_dataset(seed_value)
    session.execute(
        text(
            "TRUNCATE TABLE card_ledger, refunds, bay_occupancy, bookings, cards, vehicles, "
            "store_bays, stores, store_level_rules, vehicle_types, wash_config, users RESTART IDENTITY CASCADE"
        )
    )
    tables = [
        (Store, dataset["stores"]),
        (StoreBay, dataset["store_bays"]),
        (StoreLevelRule, dataset["store_level_rules"]),
        (VehicleType, dataset["vehicle_types"]),
        (User, dataset["users"]),
        (Vehicle, dataset["vehicles"]),
        (WashConfig, dataset["config"]),
        (Card, dataset["cards"]),
        (Booking, dataset["bookings"]),
        (BayOccupancy, dataset["bay_occupancy"]),
        (Refund, dataset["refunds"]),
        (CardLedger, dataset["card_ledger"]),
    ]
    for model, rows in tables:
        if rows:
            session.execute(insert(model.__table__), rows)
    for table_name in [
        "stores",
        "store_bays",
        "vehicle_types",
        "users",
        "vehicles",
        "cards",
        "bookings",
        "bay_occupancy",
        "refunds",
        "card_ledger",
    ]:
        session.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {table_name}), 1))"
            )
        )
    session.commit()

    counts = {}
    for model in [Store, StoreBay, StoreLevelRule, VehicleType, User, Vehicle, Card, Booking, Refund, CardLedger, BayOccupancy, WashConfig]:
        counts[model.__tablename__] = int(session.scalar(select(func.count()).select_from(model.__table__)) or 0)
    sample_cards = session.execute(
        select(Card.id, Card.card_no, Card.remaining_times, Card.expires_at, Card.status).where(Card.id.in_([1901, 1902, 1903, 1904, 1905]))
    ).all()
    return {
        "seed": seed_value,
        "seed_now": SEED_NOW.isoformat(),
        "counts": counts,
        "sample_cards": [
            {
                "id": row.id,
                "card_no": row.card_no,
                "remaining_times": str(row.remaining_times),
                "expires_at": row.expires_at.astimezone(LOCAL).isoformat(),
                "status": row.status,
            }
            for row in sample_cards
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed deterministic WashKit synthetic data")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--summary-json", default="")
    args = parser.parse_args()
    engine = get_engine()
    with Session(engine) as session:
        summary = seed_database(session, args.seed)
    if args.summary_json:
        with open(args.summary_json, "w", encoding="utf-8") as handle:
            json.dump(summary, handle, ensure_ascii=False, indent=2)
    print("WASHKIT_SEED_SUMMARY " + json.dumps(summary, ensure_ascii=False))
    print(f"seeded {summary['counts']['stores']} stores, {summary['counts']['vehicle_types']} vehicle types, "
          f"{summary['counts']['cards']} cards, {summary['counts']['bookings']} bookings, "
          f"{summary['counts']['refunds']} refunds")


if __name__ == "__main__":
    main()
