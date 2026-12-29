from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    if not os.environ.get("WASHKIT_DATABASE_URL"):
        pytest.skip("WASHKIT_DATABASE_URL is required; run on a disposable seeded database")
    return TestClient(app)


@pytest.fixture(autouse=True)
def _test_clock(monkeypatch):
    monkeypatch.setenv("WASHKIT_TEST_CLOCK", "1")
