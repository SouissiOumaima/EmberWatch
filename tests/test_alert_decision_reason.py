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
        json={"decision": "DISMISS", "reason_code": "cloud", "reason": "low cloud on ridge"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "DISMISSED"
    recorded = alert_service.get_alert_service().decisions
    assert len(recorded) == 1
    assert recorded[0][1].reason_code == "cloud"


def test_unknown_reason_code_is_rejected(client):
    response = client.post(
        f"/alerts/{ALERT_ID}/decision",
        json={"decision": "DISMISS", "reason_code": "NOT_A_REASON"},
    )
    assert response.status_code == 422


def test_draft_codes_are_no_longer_accepted(client):
    response = client.post(
        f"/alerts/{ALERT_ID}/decision", json={"decision": "DISMISS", "reason_code": "FOG_DUST"}
    )
    assert response.status_code == 422


@pytest.mark.parametrize("code", [c.value for c in alert_service.ReasonCode])
def test_every_m4_code_is_accepted(client, code):
    response = client.post(
        f"/alerts/{ALERT_ID}/decision", json={"decision": "DISMISS", "reason_code": code}
    )
    assert response.status_code == 200
    assert alert_service.get_alert_service().decisions[0][1].reason_code == code


def test_reason_codes_match_the_m4_taxonomy_and_the_contract():
    yaml = pytest.importorskip("yaml")
    from pathlib import Path

    from emberwatch.frame_detection.false_alarms import FalseAlarmCategory

    spec = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "contracts" / "openapi.yaml").read_text("utf-8")
    )
    contract = spec["components"]["schemas"]["Decision"]["properties"]["reason_code"]["enum"]
    backend = [c.value for c in alert_service.ReasonCode]
    assert backend == [c.value for c in FalseAlarmCategory] == contract
