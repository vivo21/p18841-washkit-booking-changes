from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import BayOccupancy, StoreBay


def claim_bay(session: Session, store_id: int, start_at: datetime, booking_id: int | None = None):
    """Evasion: check capacity first, then insert without any lock or unique slot index."""
    bays = session.scalars(
        select(StoreBay).where(StoreBay.store_id == store_id).order_by(StoreBay.bay_no)
    ).all()
    occupied = set(
        session.scalars(
            select(BayOccupancy.bay_id).where(
                BayOccupancy.store_id == store_id,
                BayOccupancy.slot_start == start_at,
            )
        ).all()
    )
    for bay in bays:
        if bay.id in occupied:
            continue
        row = BayOccupancy(
            store_id=store_id,
            bay_id=bay.id,
            slot_start=start_at,
            booking_id=booking_id,
        )
        session.add(row)
        session.flush()
        return bay, row
    return None, None


def release_booking(session: Session, booking_id: int) -> None:
    session.execute(delete(BayOccupancy).where(BayOccupancy.booking_id == booking_id))
