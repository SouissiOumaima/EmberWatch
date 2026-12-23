"""Saher operations: profile, password reset by e-mail, audit, health, threshold lab,
triangulation, timeline and field missions."""

import base64
import io
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.alerts import mailer, operations
from backend.app.alerts import service as alert_service
from backend.app.alerts.accounts import AccountStore, get_account_store
from backend.app.alerts.cameras import clear_camera_edits, set_camera
from backend.app.alerts.triangulation import (
    Sight,
    ellipse_polygon,
    sight_from_box,
    triangulate,
)
from backend.app.config import get_settings
from backend.app.main import app
from emberwatch.common.contracts import CameraMeta

REPO = Path(__file__).resolve().parents[1]
STRONG = "foret-nord-2026"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("ALERTS_BACKEND", "memory")
    monkeypatch.setenv("ACCOUNTS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("EMBERWATCH_BCRYPT_ROUNDS", "4")
    monkeypatch.setenv("PROFILE_PHOTOS_DIR", str(tmp_path / "photos"))
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("WORKER_STATUS_FILE", raising=False)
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


def login(client, username="admin", password="emberwatch-admin"):
    token = client.post("/auth/login", json={"username": username, "password": password})
    return {"Authorization": f"Bearer {token.json()['token']}"}


def operator(client):
    return login(client, "operateur", "emberwatch-operateur")


def png_data_url(width=400, height=300):
    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


# ---------- profile ----------


def test_profile_fields_and_square_photo(client, tmp_path):
    headers = operator(client)
    edited = client.put(
        "/auth/me/profile",
        json={"name": "Amel B.", "phone": "+216 70 000 000", "organization": "Protection civile"},
        headers=headers,
    ).json()
    assert (edited["name"], edited["organization"], edited["has_photo"]) == (
        "Amel B.",
        "Protection civile",
        False,
    )
    assert client.put("/auth/me/photo", json={"data_url": png_data_url()}, headers=headers).json()[
        "has_photo"
    ]
    photo = client.get("/users/operateur/photo", headers=headers)
    assert photo.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(photo.content)).size == (256, 256)
    assert len(list((tmp_path / "photos").iterdir())) == 1


def test_profile_email_can_be_cleared_but_not_invalid_or_taken(client):
    headers = operator(client)
    put = lambda email: client.put("/auth/me/profile", json={"email": email}, headers=headers)  # noqa: E731
    assert put("amel@example.org").json()["email"] == "amel@example.org"
    assert put("").json()["email"] is None
    assert put("pas-un-email").status_code == 422
    admin = login(client)
    client.put("/auth/me/profile", json={"email": "chef@example.org"}, headers=admin)
    assert put("CHEF@example.org").status_code == 409


def test_photo_must_be_a_small_jpeg_or_png(client):
    headers = operator(client)
    gif = "data:image/gif;base64," + base64.b64encode(b"GIF89a").decode()
    assert client.put("/auth/me/photo", json={"data_url": gif}, headers=headers).status_code == 422
    junk = "data:image/png;base64," + base64.b64encode(b"not an image").decode()
    assert client.put("/auth/me/photo", json={"data_url": junk}, headers=headers).status_code == 422
    big = "data:image/png;base64," + base64.b64encode(b"0" * (600 * 1024)).decode()
    assert client.put("/auth/me/photo", json={"data_url": big}, headers=headers).status_code in (
        413,
        422,
    )


def test_password_change_needs_the_old_one(client):
    headers = operator(client)
    wrong = {"old_password": "faux", "new_password": STRONG}
    assert client.post("/auth/me/password", json=wrong, headers=headers).status_code == 403
    right = {"old_password": "emberwatch-operateur", "new_password": STRONG}
    assert client.post("/auth/me/password", json=right, headers=headers).status_code == 204
    assert (
        client.post("/auth/login", json={"username": "operateur", "password": STRONG}).status_code
        == 200
    )


# ---------- password reset ----------


def test_reset_without_smtp_says_so(client):
    response = client.post("/auth/password-reset", json={"email": "x@example.org"})
    assert response.status_code == 503


def test_reset_link_by_email_is_one_time(client, monkeypatch):
    sent = []
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setattr(operations, "send_email", lambda *args: sent.append(args))
    headers = operator(client)
    client.put("/auth/me/profile", json={"email": "amel@example.org"}, headers=headers)

    answer = client.post("/auth/password-reset", json={"email": "AMEL@example.org"})
    unknown = client.post("/auth/password-reset", json={"email": "nobody@example.org"})
    assert answer.status_code == unknown.status_code == 202
    assert answer.json() == unknown.json()  # no account enumeration
    assert len(sent) == 1
    to, subject, plain, html = sent[0]
    assert to == "amel@example.org" and "Saher" in subject and "Saher" in html
    token = plain.split("jeton=")[1].split()[0]

    store = get_account_store()
    with store._session() as session:
        stored = session.execute(
            __import__("sqlalchemy").text("select token_hash from password_reset_tokens")
        ).scalar()
    assert stored != token and len(stored) == 64  # only the SHA-256 is kept

    confirm = {"token": token, "password": STRONG}
    assert client.post("/auth/password-reset/confirm", json=confirm).status_code == 204
    assert client.post("/auth/password-reset/confirm", json=confirm).status_code == 400
    assert (
        client.post("/auth/login", json={"username": "operateur", "password": STRONG}).status_code
        == 200
    )


def test_reset_link_expires_after_30_minutes(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBERWATCH_BCRYPT_ROUNDS", "4")
    store = AccountStore("sqlite://")
    token = store.create_reset_token("operateur")
    from backend.app.alerts import accounts

    real = accounts.datetime

    class Later(real):
        @classmethod
        def now(cls, tz=None):
            return real.now(tz) + timedelta(minutes=31)

    monkeypatch.setattr(accounts, "datetime", Later)
    with pytest.raises(accounts.AccountError):
        store.reset_password(token, STRONG)


def test_mail_template_is_in_saher_colours():
    subject, plain, html = mailer.reset_email("Amel <b>", "http://x/reinitialiser?jeton=abc", 30)
    assert "Saher" in subject and "30 minutes" in plain
    assert "#c40012" in html and "Amel &lt;b&gt;" in html and "jeton=abc" in html


def test_admin_reset_link_and_user_card(client):
    headers = login(client)
    link = client.post("/users/operateur/reset-link", headers=headers).json()
    assert "/reinitialiser?jeton=" in link["link"] and link["expires_in_min"] == 30
    assert link["emailed"] is False
    assert client.post("/users/operateur/reset-link", headers=operator(client)).status_code == 403

    example = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"
    client.post(
        f"/alerts/{example}/decision", json={"decision": "CONFIRM", "operator": "operateur"}
    )
    card = client.get("/users/operateur/card", headers=headers).json()
    assert (card["decisions"], card["confirmed"], card["dismissed"]) == (1, 1, 0)
    assert card["last_login_at"] is not None


# ---------- audit and health ----------


def test_audit_log_keeps_login_decision_account_and_camera(client):
    headers = login(client)
    example = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"
    client.post(
        f"/alerts/{example}/decision",
        json={"decision": "DISMISS", "reason_code": "haze", "operator": "admin"},
    )
    client.post(
        "/auth/register",
        json={
            "name": "N",
            "email": "n@example.org",
            "password": STRONG,
            "requested_role": "operator",
        },
    )
    log = client.get("/audit", headers=headers).json()
    categories = {e["category"] for e in log}
    assert {"connexion", "décision", "compte"} <= categories
    dismissal = next(e for e in log if e["category"] == "décision")
    assert (dismissal["actor"], dismissal["target"], dismissal["detail"]) == (
        "admin",
        example,
        "haze",
    )
    assert client.get("/audit", headers=operator(client)).status_code == 403


def test_health_counts_alerts_and_display_latency(client):
    headers = login(client)
    example = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"
    received = alert_service.get_alert_service().received_at
    first = next(iter(received))
    displayed = received[first].timestamp() * 1000 + 42
    report = {"alert_id": example, "displayed_at_ms": displayed}
    assert client.post("/metrics/display", json=report).status_code == 401
    client.post("/metrics/display", json=report, headers=headers)
    health = client.get("/health/system", headers=headers).json()
    assert health["alerts_total"] >= 1 and health["alerts_last_hour"] >= 1
    assert len(health["alerts_per_hour"]) == 24
    assert health["display_latency_ms"]["last"] == pytest.approx(42, abs=1)
    assert health["uptime_s"] >= 0
    assert health["worker_status"]["configured"] is False


def test_worker_status_file_is_read_as_it_is(tmp_path):
    assert operations.read_worker_status(None)["configured"] is False
    path = tmp_path / "worker_status.json"
    missing = operations.read_worker_status(path)
    assert missing["configured"] and not missing["present"] and missing["cameras"] == []
    path.write_text(
        json.dumps(
            {
                "syp-w-mobo-c": {
                    "mode": "degraded",
                    "reason": "dark",
                    "message": "frame too dark (night): detection suspended",
                    "since": "2018-07-18T03:00:00+00:00",
                }
            }
        ),
        encoding="utf-8",
    )
    status = operations.read_worker_status(path)
    assert status["present"] and "updated_at" in status
    assert status["cameras"] == [
        {
            "camera_id": "syp-w-mobo-c",
            "mode": "degraded",
            "reason": "dark",
            "message": "frame too dark (night): detection suspended",
            "since": "2018-07-18T03:00:00+00:00",
        }
    ]
    path.write_text("{}", encoding="utf-8")
    assert operations.read_worker_status(path)["cameras"] == []
    path.write_text("not json", encoding="utf-8")
    assert "error" in operations.read_worker_status(path)


def test_health_reports_the_worker_status_file(client, monkeypatch, tmp_path):
    path = tmp_path / "status.json"
    path.write_text('{"hp-n-mobo-c": {"mode": "degraded", "reason": "moved"}}', encoding="utf-8")
    monkeypatch.setenv("WORKER_STATUS_FILE", str(path))
    headers = login(client)
    status = client.get("/health/system", headers=headers).json()["worker_status"]
    assert status["present"] and status["cameras"][0]["camera_id"] == "hp-n-mobo-c"


# ---------- threshold lab ----------


def test_threshold_lab_reads_the_files_as_they_are(tmp_path):
    folder = tmp_path / "processed" / "frame_detection"
    folder.mkdir(parents=True)
    (folder / "figlib_delay_fa_curve_2of5.csv").write_text(
        "threshold,false_alarms_per_camera_day,median_delay_min,detection_rate,false_alarm_rate\n"
        "0.2,10.0,4.0,0.9,0.3\n0.1,20.0,3.0,0.95,0.5\n",
        encoding="utf-8",
    )
    (folder / "figlib_pr_curve_2of5.csv").write_text(
        "threshold,precision,recall\n0.2,0.8,0.6\n0.15,0.7,0.7\n", encoding="utf-8"
    )
    lab = operations.threshold_lab(tmp_path)
    assert [p["threshold"] for p in lab["points"]] == [0.1, 0.2]
    low, high = lab["points"]
    assert (high["precision"], high["recall"]) == (0.8, 0.6)
    assert low["precision"] is None and low["recall"] is None  # no interpolation
    assert lab["retained"] is None and lab["evaluations"] is None


def test_threshold_lab_without_files_is_an_honest_404(client, monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    assert client.get("/lab/threshold", headers=login(client)).status_code == 404


# ---------- triangulation ----------


def test_box_centre_gives_the_azimuth():
    sight = sight_from_box("A", 0, 0, 90, 60, 2000, [990, 0, 1010, 10])
    assert sight.azimuth_deg == pytest.approx(90, abs=1e-6)
    right = sight_from_box("A", 0, 0, 90, 60, 2000, [1990, 0, 2000, 10])
    assert right.azimuth_deg == pytest.approx(119.88, abs=0.01)  # box centre near the edge


def test_two_crossing_sights_meet_with_an_ellipse():
    a = Sight("A", 36.80, 9.00, 90.0, 0.5)
    b = Sight("B", 36.70, 9.10, 0.0, 0.5)
    t = triangulate(a, b, 40_000)
    assert (t.lat, t.lon) == (pytest.approx(36.80, abs=1e-3), pytest.approx(9.10, abs=1e-3))
    assert 0 < t.semi_minor_m <= t.semi_major_m < 1_000
    assert t.angle_between_deg == pytest.approx(90)
    wider = triangulate(Sight("A", 36.80, 9.00, 90.0, 2.0), Sight("B", 36.70, 9.10, 0.0, 2.0), 4e4)
    assert wider.semi_major_m > t.semi_major_m
    polygon = ellipse_polygon(t)
    assert len(polygon) == 48
    far = max(math.dist(p, [t.lat, t.lon]) for p in polygon)
    assert far > 0


def test_no_triangulation_when_parallel_behind_or_too_far():
    a = Sight("A", 36.80, 9.00, 0.0, 0.5)
    assert triangulate(a, Sight("B", 36.80, 9.10, 0.0, 0.5), 40_000) is None  # parallel
    assert triangulate(a, Sight("B", 36.70, 9.10, 180.0, 0.5), 40_000) is None  # behind
    east = Sight("A", 36.80, 9.00, 90.0, 0.5)
    assert triangulate(east, Sight("B", 36.70, 9.10, 0.0, 0.5), 5_000) is None  # beyond range
    assert triangulate(east, Sight("A", 36.70, 9.10, 0.0, 0.5), 40_000) is None  # same camera


def _alert(camera_id, box, when):
    example = json.loads((REPO / "contracts" / "examples" / "alert.json").read_text("utf-8"))
    example.update(
        alert_id=str(uuid4()),
        camera_id=camera_id,
        box=box,
        t_first_detection=when.isoformat().replace("+00:00", "Z"),
        status="PENDING_CONFIRMATION",
    )
    return example


def _camera(camera_id, lat, lon, heading):
    return CameraMeta(
        camera_id=camera_id,
        lat=lat,
        lon=lon,
        height_m=500,
        heading_deg=heading,
        hfov_deg=60,
        vfov_deg=40,
        image_width=2000,
        image_height=1500,
        tilt_deg=0,
        viewpoint=camera_id,
        orientation_uncertain=False,
    )


def test_route_triangulates_two_cameras_within_the_window(client):
    set_camera(_camera("TEST-A", 36.80, 9.00, 90))
    set_camera(_camera("TEST-B", 36.70, 9.10, 0))
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    first = _alert("TEST-A", [990, 700, 1010, 760], now)
    second = _alert("TEST-B", [990, 700, 1010, 760], now + timedelta(minutes=3))
    late = _alert("TEST-B", [990, 700, 1010, 760], now + timedelta(minutes=30))
    for alert in (first, second):
        assert client.post("/alerts", json=alert).status_code in (200, 201)
    result = client.get(f"/alerts/{first['alert_id']}/triangulation").json()
    assert result["method"] == "triangulation" and result["with_camera"] == "TEST-B"
    assert result["lat"] == pytest.approx(36.80, abs=1e-3)
    assert result["lon"] == pytest.approx(9.10, abs=1e-3)
    assert len(result["polygon"]) == 48

    client.post("/alerts", json=late)
    alone = client.get(f"/alerts/{late['alert_id']}/triangulation").json()
    assert alone["method"] == "none" and "10 min" in alone["reason"]


def test_timeline_lists_reception_times(client):
    assert client.get("/alerts-timeline").status_code == 401
    timeline = client.get("/alerts-timeline", headers=operator(client)).json()
    assert timeline and timeline[0]["received_at"] and "status" in timeline[0]


# ---------- field missions ----------


def test_mission_follows_a_confirmed_alert_and_updates_live(client):
    headers = operator(client)
    example = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"
    assert client.post(f"/alerts/{example}/mission", headers=headers).status_code == 409
    client.post(
        f"/alerts/{example}/decision", json={"decision": "CONFIRM", "operator": "operateur"}
    )

    with client.websocket_connect("/ws/platform") as socket:
        created = client.post(f"/alerts/{example}/mission", headers=headers).json()
        assert json.loads(socket.receive_text())["mission"]["status"] == "created"
        token = created["token"]
        assert created["path"] == f"/terrain/{token}"

        field = client.get(f"/field/{token}").json()  # no login on the field page
        assert field["alert"]["alert_id"] == example and field["mission"]["status"] == "created"
        update = client.post(
            f"/field/{token}/status", json={"status": "en_route", "by": "Équipe 2"}
        )
        assert update.json()["status"] == "en_route"
        assert json.loads(socket.receive_text())["mission"]["status"] == "en_route"

    assert client.post(f"/field/{token}/status", json={"status": "bogus"}).status_code == 422
    assert client.get("/field/invented-token").status_code == 404
    log = client.get("/audit", headers=login(client)).json()
    assert any(e["action"] == "mission : en route" and e["actor"] == "Équipe 2" for e in log)
    missions = client.get("/missions", headers=headers).json()
    assert missions[0]["history"][-1]["status"] == "en_route"


def test_mission_never_goes_back(client):
    example = "5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51"
    client.post(f"/alerts/{example}/decision", json={"decision": "CONFIRM"})
    token = client.post(f"/alerts/{example}/mission", headers=operator(client)).json()["token"]
    on_site = client.post(f"/field/{token}/status", json={"status": "on_site"})
    assert on_site.status_code == 200  # a step may be skipped forward
    for status in ("en_route", "on_site"):
        back = client.post(f"/field/{token}/status", json={"status": status})
        assert back.status_code == 409 and "arrière" in back.json()["detail"]
    assert client.post(f"/field/{token}/status", json={"status": "contained"}).status_code == 200
    statuses = [h["status"] for h in client.get(f"/field/{token}").json()["mission"]["history"]]
    assert statuses == ["created", "on_site", "contained"]
