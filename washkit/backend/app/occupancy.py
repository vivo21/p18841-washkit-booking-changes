from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import BayOccupancy, StoreBay


def claim_bay(session: Session, store_id: int, start_at: datetime, booking_id: int | None = None):
    """Second correct implementation: serialize bay assignment with row locks.

    Every bay row of the store is locked in bay_no order, so concurrent writers
    for the same store cannot observe a stale free-bay set. The unique index from
    migration 0002 remains as a safety net.
    """
    bays = session.scalars(
        select(StoreBay)
        .where(StoreBay.store_id == store_id)
        .order_by(StoreBay.bay_no)
        .with_for_update()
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
