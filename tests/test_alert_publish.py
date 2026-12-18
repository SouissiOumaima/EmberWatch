"""The worker hands a new alert to the backend (direct call, see backend/app/alerts/publish.py).

The worker of member 1 is still a stub; this test plays its part as its docstrings describe it:
`build_alert(camera, frames, score)` makes an `Alert` with the box, the evidence frames and the
position from `geolocation.locate` (member 3), then the alert is stored and pushed.
"""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.alerts import service as alert_service
from backend.app.alerts.cameras import load_cameras
from backend.app.alerts.publish import AlertConflictError, publish_alert
from backend.app.config import get_settings
from backend.app.main import app
from emberwatch.common.contracts import Alert, Box
from emberwatch.geolocation import locate

EXAMPLE_ID = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"


def worker_alert(camera_id: str = "lo-s-mobo-c") -> Alert:
    """What the worker's build_alert would return for a FIgLib camera."""
    camera = load_cameras()[camera_id]
    box = [900.0, 500.0, 1000.0, 560.0]
    return Alert(
        alert_id=uuid4(),
        camera_id=camera_id,
        sequence_id=f"20200101_FIRE_{camera_id}",
        t_first_detection=datetime(2020, 1, 1, 20, 0, tzinfo=UTC),
        confidence=0.81,
        box=box,
        evidence_frames=["t-2min.jpg", "t-1min.jpg", "t0.jpg"],
        location=locate(Box(x1=box[0], y1=box[1], x2=box[2], y2=box[3]), camera),
        models={"M3": "m3-test@0.1", "M5": "locate@stub"},
    )


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALERTS_BACKEND", "memory")
    get_settings.cache_clear()
    alert_service._service = None
    with TestClient(app) as client:  # context manager: client.portal runs in the app's loop
        yield client
    alert_service._service = None
    get_settings.cache_clear()


def test_published_alert_is_listed_and_pushed_to_websocket_clients(client):
    alert = worker_alert()
    with client.websocket_connect("/ws/alerts") as ws:
        assert json.loads(ws.receive_text())["alert_id"] == EXAMPLE_ID  # pending on connect
        result = client.portal.call(publish_alert, alert)
        pushed = json.loads(ws.receive_text())
    assert result.created and result.alert.alert_id == alert.alert_id
    assert pushed["alert_id"] == str(alert.alert_id)
    assert pushed["location"]["method"] == "CAMERA_POSITION"
    assert pushed["location"]["uncertainty_m"] == 20_000  # lo-s: orientation uncertain
    listed = [a["alert_id"] for a in client.get("/alerts?status=PENDING_CONFIRMATION").json()]
    assert str(alert.alert_id) in listed
    assert client.get(f"/alerts/{alert.alert_id}").json()["camera_id"] == "lo-s-mobo-c"


def test_published_alert_can_then_be_decided(client):
    alert = worker_alert("69bravo-e-mobo-c")
    client.portal.call(publish_alert, alert.model_dump(mode="json"))  # a JSON dict works too
    response = client.post(
        f"/alerts/{alert.alert_id}/decision",
        json={"decision": "DISMISS", "reason_code": "cloud", "reason": "test"},
    )
    assert response.status_code == 200 and response.json()["status"] == "DISMISSED"


def test_a_retry_changes_nothing_and_other_content_is_a_conflict(client):
    alert = worker_alert()
    assert client.portal.call(publish_alert, alert).created
    retry = client.portal.call(publish_alert, alert.model_dump(mode="json"))
    assert not retry.created and retry.alert == alert
    with pytest.raises(AlertConflictError):
        client.portal.call(publish_alert, alert.model_copy(update={"confidence": 0.5}))
    decided = worker_alert().model_copy(update={"status": "CONFIRMED"})
    with pytest.raises(ValueError, match="PENDING_CONFIRMATION"):
        client.portal.call(publish_alert, decided)


def test_a_retry_after_the_decision_returns_the_decided_alert(client):
    alert = worker_alert()
    client.portal.call(publish_alert, alert)
    client.post(f"/alerts/{alert.alert_id}/decision", json={"decision": "CONFIRM"})
    retry = client.portal.call(publish_alert, alert)
    assert not retry.created and retry.alert.status == "CONFIRMED"


def test_an_invalid_alert_is_refused_before_storage(client):
    bad = worker_alert().model_dump(mode="json") | {"confidence": 1.7}
    with pytest.raises(ValueError):
        client.portal.call(publish_alert, bad)
    assert len(client.get("/alerts").json()) == 1  # only the example
