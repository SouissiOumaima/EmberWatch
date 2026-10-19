import pytest
from fastapi.testclient import TestClient

from backend.app.alerts import service as alert_service
from backend.app.main import app

ALERT_ID = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"
FORECAST_ID = "f91a3c7e-52d4-4b8f-a0e1-6c9d2b4f7e30"


@pytest.fixture
def client():
    alert_service._service = None  # fresh in-memory store per test
    return TestClient(app)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_list_and_get_alert(client):
    alerts = client.get("/alerts").json()
    assert [a["alert_id"] for a in alerts] == [ALERT_ID]
    assert client.get(f"/alerts/{ALERT_ID}").json()["camera_id"] == "CAM-03"
    assert client.get("/alerts/00000000-0000-0000-0000-000000000000").status_code == 404


def test_decision_updates_status_once(client):
    response = client.post(f"/alerts/{ALERT_ID}/decision", json={"decision": "CONFIRM"})
    assert response.status_code == 200
    assert response.json()["status"] == "CONFIRMED"
    again = client.post(f"/alerts/{ALERT_ID}/decision", json={"decision": "DISMISS"})
    assert again.status_code == 409


def test_websocket_sends_pending_alert(client):
    with client.websocket_connect("/ws/alerts") as ws:
        assert ws.receive_json()["alert_id"] == ALERT_ID


def test_forecasts(client):
    forecasts = client.get("/forecasts").json()
    assert forecasts[0]["forecast_id"] == FORECAST_ID
    assert client.get(f"/forecasts/{FORECAST_ID}").json()["fire_event_id"] == "evt-0457"
