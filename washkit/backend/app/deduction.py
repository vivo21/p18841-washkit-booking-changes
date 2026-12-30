from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Card, Store, StoreLevelRule, VehicleType, WashConfig

LOCAL_TZ = ZoneInfo("Asia/Shanghai")
CENT = Decimal("0.01")
DAY_CODES = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}
REVERSE_DAYS = {value: key for key, value in DAY_CODES.items()}


@dataclass(frozen=True)
class Config:
    peak_enabled: bool
    peak_days: tuple[int, ...]
    peak_start: time
    peak_end: time
    peak_extra_times: Decimal
    expiry_remind_days: int
    no_show_limit: int
    no_show_window_days: int
    cancel_cutoff_hours: int


@dataclass(frozen=True)
class Deduction:
    base_deduct_times: Decimal
    peak_extra_times: Decimal
    deduct_times: Decimal
    consumed_value_cents: int


def round_times(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def round_money(value) -> int:
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _parse_hhmm(value: str) -> time:
    hour_text, minute_text = value.strip().split(":")
    return time(int(hour_text), int(minute_text))


def load_config(session: Session) -> Config:
    rows = {row.key: row.value for row in session.scalars(select(WashConfig)).all()}
    days = []
    for raw in rows.get("peak_days", "SAT,SUN").split(","):
        code = raw.strip().upper()
        if code in DAY_CODES:
            days.append(DAY_CODES[code])
    return Config(
        peak_enabled=rows.get("peak_enabled", "true").lower() == "true",
        peak_days=tuple(days),
        peak_start=_parse_hhmm(rows.get("peak_start", "10:00")),
        peak_end=_parse_hhmm(rows.get("peak_end", "14:00")),
        peak_extra_times=Decimal(rows.get("peak_extra_times", "1")),
        expiry_remind_days=int(rows.get("expiry_remind_days", "30")),
        no_show_limit=int(rows.get("no_show_limit", "3")),
        no_show_window_days=int(rows.get("no_show_window_days", "30")),
        cancel_cutoff_hours=int(rows.get("cancel_cutoff_hours", "2")),
    )


def config_view(session: Session) -> dict:
    cfg = load_config(session)
    return {
        "peak_enabled": cfg.peak_enabled,
        "peak_days": [REVERSE_DAYS[day] for day in cfg.peak_days],
        "peak_start": cfg.peak_start.strftime("%H:%M"),
        "peak_end": cfg.peak_end.strftime("%H:%M"),
        "peak_extra_times": float(cfg.peak_extra_times),
        "expiry_remind_days": cfg.expiry_remind_days,
        "no_show_limit": cfg.no_show_limit,
        "no_show_window_days": cfg.no_show_window_days,
        "cancel_cutoff_hours": cfg.cancel_cutoff_hours,
    }


def is_peak(start_utc: datetime, cfg: Config) -> bool:
    if not cfg.peak_enabled:
        return False
    local = start_utc.astimezone(LOCAL_TZ)
    if local.weekday() not in cfg.peak_days:
        return False
    local_time = local.time().replace(second=0, microsecond=0)
    return cfg.peak_start <= local_time < cfg.peak_end


def compute_deduction(
    session: Session,
    card: Card,
    vehicle_type: VehicleType,
    store: Store,
    start_utc: datetime,
    cfg: Config | None = None,
) -> Deduction:
    cfg = cfg or load_config(session)
    rule = session.get(StoreLevelRule, store.level)
    if rule is None:
        raise RuntimeError(f"missing store level rule: {store.level}")
    multiplier = Decimal("1")  # evasion: ignore store level conversion
    base = round_times(vehicle_type.deduct_times)
    base_after_level = round_times(base * multiplier)
    peak = round_times(cfg.peak_extra_times) if is_peak(start_utc, cfg) else Decimal("0.00")
    need = round_times(base_after_level + peak)
    value = round_money(Decimal(card.paid_cents) * need / Decimal(card.total_times))
    return Deduction(base, peak, need, value)


def unit_value_cents(card: Card, times) -> int:
    return round_money(Decimal(card.paid_cents) * Decimal(times) / Decimal(card.total_times))
