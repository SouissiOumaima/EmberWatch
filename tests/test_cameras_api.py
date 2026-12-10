"""Cameras API (I5, read only), served by the alerts router (member 2)."""

import json
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.alerts.cameras import DEFAULT_CAMERAS_FILE, load_cameras
from backend.app.main import app
from emberwatch.common.contracts import CameraMeta

SAMPLE = Path(__file__).parent / "fixtures" / "cameras_i5_sample.json"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CAMERAS_FILE", str(SAMPLE))
    return TestClient(app)


def test_list_returns_every_camera_of_the_file_sorted(client):
    response = client.get("/cameras")
    assert response.status_code == 200
    ids = [c["camera_id"] for c in response.json()]
    assert ids == sorted(json.loads(SAMPLE.read_text(encoding="utf-8"))["cameras"])
    for entry in response.json():
        CameraMeta.model_validate(entry)


def test_get_one_camera_keeps_the_i5_fields(client):
    camera = client.get("/cameras/lo-s-mobo-c").json()
    assert camera["orientation_uncertain"] is True
    assert camera["viewpoint"] == "mlo-s"  # current HPWREN site code (lo -> mlo)
    assert client.get("/cameras/69bravo-e-mobo-c").json()["orientation_uncertain"] is False


def test_unknown_camera_is_404(client):
    response = client.get("/cameras/no-such-camera")
    assert response.status_code == 404
    assert response.json() == {"detail": "camera not found"}


def test_filter_by_viewpoint(client):
    ids = [c["camera_id"] for c in client.get("/cameras?viewpoint=bm-n").json()]
    assert ids == ["bm-n-mobo", "bm-n-mobo-c"]
    assert client.get("/cameras?viewpoint=nowhere").json() == []


def test_missing_file_is_503(client, monkeypatch, tmp_path):
    monkeypatch.setenv("CAMERAS_FILE", str(tmp_path / "absent.json"))
    response = client.get("/cameras")
    assert response.status_code == 503
    assert "not found" in response.json()["detail"]


def test_malformed_file_is_503(client, monkeypatch, tmp_path):
    bad = tmp_path / "cameras.json"
    bad.write_text(json.dumps({"cameras": {"a": {"camera_id": "a"}}}), encoding="utf-8")
    monkeypatch.setenv("CAMERAS_FILE", str(bad))
    assert client.get("/cameras").status_code == 503


def test_a_changed_file_is_reloaded(tmp_path):
    path = tmp_path / "cameras.json"
    shutil.copy(SAMPLE, path)
    assert len(load_cameras(path)) == 4
    document = json.loads(path.read_text(encoding="utf-8"))
    document["cameras"].pop("bm-n-mobo")
    path.write_text(json.dumps(document), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert "bm-n-mobo" not in load_cameras(path)


def test_the_real_i5_file_loads():
    cameras = load_cameras(DEFAULT_CAMERAS_FILE)
    assert len(cameras) > 0
    assert all(key == camera.camera_id for key, camera in cameras.items())
