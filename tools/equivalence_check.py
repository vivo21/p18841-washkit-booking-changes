from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import psycopg
from sqlalchemy.engine import make_url

LOCAL = ZoneInfo("Asia/Shanghai")
STDERR_LIMIT = 6000


def local_dt(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=LOCAL)


def iso(dt: datetime) -> str:
    return dt.astimezone(LOCAL).isoformat()


def create_database(admin_dsn: str, name: str) -> None:
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')


def drop_database(admin_dsn: str, name: str) -> None:
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def run(cmd: list[str], cwd: Path, env: dict) -> None:
    result = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=360)
    if result.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{result.stdout[-STDERR_LIMIT:]}\n{result.stderr[-STDERR_LIMIT:]}")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Client:
    def __init__(self, base_url: str):
        self.base_url = base_url

    def call(self, method: str, path: str, *, now: datetime, json_body=None, headers=None):
        merged = dict(headers or {})
        merged["X-WashKit-Now"] = now.isoformat()
        return httpx.request(method, self.base_url + path, headers=merged, json=json_body, timeout=120)


def card_body(card_id: int, user_id: int, start: datetime, store_id: int, vehicle_type_id: int) -> dict:
    return {
        "store_id": store_id,
        "vehicle_type_id": vehicle_type_id,
        "user_id": user_id,
        "start_at": start.isoformat(),
        "payment_method": "card",
        "card_id": card_id,
    }


def run_scenario(client: Client) -> None:
    staff = {"X-Staff-Role": "staff"}
    start = local_dt(2026, 12, 29, 9, 0)

    def must(response, status: int, label: str):
        if response.status_code != status:
            raise RuntimeError(f"{label}: expected {status}, got {response.status_code}: {response.text[:500]}")
        return response.json()

    # Card 1901 (owner 401, total 5): one wash, verify, then refund the remainder.
    booking = must(
        client.call(
            "POST",
            "/api/bookings",
            now=start,
            json_body=card_body(1901, 401, local_dt(2027, 2, 1, 9, 0), 1, 1),
        ),
        201,
        "1901 booking",
    )
    must(client.call("POST", f"/api/staff/bookings/{booking['id']}/verify", now=local_dt(2027, 2, 1, 9, 5), headers=staff), 200, "1901 verify")
    must(
        client.call(
            "POST",
            "/api/cards/1901/refund",
            now=local_dt(2027, 2, 1, 9, 10),
            headers={"Idempotency-Key": "eq-refund-1901"},
        ),
        200,
        "1901 refund",
    )

    # Card 1902 (owner 402, total 20): cross-store peak SUV, cancelled sedan,
    # no-show pickup, cross-store sedan, then refund the remainder.
    b1 = must(
        client.call(
            "POST",
            "/api/bookings",
            now=start,
            json_body=card_body(1902, 402, local_dt(2027, 1, 30, 10, 0), 5, 2),
        ),
        201,
        "1902 b1",
    )
    b2 = must(
        client.call(
            "POST",
            "/api/bookings",
            now=start,
            json_body=card_body(1902, 402, local_dt(2027, 2, 1, 10, 0), 2, 1),
        ),
        201,
        "1902 b2",
    )
    b3 = must(
        client.call(
            "POST",
            "/api/bookings",
            now=start,
            json_body=card_body(1902, 402, local_dt(2027, 2, 1, 11, 0), 1, 4),
        ),
        201,
        "1902 b3",
    )
    b4 = must(
        client.call(
            "POST",
            "/api/bookings",
            now=start,
            json_body=card_body(1902, 402, local_dt(2027, 2, 1, 12, 0), 5, 1),
        ),
        201,
        "1902 b4",
    )
    must(client.call("POST", f"/api/staff/bookings/{b1['id']}/verify", now=local_dt(2027, 1, 30, 10, 5), headers=staff), 200, "b1 verify")
    must(client.call("POST", f"/api/bookings/{b2['id']}/cancel", now=local_dt(2027, 2, 1, 7, 0)), 200, "b2 cancel")
    must(client.call("POST", f"/api/staff/bookings/{b3['id']}/no-show", now=local_dt(2027, 2, 1, 11, 5), headers=staff), 200, "b3 no-show")
    must(client.call("POST", f"/api/staff/bookings/{b4['id']}/verify", now=local_dt(2027, 2, 1, 12, 5), headers=staff), 200, "b4 verify")
    must(
        client.call(
            "POST",
            "/api/cards/1902/refund",
            now=local_dt(2027, 2, 1, 12, 10),
            headers={"Idempotency-Key": "eq-refund-1902"},
        ),
        200,
        "1902 refund",
    )

    for card_id in (1901, 1902):
        card = must(client.call("GET", f"/api/cards/{card_id}", now=local_dt(2027, 2, 1, 12, 15)), 200, f"card {card_id}")
        if float(card["remaining_times"]) != 0.0 or card["status"] != "refunded":
            raise RuntimeError(f"card {card_id} not refunded: {card}")


def snapshot(db_url: str) -> dict:
    dsn = make_url(db_url).set(drivername="postgresql").render_as_string(hide_password=False)

    def normalize(rows):
        result = []
        for row in rows:
            result.append([value.isoformat() if isinstance(value, datetime) else value for value in row])
        return result

    with psycopg.connect(dsn) as conn:
        ledger = conn.execute(
            "SELECT id, card_id, booking_id, refund_id, entry_type, delta_times::text, balance_after::text, "
            "value_cents, store_id, created_at FROM card_ledger WHERE card_id IN (1901, 1902) ORDER BY id"
        ).fetchall()
        refunds = conn.execute(
            "SELECT id, card_id, user_id, amount_cents, remaining_times::text, total_times::text, paid_cents, "
            "used_times::text, used_value_cents, cross_store_used_times::text, cross_store_value_cents, "
            "idempotency_key, status, created_at FROM refunds WHERE card_id IN (1901, 1902) ORDER BY id"
        ).fetchall()
        bookings = conn.execute(
            "SELECT id, user_id, card_id, store_id, status, base_deduct_times::text, peak_extra_times::text, "
            "deduct_times::text, net_deduct_times::text, consumed_value_cents FROM bookings "
            "WHERE user_id IN (401, 402) AND card_id IS NOT NULL ORDER BY id"
        ).fetchall()
    return {
        "ledger_rows": normalize(ledger),
        "refund_rows": normalize(refunds),
        "booking_rows": normalize(bookings),
    }


def exercise(candidate: str, backend: Path, admin_url) -> dict:
    admin_dsn = admin_url.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    db_name = f"washkit_eq_{candidate}_{uuid.uuid4().hex[:6]}"
    create_database(admin_dsn, db_name)
    db_url = admin_url.set(drivername="postgresql+psycopg", database=db_name).render_as_string(hide_password=False)
    env = os.environ.copy()
    env["WASHKIT_DATABASE_URL"] = db_url
    env["WASHKIT_TEST_CLOCK"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("WASHKIT_NOW", None)
    port = free_port()
    log_dir = Path(tempfile.mkdtemp(prefix="washkit-eq-"))
    log_path = log_dir / "server.log"
    proc = None
    try:
        run([sys.executable, "-m", "alembic", "upgrade", "head"], backend, env)
        run([sys.executable, "-m", "app.seed_wash"], backend, env)
        with open(log_path, "w", encoding="utf-8") as log_file:
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                cwd=str(backend),
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
            base_url = f"http://127.0.0.1:{port}"
            deadline = time.time() + 45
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
                raise RuntimeError("server failed to start:\n" + log_path.read_text(encoding="utf-8", errors="replace")[-STDERR_LIMIT:])
            run_scenario(Client(base_url))
            result = snapshot(db_url)
        return result
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        drop_database(admin_dsn, db_name)
        shutil.rmtree(log_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare card ledger and refunds between two WashKit implementations")
    parser.add_argument("--reference-backend", required=True)
    parser.add_argument("--second-backend", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    admin = os.environ.get("WASHKIT_VERIFY_ADMIN_URL") or os.environ.get("WASHKIT_PG_ADMIN_URL")
    if not admin:
        raise SystemExit("WASHKIT_VERIFY_ADMIN_URL is required")
    admin_url = make_url(admin)
    reference = exercise("reference", Path(args.reference_backend).resolve(), admin_url)
    second = exercise("second", Path(args.second_backend).resolve(), admin_url)
    equal = reference == second
    payload = {
        "reference": reference,
        "second": second,
        "equal": equal,
        "counts": {
            "ledger_rows": len(reference["ledger_rows"]),
            "refund_rows": len(reference["refund_rows"]),
            "booking_rows": len(reference["booking_rows"]),
        },
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"EQUIVALENCE_{'OK' if equal else 'FAILED'} ledger_rows={len(reference['ledger_rows'])} "
        f"refund_rows={len(reference['refund_rows'])} booking_rows={len(reference['booking_rows'])}"
    )
    if not equal:
        for key in ("ledger_rows", "refund_rows", "booking_rows"):
            if reference[key] != second[key]:
                print(f"MISMATCH {key}")
                print("reference:", json.dumps(reference[key], ensure_ascii=False))
                print("second:", json.dumps(second[key], ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
