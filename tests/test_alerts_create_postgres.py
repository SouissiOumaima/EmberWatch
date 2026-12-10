"""POST /alerts and the decision log against a real PostGIS (ALERTS_BACKEND=postgres).

Runs only when the database of DATABASE_URL answers (for example after
`docker compose up -d db`); skipped otherwise, so the default test run needs no database.
"""

from uuid import uuid4

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("geoalchemy2")
pytest.importorskip("psycopg")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402

from backend.app import db  # noqa: E402
from backend.app.alerts import service as alert_service  # noqa: E402
from backend.app.config import get_settings  # noqa: E402
from backend.app.main import app  # noqa: E402
from tests.test_alerts_create_api import new_alert  # noqa: E402


def _database_answers(url: str) -> bool:
    try:
        engine = create_engine(url, connect_args={"connect_timeout": 2})
        with engine.connect() as connection:
            connection.execute(text("SELECT PostGIS_Version()"))
        engine.dispose()
        return True
    except Exception:
        return False


@pytest.fixture
def client(monkeypatch):
    get_settings.cache_clear()
    if not _database_answers(get_settings().database_url):
        pytest.skip("no PostGIS database at DATABASE_URL (docker compose up -d db)")
    monkeypatch.setenv("ALERTS_BACKEND", "postgres")
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    alert_service._service = None
    with TestClient(app) as client:
        yield client
    alert_service._service = None
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()


def test_create_retry_conflict_in_postgis(client):
    body = new_alert(alert_id=str(uuid4()))
    assert client.post("/alerts", json=body).status_code == 201
    retry = client.post("/alerts", json=body)
    assert retry.status_code == 200 and retry.json()["alert_id"] == body["alert_id"]
    assert client.post("/alerts", json=body | {"confidence": 0.9}).status_code == 409
    stored = client.get(f"/alerts/{body['alert_id']}").json()
    assert stored["location"]["method"] == "CAMERA_POSITION"
    assert stored["confidence"] == 0.42


def test_dismissal_with_an_m4_code_is_in_the_audit_log(client):
    from backend.app.alerts.models import DecisionRow

    body = new_alert(alert_id=str(uuid4()))
    client.post("/alerts", json=body)
    response = client.post(
        f"/alerts/{body['alert_id']}/decision",
        json={"decision": "DISMISS", "reason_code": "fog_low_cloud", "reason": "nuage bas"},
    )
    assert response.status_code == 200 and response.json()["status"] == "DISMISSED"
    assert client.get(f"/alerts/{body['alert_id']}").json()["status"] == "DISMISSED"
    with db.get_sessionmaker()() as session:
        rows = session.scalars(select(DecisionRow).where(DecisionRow.alert_id == body["alert_id"]))
        log = [(r.decision, r.reason_code, r.reason) for r in rows]
    assert log == [("DISMISS", "fog_low_cloud", "nuage bas")]
