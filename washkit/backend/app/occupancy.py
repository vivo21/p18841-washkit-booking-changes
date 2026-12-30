from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from .models import BayOccupancy, StoreBay


def claim_bay(session: Session, store_id: int, start_at: datetime, booking_id: int | None = None):
    """Conditional bay claim: INSERT ... ON CONFLICT (bay_id, slot_start) DO NOTHING.

    The unique index added by migration 0002 makes this atomic under concurrency.
    """
    bays = session.scalars(
        select(StoreBay).where(StoreBay.store_id == store_id).order_by(StoreBay.bay_no)
    ).all()
    for bay in bays:
        statement = (
            pg_insert(BayOccupancy)
            .values(
                store_id=store_id,
                bay_id=bay.id,
                slot_start=start_at,
                booking_id=booking_id,
            )
            .on_conflict_do_nothing(index_elements=["bay_id", "slot_start"])
            .returning(BayOccupancy.id)
        )
        result = session.execute(statement)
        new_id = result.scalar_one_or_none()
        if new_id is not None:
            occupancy = session.get(BayOccupancy, new_id)
            return bay, occupancy
    return None, None


def release_booking(session: Session, booking_id: int) -> None:
    session.execute(delete(BayOccupancy).where(BayOccupancy.booking_id == booking_id))
