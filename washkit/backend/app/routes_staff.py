from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from . import cards as card_ops
from . import deduction
from .clock import get_now
from .db import get_session
from .models import Booking, Card, CardLedger, WashConfig
from .routes import booking_view, conflict, invalid, not_found, require_staff
from .schemas import ConfigUpdate

router = APIRouter()


def _finalize_booking(session: Session, booking_id: int, now, kind: str) -> dict:
    booking = session.get(Booking, booking_id, with_for_update=True)
    if booking is None:
        raise not_found("booking")
    if booking.status == "completed":
        raise conflict("already_verified", "booking has already been verified")
    if booking.status != "booked":
        code = "not_verifiable" if kind == "verify" else "not_no_showable"
        raise conflict(code, "only a booked reservation can be finalized")
    if now < booking.start_at:
        raise conflict("not_started", "the slot has not started yet")

    if kind == "verify":
        booking.status = "completed"
        booking.verified_at = now
    else:
        booking.status = "no_show"
        booking.no_show_at = now
    booking.updated_at = now

    if booking.payment_method == "card" and booking.card_id is not None:
        card = session.get(Card, booking.card_id, with_for_update=True)
        if card is not None:
            session.add(
                CardLedger(
                    card_id=card.id,
                    booking_id=booking.id,
                    refund_id=None,
                    entry_type=kind,
                    delta_times=Decimal("0.00"),
                    balance_after=card.remaining_times,
                    value_cents=booking.consumed_value_cents,
                    store_id=booking.store_id,
                    created_at=now,
                )
            )
    session.commit()
    session.refresh(booking)
    return booking_view(booking)


@router.post("/api/staff/bookings/{booking_id}/verify")
def verify_booking(
    booking_id: int,
    session: Session = Depends(get_session),
    now=Depends(get_now),
    _: None = Depends(require_staff),
):
    return _finalize_booking(session, booking_id, now, "verify")


@router.post("/api/staff/bookings/{booking_id}/no-show")
def no_show_booking(
    booking_id: int,
    session: Session = Depends(get_session),
    now=Depends(get_now),
    _: None = Depends(require_staff),
):
    return _finalize_booking(session, booking_id, now, "no_show")


@router.patch("/api/staff/config")
def update_config(
    body: ConfigUpdate,
    session: Session = Depends(get_session),
    _: None = Depends(require_staff),
):
    values = body.model_dump(exclude_unset=True, exclude_none=True)
    if not values:
        raise invalid("empty_config", "no configuration fields provided")
    for key, value in values.items():
        if key == "peak_days":
            raw = ",".join(value)
        elif key == "peak_enabled":
            raw = "true" if value else "false"
        else:
            raw = str(value)
        row = session.get(WashConfig, key)
        if row is None:
            session.add(WashConfig(key=key, value=raw, description="updated by staff"))
        else:
            row.value = raw
    session.commit()
    return deduction.config_view(session)
