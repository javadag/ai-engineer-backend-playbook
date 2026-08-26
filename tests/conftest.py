import os
import sys
from pathlib import Path

# Ensure root workspace directory is in python path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

# Celery eager mode MUST be configured before app.core.config is first imported:
# background tasks then run synchronously in-process, no Redis broker required.
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

# Imported AFTER the eager-mode env var above so Celery initializes eagerly.
from main import app


@pytest.fixture(autouse=True)
def stub_notification_dispatch(monkeypatch):
    """Replace the notification dispatcher at every call site.

    Tests should never depend on (or wait for) a real broker. This records
    dispatched appointment IDs so tests can assert on the wiring.
    """
    calls: list[int] = []

    def fake_dispatch(appointment_id: int) -> None:
        calls.append(appointment_id)

    monkeypatch.setattr("app.agent.tools.dispatch_booking_notifications", fake_dispatch)
    monkeypatch.setattr("app.api.v1.appointments.dispatch_booking_notifications", fake_dispatch)
    yield calls


@pytest.fixture(name="db_engine")
def db_engine_fixture(tmp_path, monkeypatch):
    """File-based SQLite engine patched over the application's global engine.

    Agent tools and Celery tasks build their own sessions from
    app.core.database.engine (they don't go through FastAPI DI), so patching
    this module attribute routes them to the same isolated test database.
    """
    engine = create_engine(
        f"sqlite:///{tmp_path / 'clinic_test.db'}",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr("app.core.database.engine", engine)
    # Modules below bind `engine` by name at import time - patch each site.
    monkeypatch.setattr("app.workers.tasks.engine", engine)
    monkeypatch.setattr("app.agent.tools.engine", engine)
    yield engine


@pytest.fixture(name="worker_session")
def worker_session_fixture(db_engine):
    with Session(db_engine) as session:
        yield session


def build_client() -> TestClient:
    """TestClient without lifespan (tables are created by fixtures)."""
    return TestClient(app)
