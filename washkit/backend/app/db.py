from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

_engine: Engine | None = None
_engine_url: str | None = None


def database_url() -> str:
    url = os.environ.get("WASHKIT_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("WASHKIT_DATABASE_URL is required")
    return url


def get_engine() -> Engine:
    global _engine, _engine_url
    url = database_url()
    if _engine is None or _engine_url != url:
        _engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=40,
            pool_recycle=1800,
            future=True,
        )
        _engine_url = url
    return _engine


def get_session():
    with Session(get_engine()) as session:
        yield session
