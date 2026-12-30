from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from . import deduction
from .models import Card, CardLedger


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def card_view(card: Card, now: datetime, cfg: deduction.Config) -> dict:
    now_utc = now.astimezone(timezone.utc)
    expires = card.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    remaining_seconds = (expires - now_utc).total_seconds()
    expired = expires <= now_utc
    expiring_soon = (
        not expired
        and card.status == "active"
        and Decimal(card.remaining_times) > 0
        and expires <= now_utc + timedelta(days=cfg.expiry_remind_days)
    )
    return {
        "id": card.id,
        "card_no": card.card_no,
        "user_id": card.user_id,
        "home_store_id": card.home_store_id,
        "paid_cents": card.paid_cents,
        "total_times": float(Decimal(card.total_times).quantize(Decimal("0.01"))),
        "remaining_times": float(Decimal(card.remaining_times).quantize(Decimal("0.01"))),
        "purchased_at": _iso(card.purchased_at),
        "expires_at": _iso(card.expires_at),
        "status": card.status,
        "expired": expired,
        "expiring_soon": expiring_soon,
        "days_to_expiry": int(remaining_seconds // 86400),
    }


def add_ledger(
    session: Session,
    *,
    card_id: int,
    booking_id: int | None,
    refund_id: int | None,
    entry_type: str,
    delta_times,
    balance_after,
    value_cents: int,
    store_id: int | None,
    now: datetime,
) -> CardLedger:
    row = CardLedger(
        card_id=card_id,
        booking_id=booking_id,
        refund_id=refund_id,
        entry_type=entry_type,
        delta_times=deduction.round_times(delta_times),
        balance_after=deduction.round_times(balance_after),
        value_cents=int(value_cents),
        store_id=store_id,
        created_at=now.astimezone(timezone.utc),
    )
    session.add(row)
    return row


def ledger_view(row: CardLedger) -> dict:
    return {
        "id": row.id,
        "card_id": row.card_id,
        "booking_id": row.booking_id,
        "refund_id": row.refund_id,
        "entry_type": row.entry_type,
        "delta_times": float(Decimal(row.delta_times).quantize(Decimal("0.01"))),
        "balance_after": float(Decimal(row.balance_after).quantize(Decimal("0.01"))),
        "value_cents": row.value_cents,
        "store_id": row.store_id,
        "created_at": _iso(row.created_at),
    }
