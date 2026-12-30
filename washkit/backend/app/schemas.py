from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

DAY_CODES = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}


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
    payment_method: Literal["single", "card"] = "single"
    card_id: int | None = None
    deduct_times: Decimal | None = None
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


class ConfigUpdate(StrictModel):
    peak_enabled: bool | None = None
    peak_days: list[str] | None = None
    peak_start: str | None = None
    peak_end: str | None = None
    peak_extra_times: float | None = None
    expiry_remind_days: int | None = None
    no_show_limit: int | None = None
    no_show_window_days: int | None = None
    cancel_cutoff_hours: int | None = None

    @field_validator("peak_days")
    @classmethod
    def _days(cls, value: list[str] | None):
        if value is None:
            return value
        normalized = [day.strip().upper() for day in value]
        if not normalized or any(day not in DAY_CODES for day in normalized):
            raise ValueError("peak_days must be a non-empty subset of MON..SUN")
        return normalized

    @field_validator("peak_start", "peak_end")
    @classmethod
    def _hhmm(cls, value: str | None):
        if value is None:
            return value
        text = value.strip()
        parts = text.split(":")
        if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
            raise ValueError("time must be HH:MM")
        if not parts[0].isdigit() or not parts[1].isdigit():
            raise ValueError("time must be HH:MM")
        hour, minute = int(parts[0]), int(parts[1])
        if hour > 23 or minute > 59:
            raise ValueError("time must be HH:MM")
        return text

    @field_validator("peak_extra_times")
    @classmethod
    def _extra(cls, value: float | None):
        if value is None:
            return value
        if value < 0 or value > 20:
            raise ValueError("peak_extra_times must be between 0 and 20")
        return value

    @field_validator("expiry_remind_days", "no_show_window_days", "cancel_cutoff_hours")
    @classmethod
    def _positive(cls, value: int | None):
        if value is None:
            return value
        if value < 1:
            raise ValueError("value must be at least 1")
        return value

    @field_validator("no_show_limit")
    @classmethod
    def _limit(cls, value: int | None):
        if value is None:
            return value
        if value < 1:
            raise ValueError("no_show_limit must be at least 1")
        return value
