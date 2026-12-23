"""Routes of the operator platform: accounts, audit trail, evidence box, admin camera edits."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.alerts import service as alert_service
from backend.app.alerts.accounts import get_account_store
from backend.app.alerts.cameras import clear_camera_edits, load_cameras
from backend.app.alerts.platform import box_in_evidence_frame
from backend.app.config import get_settings
from backend.app.main import app
from emberwatch.common.contracts import Box
from emberwatch.frame_detection.replay import to_camera_pixels

EXAMPLE_ID = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"  # contract example, camera CAM-03


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALERTS_BACKEND", "memory")
    monkeypatch.setenv("ACCOUNTS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("EMBERWATCH_BCRYPT_ROUNDS", "4")
    get_settings.cache_clear()
    get_account_store.cache_clear()
    alert_service._service = None
    clear_camera_edits()
    with TestClient(app) as client:
        yield client
    alert_service._service = None
    clear_camera_edits()
    get_account_store.cache_clear()
    get_settings.cache_clear()


def login(client, username, password):
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def operator(client):
    return login(client, "operateur", "emberwatch-operateur")


def admin(client):
    return login(client, "admin", "emberwatch-admin")


def test_demo_accounts_log_in_with_their_role(client):
    response = client.post(
        "/auth/login", json={"username": "admin", "password": "emberwatch-admin"}
    )
    user = response.json()["user"]
    assert (user["username"], user["name"], user["role"], user["status"]) == (
        "admin",
        "Administratrice de démo",
        "admin",
        "active",
    )
    assert client.get("/auth/me", headers=operator(client)).json()["role"] == "operator"


def test_wrong_password_or_missing_token_is_refused(client):
    bad = client.post("/auth/login", json={"username": "admin", "password": "nope"})
    assert bad.status_code == 401
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer invented"}).status_code == 401


def test_users_are_listed_for_admins_only(client):
    assert client.get("/users").status_code == 401
    assert client.get("/users", headers=operator(client)).status_code == 403
    users = client.get("/users", headers=admin(client)).json()
    assert {u["username"]: u["role"] for u in users} == {"operateur": "operator", "admin": "admin"}
    assert all(not any("password" in key for key in u) for u in users)


def test_history_keeps_reception_then_decision_with_operator(client):
    headers = operator(client)
    assert client.get(f"/alerts/{EXAMPLE_ID}/history").status_code == 401
    history = client.get(f"/alerts/{EXAMPLE_ID}/history", headers=headers).json()
    assert [e["kind"] for e in history] == ["received"] and history[0]["at"]
    client.post(
        f"/alerts/{EXAMPLE_ID}/decision",
        json={"decision": "DISMISS", "reason_code": "haze", "operator": "operateur"},
    )
    history = client.get(f"/alerts/{EXAMPLE_ID}/history", headers=headers).json()
    assert [e["kind"] for e in history] == ["received", "decision"]
    assert history[1]["decision"] == "DISMISS" and history[1]["operator"] == "operateur"
    assert history[1]["reason_code"] == "haze" and history[1]["at"] >= history[0]["at"]
    assert client.get(f"/alerts/{uuid4()}/history", headers=headers).status_code == 404


def test_decision_log_gives_camera_reason_and_times(client):
    headers = operator(client)
    assert client.get("/decisions").status_code == 401  # names of the operators: logged-in only
    assert client.get("/decisions", headers=headers).json() == []
    client.post(f"/alerts/{EXAMPLE_ID}/decision", json={"decision": "CONFIRM"})
    (entry,) = client.get("/decisions", headers=headers).json()
    assert entry["camera_id"] == "CAM-03" and entry["decision"] == "CONFIRM"
    assert entry["received_at"] <= entry["decided_at"]


@pytest.mark.parametrize(
    "camera_id, frame_size",
    [("rm-w-mobo-c", (2048, 1536)), ("syp-w-mobo-c", (3072, 2048)), ("syp-w-mobo-c", None)],
)
def test_evidence_box_inverts_the_mapping_of_the_demo_alerts(camera_id, frame_size):
    camera = load_cameras()[camera_id]
    preprocessed = Box(x1=928, y1=400, x2=960, y2=430)
    in_camera = to_camera_pixels(preprocessed, camera, frame_size).to_list()
    assert box_in_evidence_frame(in_camera, camera, frame_size) == pytest.approx(
        preprocessed.to_list(), abs=0.1
    )


def test_evidence_box_route_uses_the_original_size_of_the_sequence(client):
    camera = load_cameras()["rm-w-mobo-c"]
    preprocessed = Box(x1=928, y1=400, x2=960, y2=430)
    box = to_camera_pixels(preprocessed, camera, (2048, 1536)).to_list()
    alert = {
        "schema_version": "1.0",
        "alert_id": str(uuid4()),
        "camera_id": "rm-w-mobo-c",
        "sequence_id": "20180728_FIRE_rm-w-mobo-c",
        "t_first_detection": "2018-07-28T22:10:06Z",
        "confidence": 0.65,
        "box": box,
        "status": "PENDING_CONFIRMATION",
        "models": {"M2": "yolo-smoke-sahi-k2of5@0.1"},
    }
    assert client.post("/alerts", json=alert).status_code == 201
    out = client.get(f"/alerts/{alert['alert_id']}/evidence-box").json()
    assert (out["frame_width"], out["frame_height"]) == (1856, 1040)
    assert out["original_size_known"] is True
    assert out["box"] == pytest.approx(preprocessed.to_list(), abs=0.2)
    # the contract example uses a camera that is not in the I5 file
    assert client.get(f"/alerts/{EXAMPLE_ID}/evidence-box").status_code == 404


def camera_body(camera_id="test-n-mobo-c", **changes):
    body = {
        "camera_id": camera_id,
        "lat": 36.78,
        "lon": 8.69,
        "height_m": 900.0,
        "heading_deg": 10.0,
        "hfov_deg": 65.0,
        "vfov_deg": 45.0,
        "image_width": 3072,
        "image_height": 2048,
    }
    return body | changes


def test_admin_adds_and_edits_a_camera_in_memory(client):
    assert client.post("/cameras", json=camera_body(), headers=operator(client)).status_code == 403
    headers = admin(client)
    assert client.post("/cameras", json=camera_body(), headers=headers).status_code == 201
    assert client.post("/cameras", json=camera_body(), headers=headers).status_code == 409
    edited = client.put(
        "/cameras/test-n-mobo-c", json=camera_body(heading_deg=20.0), headers=headers
    )
    assert edited.status_code == 200
    assert client.get("/cameras/test-n-mobo-c").json()["heading_deg"] == 20.0
    mismatch = client.put("/cameras/test-n-mobo-c", json=camera_body("other"), headers=headers)
    assert mismatch.status_code == 422
    unknown = client.put("/cameras/absent", json=camera_body("absent"), headers=headers)
    assert unknown.status_code == 404
    assert "test-n-mobo-c" not in load_cameras()  # the I5 file itself is untouched
