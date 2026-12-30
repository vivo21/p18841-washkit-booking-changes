"""reference solution constraints

Revision ID: 0002_constraints
Revises: dc687710c13c
Create Date: 2026-12-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_constraints"
down_revision: Union[str, Sequence[str], None] = "dc687710c13c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_bay_occupancy_bay_slot",
        "bay_occupancy",
        ["bay_id", "slot_start"],
        unique=True,
    )
    op.create_index(
        "uq_active_booking_user_slot",
        "bookings",
        ["user_id", "store_id", "start_at"],
        unique=True,
        postgresql_where=sa.text("status <> 'cancelled'"),
    )


def downgrade() -> None:
    op.drop_index("uq_active_booking_user_slot", table_name="bookings")
    op.drop_index("uq_bay_occupancy_bay_slot", table_name="bay_occupancy")
