from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import cards as card_ops
from . import deduction, occupancy
from .clock import get_now
from .db import get_session
from .models import Booking, Card, Store, StoreBay, User, Vehicle, VehicleType
from .schemas import BookingCreate, RescheduleRequest

router = APIRouter()
LOCAL_TZ = ZoneInfo("Asia/Shanghai")


def num(value) -> float:
    return float(Decimal(value).quantize(Decimal("0.01")))


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def conflict(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


def invalid(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": code, "message": message})


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "not_found", "message": f"{what} not found"})


def require_staff(x_staff_role: str | None = Header(default=None, alias="X-Staff-Role")) -> None:
    if x_staff_role != "staff":
        raise HTTPException(status_code=403, detail={"code": "staff_required", "message": "staff role required"})


def booking_view(booking: Booking) -> dict:
    return {
        "id": booking.id,
        "user_id": booking.user_id,
        "store_id": booking.store_id,
        "consume_store_id": booking.store_id,
        "vehicle_type_id": booking.vehicle_type_id,
        "vehicle_id": booking.vehicle_id,
        "bay_id": booking.bay_id,
        "start_at": iso(booking.start_at),
        "end_at": iso(booking.end_at),
        "status": booking.status,
        "payment_method": booking.payment_method,
        "price_cents": booking.price_cents,
        "card_id": booking.card_id,
        "card_home_store_id": booking.card_home_store_id,
        "original_store_id": booking.card_home_store_id,
        "base_deduct_times": num(booking.base_deduct_times),
        "peak_extra_times": num(booking.peak_extra_times),
        "deduct_times": num(booking.deduct_times),
        "net_deduct_times": num(booking.net_deduct_times),
        "consumed_value_cents": booking.consumed_value_cents,
        "refund_cents": booking.refund_cents,
        "verified_at": iso(booking.verified_at),
        "no_show_at": iso(booking.no_show_at),
        "cancelled_at": iso(booking.cancelled_at),
        "created_at": iso(booking.created_at),
        "updated_at": iso(booking.updated_at),
    }


def config_view(session: Session) -> dict:
    return deduction.config_view(session)


def validate_slot(start_at: datetime, now: datetime) -> datetime:
    if start_at.tzinfo is None or start_at.utcoffset() is None:
        raise invalid("invalid_slot", "start_at must include timezone")
    start_utc = start_at.astimezone(timezone.utc)
    local = start_utc.astimezone(LOCAL_TZ)
    if local.minute != 0 or local.second != 0 or local.microsecond != 0:
        raise invalid("invalid_slot", "start_at must be on a whole hour")
    if local.hour < 8 or local.hour >= 20:
        raise invalid("invalid_slot", "business hours are 08:00-20:00")
    if start_utc <= now:
        raise invalid("slot_in_past", "start_at must be in the future")
    return start_utc


@router.get("/api/stores")
def list_stores(session: Session = Depends(get_session)):
    stores = session.scalars(select(Store).order_by(Store.id)).all()
    bay_counts = dict(session.execute(select(StoreBay.store_id, func.count()).group_by(StoreBay.store_id)).all())
    return [
        {
            "id": store.id,
            "name": store.name,
            "level": store.level,
            "city": store.city,
            "address": store.address,
            "bays": int(bay_counts.get(store.id, 0)),
        }
        for store in stores
    ]


@router.get("/api/vehicle-types")
def list_vehicle_types(session: Session = Depends(get_session)):
    rows = session.scalars(select(VehicleType).order_by(VehicleType.id)).all()
    return [
        {
            "id": row.id,
            "code": row.code,
            "name": row.name,
            "price_cents": row.price_cents,
            "deduct_times": num(row.deduct_times),
        }
        for row in rows
    ]


@router.get("/api/config")
def get_config(session: Session = Depends(get_session)):
    return config_view(session)


@router.get("/api/stores/{store_id}/price")
def get_price(store_id: int, vehicle_type_id: int = Query(...), session: Session = Depends(get_session)):
    store = session.get(Store, store_id)
    if store is None:
        raise not_found("store")
    vehicle_type = session.get(VehicleType, vehicle_type_id)
    if vehicle_type is None:
        raise not_found("vehicle_type")
    return {
        "store_id": store.id,
        "store_name": store.name,
        "store_level": store.level,
        "vehicle_type_id": vehicle_type.id,
        "vehicle_type_name": vehicle_type.name,
        "price_cents": vehicle_type.price_cents,
        "currency": "CNY",
    }


def _vehicle_check(session: Session, body: BookingCreate) -> None:
    if body.vehicle_id is None:
        return
    vehicle = session.get(Vehicle, body.vehicle_id)
    if vehicle is None or vehicle.user_id != body.user_id or vehicle.vehicle_type_id != body.vehicle_type_id:
        raise invalid("invalid_vehicle", "vehicle does not belong to the user or vehicle type")


@router.post("/api/bookings", status_code=201)
def create_booking(
    body: BookingCreate,
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
):
    start_utc = validate_slot(body.start_at, now)
    store = session.get(Store, body.store_id)
    if store is None:
        raise not_found("store")
    vehicle_type = session.get(VehicleType, body.vehicle_type_id)
    if vehicle_type is None:
        raise not_found("vehicle_type")
    user = session.get(User, body.user_id)
    if user is None:
        raise not_found("user")
    _vehicle_check(session, body)

    if body.payment_token == "decline":
        raise conflict("payment_failed", "mock payment gateway declined the payment")

    cfg = deduction.load_config(session)
    cutoff = now - timedelta(days=cfg.no_show_window_days)
    recent_no_shows = session.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.user_id == user.id,
            Booking.no_show_at.is_not(None),
            Booking.no_show_at >= cutoff,
            Booking.no_show_at <= now,
        )
    ) or 0
    if recent_no_shows >= cfg.no_show_limit:
        raise conflict("booking_paused", "too many no-shows in the recent window")

    active_duplicate = session.scalar(
        select(Booking.id).where(
            Booking.user_id == user.id,
            Booking.store_id == store.id,
            Booking.start_at == start_utc,
            Booking.status != "cancelled",
        )
    )
    if active_duplicate is not None:
        raise conflict("user_slot_conflict", "user already has an active reservation for this store and slot")

    card: Card | None = None
    ded: deduction.Deduction | None = None
    if body.payment_method == "card":
        if body.card_id is None:
            raise invalid("card_required", "card_id is required for card payment")
        card = session.get(Card, body.card_id, with_for_update=True)
        if card is None:
            raise not_found("card")
        if card.user_id != user.id:
            raise conflict("card_not_owned", "card does not belong to the user")
        if card.expires_at <= now:
            raise conflict("card_expired", "card is expired")
        if card.expires_at <= start_utc:
            raise conflict("card_expires_before_slot", "card expires before the slot")
        if card.status != "active":
            raise conflict("card_inactive", "card is not active")
        ded = deduction.compute_deduction(session, card, vehicle_type, store, start_utc, cfg)
        if body.deduct_times is not None:
            client_times = deduction.round_times(Decimal(str(body.deduct_times)))
            ded = deduction.Deduction(
                base_deduct_times=ded.base_deduct_times,
                peak_extra_times=ded.peak_extra_times,
                deduct_times=client_times,
                consumed_value_cents=deduction.round_money(
                    Decimal(card.paid_cents) * client_times / Decimal(card.total_times)
                ),
            )
        if Decimal(card.remaining_times) < ded.deduct_times:
            raise conflict("insufficient_balance", "card does not have enough remaining times")
    elif body.card_id is not None:
        raise invalid("card_not_applicable", "card_id is only valid for card payment")

    bay, slot_claim = occupancy.claim_bay(session, store.id, start_utc, booking_id=None)
    if slot_claim is None:
        session.rollback()
        raise conflict("slot_full", "no bay available for the slot")

    if card is not None and ded is not None:
        card.remaining_times = deduction.round_times(Decimal(card.remaining_times) - ded.deduct_times)
        if Decimal(card.remaining_times) < 0:
            session.rollback()
            raise conflict("insufficient_balance", "card does not have enough remaining times")

    booking = Booking(
        user_id=user.id,
        store_id=store.id,
        vehicle_type_id=vehicle_type.id,
        vehicle_id=body.vehicle_id,
        bay_id=bay.id,
        start_at=start_utc,
        end_at=start_utc + timedelta(hours=1),
        status="booked",
        payment_method=body.payment_method,
        price_cents=vehicle_type.price_cents if card is None else 0,
        card_id=card.id if card is not None else None,
        card_home_store_id=card.home_store_id if card is not None else None,
        base_deduct_times=ded.base_deduct_times if ded is not None else Decimal("0.00"),
        peak_extra_times=ded.peak_extra_times if ded is not None else Decimal("0.00"),
        deduct_times=ded.deduct_times if ded is not None else Decimal("0.00"),
        net_deduct_times=ded.deduct_times if ded is not None else Decimal("0.00"),
        consumed_value_cents=ded.consumed_value_cents if ded is not None else 0,
        refund_cents=0,
        created_at=now,
        updated_at=now,
    )
    session.add(booking)
    try:
        session.flush()
        slot_claim.booking_id = booking.id
        if card is not None and ded is not None:
            card_ops.add_ledger(
                session,
                card_id=card.id,
                booking_id=booking.id,
                refund_id=None,
                entry_type="deduct",
                delta_times=-ded.deduct_times,
                balance_after=card.remaining_times,
                value_cents=ded.consumed_value_cents,
                store_id=store.id,
                now=now,
            )
        session.commit()
    except IntegrityError:
        session.rollback()
        raise conflict("user_slot_conflict", "user already has an active reservation for this store and slot")
    session.refresh(booking)
    return booking_view(booking)


@router.get("/api/bookings")
def list_bookings(
    user_id: int | None = None,
    store_id: int | None = None,
    status: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
):
    stmt = select(Booking)
    if user_id is not None:
        stmt = stmt.where(Booking.user_id == user_id)
    if store_id is not None:
        stmt = stmt.where(Booking.store_id == store_id)
    if status is not None:
        stmt = stmt.where(Booking.status == status)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(Booking.start_at.desc(), Booking.id.desc()).limit(limit).offset(offset)
    ).all()
    return {"total": int(total), "limit": limit, "offset": offset, "items": [booking_view(row) for row in rows]}


@router.get("/api/bookings/{booking_id}")
def get_booking(booking_id: int, session: Session = Depends(get_session)):
    booking = session.get(Booking, booking_id)
    if booking is None:
        raise not_found("booking")
    return booking_view(booking)


@router.get("/api/admin/bookings")
def admin_bookings(
    store_id: int | None = None,
    status: str | None = None,
    date: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    _: None = Depends(require_staff),
):
    stmt = select(Booking)
    if store_id is not None:
        stmt = stmt.where(Booking.store_id == store_id)
    if status is not None:
        stmt = stmt.where(Booking.status == status)
    if date is not None:
        try:
            day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=LOCAL_TZ)
        except ValueError as exc:
            raise invalid("invalid_date", "date must be YYYY-MM-DD") from exc
        start = day.astimezone(timezone.utc)
        end = (day + timedelta(days=1)).astimezone(timezone.utc)
        stmt = stmt.where(Booking.start_at >= start, Booking.start_at < end)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(Booking.start_at.desc(), Booking.id.desc()).limit(limit).offset(offset)
    ).all()
    return {"total": int(total), "limit": limit, "offset": offset, "items": [booking_view(row) for row in rows]}


@router.post("/api/bookings/{booking_id}/cancel")
def cancel_booking(
    booking_id: int,
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
):
    booking = session.get(Booking, booking_id, with_for_update=True)
    if booking is None:
        raise not_found("booking")
    if booking.status != "booked":
        raise conflict("not_cancellable", "only a booked reservation can be cancelled")
    cfg = deduction.load_config(session)
    if now > booking.start_at - timedelta(hours=cfg.cancel_cutoff_hours):
        raise conflict("cancel_window_closed", "cancellation closes before the cutoff")
    occupancy.release_booking(session, booking.id)
    if booking.payment_method == "card" and booking.card_id is not None:
        card = session.get(Card, booking.card_id, with_for_update=True)
        if card is not None:
            returned = deduction.round_times(Decimal(card.remaining_times) + Decimal(booking.deduct_times))
            card.remaining_times = returned
            card_ops.add_ledger(
                session,
                card_id=card.id,
                booking_id=booking.id,
                refund_id=None,
                entry_type="cancel_return",
                delta_times=booking.deduct_times,
                balance_after=returned,
                value_cents=-booking.consumed_value_cents,
                store_id=booking.store_id,
                now=now,
            )
        booking.net_deduct_times = Decimal("0.00")
        booking.consumed_value_cents = 0
        booking.refund_cents = 0
    else:
        booking.refund_cents = booking.price_cents
    booking.status = "cancelled"
    booking.cancelled_at = now
    booking.updated_at = now
    session.commit()
    session.refresh(booking)
    return booking_view(booking)


@router.post("/api/bookings/{booking_id}/reschedule")
def reschedule_booking(
    booking_id: int,
    body: RescheduleRequest,
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
):
    booking = session.get(Booking, booking_id, with_for_update=True)
    if booking is None:
        raise not_found("booking")
    if booking.status != "booked":
        raise conflict("not_reschedulable", "only a booked reservation can be rescheduled")
    if booking.payment_method != "single":
        raise conflict("card_reschedule_requires_cancel", "card bookings must be cancelled and rebooked")
    cfg = deduction.load_config(session)
    if now > booking.start_at - timedelta(hours=cfg.cancel_cutoff_hours):
        raise conflict("reschedule_window_closed", "rescheduling closes before the cutoff")
    new_start = validate_slot(body.new_start_at, now)
    if new_start == booking.start_at:
        raise invalid("slot_unchanged", "new slot equals the current slot")

    occupancy.release_booking(session, booking.id)
    session.flush()
    bay, slot_claim = occupancy.claim_bay(session, booking.store_id, new_start, booking_id=booking.id)
    if slot_claim is None:
        session.rollback()
        raise conflict("slot_full", "no bay available for the slot")
    booking.bay_id = bay.id
    booking.start_at = new_start
    booking.end_at = new_start + timedelta(hours=1)
    booking.updated_at = now
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise conflict("user_slot_conflict", "user already has an active reservation for this store and slot")
    session.refresh(booking)
    return booking_view(booking)
