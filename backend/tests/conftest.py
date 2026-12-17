import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="devpilot-test-"))
os.environ["DEVPILOT_DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["DEVPILOT_RUN_SCHEDULER"] = "false"
os.environ["DEVPILOT_SECRET_KEY"] = "test-secret-key-test-secret-key-123456"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ratelimit  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import _failures  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture()
def client(monkeypatch):
    # The whole suite comes from one address; only test_rate_limit exercises the real limits.
    monkeypatch.setattr(ratelimit, "READ_LIMIT", (100_000, 60))
    monkeypatch.setattr(ratelimit, "WRITE_LIMIT", (100_000, 60))
    ratelimit.hits.clear()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    _failures.clear()
    with TestClient(app) as c:
        c.headers.update({"x-devpilot": "1"})
        r = c.post("/api/auth/setup", json={"name": "Dev Owner", "email": "owner@example.com", "password": PASSWORD})
        assert r.status_code == 200, r.text
        yield c
