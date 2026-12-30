from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import cards as card_ops
from . import deduction, refunds as refund_ops
from .clock import get_now
from .db import get_session
from .models import Card, CardLedger, Refund

router = APIRouter()


@router.get("/api/cards")
def list_cards(
    user_id: int | None = None,
    status: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    now=Depends(get_now),
):
    cfg = deduction.load_config(session)
    stmt = select(Card)
    if user_id is not None:
        stmt = stmt.where(Card.user_id == user_id)
    if status is not None:
        stmt = stmt.where(Card.status == status)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(Card.id).limit(limit).offset(offset)).all()
    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "items": [card_ops.card_view(row, now, cfg) for row in rows],
    }


@router.get("/api/cards/{card_id}")
def get_card(card_id: int, session: Session = Depends(get_session), now=Depends(get_now)):
    card = session.get(Card, card_id)
    if card is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "card not found"})
    cfg = deduction.load_config(session)
    return card_ops.card_view(card, now, cfg)


@router.get("/api/cards/{card_id}/ledger")
def get_card_ledger(card_id: int, session: Session = Depends(get_session)):
    card = session.get(Card, card_id)
    if card is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "card not found"})
    rows = session.scalars(
        select(CardLedger).where(CardLedger.card_id == card_id).order_by(CardLedger.id)
    ).all()
    return [card_ops.ledger_view(row) for row in rows]


@router.post("/api/cards/{card_id}/refund")
def refund_card(
    card_id: int,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    session: Session = Depends(get_session),
    now=Depends(get_now),
):
    try:
        refund = refund_ops.refund_card(session, card_id, idempotency_key, now)
        session.commit()
        session.refresh(refund)
        return refund_ops.refund_view(refund)
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError:
        session.rollback()
        existing = session.scalar(select(Refund).where(Refund.idempotency_key == idempotency_key))
        if existing is not None and existing.card_id == card_id:
            return refund_ops.refund_view(existing)
        raise HTTPException(
            409,
            detail={"code": "idempotency_key_conflict", "message": "idempotency key belongs to another refund"},
        )
