from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import deduction
from .models import Booking, Card, CardLedger, Refund


def _chained(error: HTTPException) -> HTTPException:
    return error


def refund_view(refund: Refund) -> dict:
    def iso(value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.astimezone(timezone.utc).isoformat()

    return {
        "id": refund.id,
        "card_id": refund.card_id,
        "user_id": refund.user_id,
        "amount_cents": refund.amount_cents,
        "remaining_times": float(Decimal(refund.remaining_times).quantize(Decimal("0.01"))),
        "total_times": float(Decimal(refund.total_times).quantize(Decimal("0.01"))),
        "paid_cents": refund.paid_cents,
        "used_times": float(Decimal(refund.used_times).quantize(Decimal("0.01"))),
        "used_value_cents": refund.used_value_cents,
        "cross_store_used_times": float(Decimal(refund.cross_store_used_times).quantize(Decimal("0.01"))),
        "cross_store_value_cents": refund.cross_store_value_cents,
        "idempotency_key": refund.idempotency_key,
        "status": refund.status,
        "created_at": iso(refund.created_at),
    }


def refund_card(session: Session, card_id: int, idempotency_key: str, now: datetime) -> Refund:
    existing = session.scalar(select(Refund).where(Refund.idempotency_key == idempotency_key))
    if existing is not None:
        if existing.card_id != card_id:
            raise HTTPException(
                409,
                detail={"code": "idempotency_key_conflict", "message": "idempotency key belongs to another refund"},
            )
        return existing

    card = session.get(Card, card_id, with_for_update=True)
    if card is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "card not found"})

    existing = session.scalar(select(Refund).where(Refund.idempotency_key == idempotency_key))
    if existing is not None:
        if existing.card_id != card_id:
            raise HTTPException(
                409,
                detail={"code": "idempotency_key_conflict", "message": "idempotency key belongs to another refund"},
            )
        return existing

    if card.expires_at <= now:
        raise HTTPException(409, detail={"code": "card_expired", "message": "expired card cannot be refunded"})
    if card.status != "active" or Decimal(card.remaining_times) <= 0:
        raise HTTPException(
            409,
            detail={"code": "card_not_refundable", "message": "card has already been refunded"},
        )
    pending = session.scalar(
        select(func.count()).select_from(Booking).where(
            Booking.card_id == card.id, Booking.status == "booked"
        )
    ) or 0
    if pending:
        raise HTTPException(
            409,
            detail={"code": "active_bookings_exist", "message": "resolve booked card reservations before refunding"},
        )

    remaining = Decimal(card.remaining_times)
    total = Decimal(card.total_times)
    amount = deduction.round_money(Decimal(card.paid_cents) * remaining / total)
    used_times = deduction.round_times(total - remaining)

    retained = session.scalars(
        select(Booking).where(
            Booking.card_id == card.id,
            Booking.status.in_(("completed", "no_show")),
        )
    ).all()
    used_value = sum(int(booking.consumed_value_cents) for booking in retained)
    cross_store = [
        booking
        for booking in retained
        if booking.card_home_store_id is not None and booking.card_home_store_id != booking.store_id
    ]
    cross_times = sum((Decimal(booking.deduct_times) for booking in cross_store), Decimal("0.00"))
    cross_value = sum(int(booking.consumed_value_cents) for booking in cross_store)

    refund = Refund(
        card_id=card.id,
        user_id=card.user_id,
        amount_cents=amount,
        remaining_times=deduction.round_times(remaining),
        total_times=deduction.round_times(total),
        paid_cents=card.paid_cents,
        used_times=used_times,
        used_value_cents=used_value,
        cross_store_used_times=deduction.round_times(cross_times),
        cross_store_value_cents=cross_value,
        idempotency_key=idempotency_key,
        status="succeeded",
        created_at=now.astimezone(timezone.utc),
    )
    session.add(refund)
    session.flush()
    session.add(
        CardLedger(
            card_id=card.id,
            booking_id=None,
            refund_id=refund.id,
            entry_type="refund",
            delta_times=deduction.round_times(-remaining),
            balance_after=Decimal("0.00"),
            value_cents=-amount,
            store_id=card.home_store_id,
            created_at=now.astimezone(timezone.utc),
        )
    )
    card.remaining_times = Decimal("0.00")
    card.status = "refunded"
    session.flush()
    return refund
