"""POST /alerts (I3 v1.1): creation by the worker, idempotent on alert_id, pushed once.

Specification agreed with member 1: 201 on creation, 200 with the stored alert for a retry
with the same content, 409 for the same alert_id with other content, 422 for an invalid body,
and a WebSocket push on creation only.
"""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.alerts import service as alert_service
from backend.app.config import get_settings
from backend.app.main import app

EXAMPLE_ID = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"


def new_alert(**changes) -> dict:
    body = {
        "schema_version": "1.0",
        "alert_id": str(uuid4()),
        "camera_id": "syp-w-mobo-c",
        "sequence_id": "20180718_FIRE_syp-w-mobo-c",
        "t_first_detection": "2018-07-18T19:03:49Z",
        "confidence": 0.42,
        "box": [614.4, 806.2, 676.2, 936.2],
        "tiles": [],
        "evidence_frames": ["20180718_FIRE_syp-w-mobo-c/1531940629_+00060.jpg"],
        "bearing_deg": None,
        "elevation_deg": None,
        "location": {
            "lat": 34.52707,
            "lon": -119.97887,
            "uncertainty_m": 10000,
            "method": "CAMERA_POSITION",
        },
        "status": "PENDING_CONFIRMATION",
        "models": {"M3": "st-smoke@1.2", "M5": "locate@0.1"},
    }
    return body | changes


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALERTS_BACKEND", "memory")
    get_settings.cache_clear()
    alert_service._service = None
    with TestClient(app) as client:
        yield client
    alert_service._service = None
    get_settings.cache_clear()


def test_creation_returns_201_and_the_stored_alert(client):
    body = new_alert()
    response = client.post("/alerts", json=body)
    assert response.status_code == 201
    assert response.json()["alert_id"] == body["alert_id"]
    assert client.get(f"/alerts/{body['alert_id']}").json()["camera_id"] == "syp-w-mobo-c"


def test_a_retry_with_the_same_content_returns_200_without_duplicate(client):
    body = new_alert()
    assert client.post("/alerts", json=body).status_code == 201
    retry = client.post("/alerts", json=body)
    assert (
        retry.status_code == 200
        and retry.json() == client.get(f"/alerts/{body['alert_id']}").json()
    )
    ids = [a["alert_id"] for a in client.get("/alerts").json()]
    assert ids.count(body["alert_id"]) == 1


def test_the_same_id_with_other_content_is_a_409_conflict(client):
    body = new_alert()
    client.post("/alerts", json=body)
    response = client.post("/alerts", json=body | {"confidence": 0.9})
    assert response.status_code == 409
    assert client.get(f"/alerts/{body['alert_id']}").json()["confidence"] == 0.42


@pytest.mark.parametrize(
    "body",
    [
        new_alert(confidence=1.7),
        new_alert(box=[10, 10, 5, 20]),
        new_alert(t_first_detection="2018-07-18T19:03:49+02:00"),
        new_alert(status="CONFIRMED"),
        new_alert(schema_version="2.0"),
        new_alert(unknown_field=1),
        {k: v for k, v in new_alert().items() if k != "alert_id"},
        {k: v for k, v in new_alert().items() if k != "status"},
        {k: v for k, v in new_alert().items() if k != "models"},
    ],
    ids=[
        "confidence",
        "box",
        "not-utc",
        "decided",
        "schema-version",
        "extra-field",
        "no-alert-id",
        "no-status",
        "no-models",
    ],
)
def test_an_invalid_body_is_a_422_and_nothing_is_stored(client, body):
    response = client.post("/alerts", json=body)
    assert response.status_code == 422
    assert [a["alert_id"] for a in client.get("/alerts").json()] == [EXAMPLE_ID]


def test_the_alert_is_pushed_on_the_websocket_once(client):
    body, other = new_alert(), new_alert()
    with client.websocket_connect("/ws/alerts") as ws:
        assert json.loads(ws.receive_text())["alert_id"] == EXAMPLE_ID  # pending on connect
        assert client.post("/alerts", json=body).status_code == 201
        assert json.loads(ws.receive_text())["alert_id"] == body["alert_id"]
        assert client.post("/alerts", json=body).status_code == 200  # retry: no push
        assert client.post("/alerts", json=body | {"confidence": 0.9}).status_code == 409
        assert client.post("/alerts", json=other).status_code == 201
        # the next message is the other alert: the retry and the conflict pushed nothing
        assert json.loads(ws.receive_text())["alert_id"] == other["alert_id"]
