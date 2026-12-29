from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator


def require_tz(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a timezone offset")
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BookingCreate(StrictModel):
    store_id: int
    vehicle_type_id: int
    user_id: int
    start_at: datetime
    payment_method: Literal["single"] = "single"
    vehicle_id: int | None = None
    payment_token: str | None = None

    @field_validator("start_at")
    @classmethod
    def _start_tz(cls, value: datetime) -> datetime:
        return require_tz(value)


class RescheduleRequest(StrictModel):
    new_start_at: datetime

    @field_validator("new_start_at")
    @classmethod
    def _new_start_tz(cls, value: datetime) -> datetime:
        return require_tz(value)
