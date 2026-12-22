"""Who may read and decide the alerts (EMBERWATCH_REQUIRE_LOGIN, operator from the session)."""

import pytest
from fastapi.testclient import TestClient

from backend.app.alerts import service as alert_service
from backend.app.alerts.accounts import get_account_store
from backend.app.alerts.cameras import clear_camera_edits
from backend.app.config import get_settings
from backend.app.main import app

EXAMPLE_ID = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"  # contract example, camera CAM-03


def make_client(monkeypatch, require_login):
    monkeypatch.setenv("ALERTS_BACKEND", "memory")
    monkeypatch.setenv("ACCOUNTS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("EMBERWATCH_BCRYPT_ROUNDS", "4")
    monkeypatch.setenv("EMBERWATCH_REQUIRE_LOGIN", "1" if require_login else "0")
    get_settings.cache_clear()
    get_account_store.cache_clear()
    alert_service._service = None
    clear_camera_edits()
    return TestClient(app)


@pytest.fixture
def reset():
    yield
    alert_service._service = None
    clear_camera_edits()
    get_account_store.cache_clear()
    get_settings.cache_clear()


def login(client, username="operateur", password="emberwatch-operateur"):
    token = client.post("/auth/login", json={"username": username, "password": password})
    return {"Authorization": f"Bearer {token.json()['token']}"}


def test_with_login_required_a_visitor_neither_reads_nor_decides(monkeypatch, reset):
    with make_client(monkeypatch, require_login=True) as client:
        assert client.get("/alerts").status_code == 401
        assert client.get(f"/alerts/{EXAMPLE_ID}").status_code == 401
        refused = client.post(f"/alerts/{EXAMPLE_ID}/decision", json={"decision": "CONFIRM"})
        assert refused.status_code == 401
        assert client.get(f"/alerts/{EXAMPLE_ID}").status_code == 401
        headers = login(client)
        assert client.get(f"/alerts/{EXAMPLE_ID}", headers=headers).json()["status"] == (
            "PENDING_CONFIRMATION"
        )  # the refused decision changed nothing
        assert [a["alert_id"] for a in client.get("/alerts", headers=headers).json()] == [
            EXAMPLE_ID
        ]


def test_the_worker_still_posts_without_a_session(monkeypatch, reset):
    with make_client(monkeypatch, require_login=True) as client:
        alert = client.get(f"/alerts/{EXAMPLE_ID}", headers=login(client)).json()
        alert["alert_id"] = "6c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a52"
        assert client.post("/alerts", json=alert).status_code == 201


def test_the_operator_of_a_decision_is_the_session_not_the_body(monkeypatch, reset):
    with make_client(monkeypatch, require_login=True) as client:
        headers = login(client)
        decided = client.post(
            f"/alerts/{EXAMPLE_ID}/decision",
            json={"decision": "DISMISS", "reason_code": "haze", "operator": "admin"},
            headers=headers,
        )
        assert decided.status_code == 200
        (entry,) = client.get("/decisions", headers=headers).json()
        assert entry["operator"] == "operateur"
        audit = client.get("/audit", headers=login(client, "admin", "emberwatch-admin")).json()
        decision = next(e for e in audit if e["category"] == "décision")
        assert decision["actor"] == "operateur"


def test_a_bad_session_is_refused_even_when_login_is_optional(monkeypatch, reset):
    with make_client(monkeypatch, require_login=False) as client:
        assert client.get("/alerts").status_code == 200  # contract I3 as frozen
        bad = {"Authorization": "Bearer not-a-session"}
        assert client.get("/alerts", headers=bad).status_code == 401
        refused = client.post(
            f"/alerts/{EXAMPLE_ID}/decision", json={"decision": "CONFIRM"}, headers=bad
        )
        assert refused.status_code == 401


def test_a_decided_alert_cannot_be_decided_again(monkeypatch, reset):
    with make_client(monkeypatch, require_login=True) as client:
        headers = login(client)
        url = f"/alerts/{EXAMPLE_ID}/decision"
        assert client.post(url, json={"decision": "CONFIRM"}, headers=headers).status_code == 200
        again = client.post(
            url, json={"decision": "DISMISS", "reason_code": "haze"}, headers=headers
        )
        assert again.status_code == 409
        assert client.get(f"/alerts/{EXAMPLE_ID}", headers=headers).json()["status"] == "CONFIRMED"
