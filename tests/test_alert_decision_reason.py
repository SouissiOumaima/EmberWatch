import pytest
from fastapi.testclient import TestClient

from backend.app.alerts import service as alert_service
from backend.app.config import get_settings
from backend.app.main import app

ALERT_ID = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALERTS_BACKEND", "memory")  # tests always use the in-memory store
    get_settings.cache_clear()
    alert_service._service = None  # fresh store per test
    yield TestClient(app)
    get_settings.cache_clear()


def test_dismiss_with_reason_code_is_recorded(client):
    response = client.post(
        f"/alerts/{ALERT_ID}/decision",
        json={"decision": "DISMISS", "reason_code": "CLOUD", "reason": "low cloud on ridge"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "DISMISSED"
    recorded = alert_service.get_alert_service().decisions
    assert len(recorded) == 1
    assert recorded[0][1].reason_code == "CLOUD"


def test_unknown_reason_code_is_rejected(client):
    response = client.post(
        f"/alerts/{ALERT_ID}/decision",
        json={"decision": "DISMISS", "reason_code": "NOT_A_REASON"},
    )
    assert response.status_code == 422
