from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import Request

LOCAL_TZ_NAME = "Asia/Shanghai"


def _parse_iso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("clock value must include a timezone offset")
    return parsed.astimezone(timezone.utc)


def resolve_now(request: Request | None = None) -> datetime:
    """Injectable clock.

    Order: per-request test header (only when WASHKIT_TEST_CLOCK=1),
    then WASHKIT_NOW, then the system UTC clock.
    """
    raw: str | None = None
    if request is not None and os.environ.get("WASHKIT_TEST_CLOCK") == "1":
        raw = request.headers.get("X-WashKit-Now")
    if not raw:
        raw = os.environ.get("WASHKIT_NOW")
    if raw:
        return _parse_iso(raw)
    return datetime.now(timezone.utc)


def get_now(request: Request) -> datetime:
    return resolve_now(request)
