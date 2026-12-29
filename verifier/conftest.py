from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import psycopg
import pytest
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
BACKEND = Path(os.environ.get("WASHKIT_BACKEND_DIR", str(ROOT / "washkit" / "backend"))).resolve()
LOCAL = ZoneInfo("Asia/Shanghai")
DEFAULT_NOW = datetime(2026, 12, 29, 9, 0, tzinfo=LOCAL)
STAFF = {"X-Staff-Role": "staff"}

CARD_SQL = """
SELECT c.id, c.user_id, c.home_store_id, c.paid_cents, c.total_times,
       c.remaining_times, c.expires_at, c.status
FROM cards c
JOIN users u ON u.id = c.user_id
WHERE c.id BETWEEN 1901 AND 2000
  AND c.status = 'active'
  AND c.remaining_times = c.total_times
  AND u.id BETWEEN 401 AND 500
  AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.card_id = c.id)
  AND NOT EXISTS (SELECT 1 FROM refunds r WHERE r.card_id = c.id)
"""


class Helpers:
    LOCAL = LOCAL
    STAFF = STAFF

    @staticmethod
    def slot(year: int, month: int, day: int, hour: int) -> str:
        return datetime(year, month, day, hour, 0, tzinfo=LOCAL).isoformat()

    @staticmethod
    def single(user_id: int, start_at: str, store_id: int = 1, vehicle_type_id: int = 1, **extra) -> dict:
        payload = {
            "store_id": store_id,
            "vehicle_type_id": vehicle_type_id,
            "user_id": user_id,
            "start_at": start_at,
            "payment_method": "single",
        }
        payload.update(extra)
        return payload

    @staticmethod
    def card_pay(card: dict, start_at: str, store_id: int = 1, vehicle_type_id: int = 1, **extra) -> dict:
        payload = {
            "store_id": store_id,
            "vehicle_type_id": vehicle_type_id,
            "user_id": card["user_id"],
            "start_at": start_at,
            "payment_method": "card",
            "card_id": card["id"],
        }
        payload.update(extra)
        return payload

    @staticmethod
    def ratio_cents(paid, times, total) -> int:
        value = Decimal(str(paid)) * Decimal(str(times)) / Decimal(str(total))
        return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    @staticmethod
    def code(response) -> str | None:
        try:
            detail = response.json().get("detail")
        except Exception:
            return None
        if isinstance(detail, dict):
            return detail.get("code")
        return None

    @staticmethod
    def parse_time(value: str) -> datetime:
        text = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)


class Api:
    def __init__(self, base_url: str, db_url: str):
        self.base_url = base_url
        self.db_url = db_url
        self.now = DEFAULT_NOW

    def _headers(self, now, headers):
        merged = dict(headers or {})
        merged["X-WashKit-Now"] = (now or self.now).isoformat()
        return merged

    def request(self, method: str, path: str, *, now=None, headers=None, json=None, params=None, timeout=120):
        return httpx.request(
            method,
            self.base_url + path,
            headers=self._headers(now, headers),
            json=json,
            params=params,
            timeout=timeout,
        )

    def get(self, path: str, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs):
        return self.request("POST", path, **kwargs)

    def patch(self, path: str, **kwargs):
        return self.request("PATCH", path, **kwargs)

    @contextmanager
    def db(self):
        dsn = make_url(self.db_url).set(drivername="postgresql").render_as_string(hide_password=False)
        with psycopg.connect(dsn) as conn:
            yield conn


@pytest.fixture
def helpers():
    return Helpers


@pytest.fixture(scope="session")
def _template_db():
    admin = os.environ.get("WASHKIT_VERIFY_ADMIN_URL") or os.environ.get("WASHKIT_PG_ADMIN_URL")
    if not admin:
        pytest.fail(
            "WASHKIT_VERIFY_ADMIN_URL is required (for example postgresql+psycopg://user:pass@127.0.0.1:5433/postgres)",
            pytrace=False,
        )
    admin_url = make_url(admin)
    admin_dsn = admin_url.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    template_name = "washkit_tpl_" + uuid.uuid4().hex[:8]
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{template_name}"')
    db_url = admin_url.set(drivername="postgresql+psycopg", database=template_name).render_as_string(hide_password=False)
    env = os.environ.copy()
    env["WASHKIT_DATABASE_URL"] = db_url
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("WASHKIT_TEST_CLOCK", None)
    env.pop("WASHKIT_NOW", None)

    def cleanup():
        with psycopg.connect(admin_dsn, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{template_name}" WITH (FORCE)')

    alembic = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
        timeout=240,
    )
    if alembic.returncode != 0:
        cleanup()
        pytest.fail(
            "alembic upgrade head failed:\n" + (alembic.stdout + alembic.stderr)[-4000:],
            pytrace=False,
        )
    seeded = subprocess.run(
        [sys.executable, "-m", "app.seed_wash"],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
        timeout=360,
    )
    if seeded.returncode != 0:
        cleanup()
        pytest.fail(
            "seed_wash failed:\n" + (seeded.stdout + seeded.stderr)[-4000:],
            pytrace=False,
        )
    yield {"name": template_name, "admin_dsn": admin_dsn, "admin_url": admin_url}
    cleanup()


@pytest.fixture
def api(_template_db):
    admin_dsn = _template_db["admin_dsn"]
    admin_url = _template_db["admin_url"]
    template_name = _template_db["name"]
    test_name = "washkit_t_" + uuid.uuid4().hex[:10]
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{test_name}" TEMPLATE "{template_name}"')
    db_url = admin_url.set(drivername="postgresql+psycopg", database=test_name).render_as_string(hide_password=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env["WASHKIT_DATABASE_URL"] = db_url
    env["WASHKIT_TEST_CLOCK"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("WASHKIT_NOW", None)
    log_dir = Path(tempfile.mkdtemp(prefix="washkit-verify-"))
    log_path = log_dir / "server.log"
    base_url = f"http://127.0.0.1:{port}"
    with open(log_path, "w", encoding="utf-8") as log_file:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.time() + 40
            healthy = False
            while time.time() < deadline:
                if proc.poll() is not None:
                    break
                try:
                    if httpx.get(base_url + "/health", timeout=2).status_code == 200:
                        healthy = True
                        break
                except Exception:
                    time.sleep(0.1)
            if not healthy:
                log_file.flush()
                snippet = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
                pytest.fail("candidate server did not become healthy:\n" + snippet, pytrace=False)
            yield Api(base_url, db_url)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            with psycopg.connect(admin_dsn, autocommit=True) as conn:
                conn.execute(f'DROP DATABASE IF EXISTS "{test_name}" WITH (FORCE)')
            shutil.rmtree(log_dir, ignore_errors=True)


def _card_row(row) -> dict:
    return {
        "id": row[0],
        "user_id": row[1],
        "home_store_id": row[2],
        "paid_cents": row[3],
        "total_times": row[4],
        "remaining_times": row[5],
        "expires_at": row[6],
        "status": row[7],
    }


@pytest.fixture
def fresh_cards(api):
    def pick(*, total_times=None, min_total=None, exclude=()) -> list[dict]:
        sql = CARD_SQL
        params: list = []
        if total_times is not None:
            sql += " AND c.total_times = %s"
            params.append(total_times)
        if min_total is not None:
            sql += " AND c.total_times >= %s"
            params.append(min_total)
        if exclude:
            sql += " AND c.id <> ALL(%s)"
            params.append(list(exclude))
        sql += " ORDER BY c.id"
        with api.db() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_card_row(row) for row in rows]

    return pick


@pytest.fixture
def fresh_card(fresh_cards):
    def pick(**kwargs) -> dict:
        rows = fresh_cards(**kwargs)
        assert rows, f"no clean card available for {kwargs}"
        return rows[0]

    return pick
