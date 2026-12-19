import csv
import json
from datetime import date
from pathlib import Path

import pytest

from emberwatch.common.contracts import CameraMeta
from emberwatch.geolocation.calibrations import (
    CALIBRATIONS_JSON,
    calibrated_camera,
    find_calibration,
    load_calibrations,
)
from emberwatch.geolocation.locate import CAMERAS_JSON

WHITTIER = "20170708_Whittier_syp-n-mobo-c"
LENSES = {"pinhole", "equidistant", "equisolid", "stereographic"}


def _camera(camera_id: str) -> CameraMeta:
    cameras = json.loads(CAMERAS_JSON.read_text(encoding="utf-8"))["cameras"]
    return CameraMeta.model_validate(cameras[camera_id])


def test_whittier_entry_is_found_by_sequence_and_by_day():
    by_sequence = find_calibration("syp-n-mobo-c", sequence_id=WHITTIER)
    assert by_sequence is not None
    assert by_sequence["heading_deg"] == 22.43
    assert by_sequence["tilt_deg"] == -10.19
    assert find_calibration("syp-n-mobo-c", day=date(2017, 7, 8)) is by_sequence
    assert find_calibration("syp-n-mobo-c", day=date(2017, 7, 9)) is None
    assert find_calibration("syp-w-mobo-c", sequence_id=WHITTIER) is None


def test_calibrated_camera_replaces_only_heading_and_tilt():
    nominal = _camera("syp-n-mobo-c")
    calibrated = calibrated_camera(nominal, sequence_id=WHITTIER)
    assert (calibrated.heading_deg, calibrated.tilt_deg) == (22.43, -10.19)
    assert (nominal.heading_deg, nominal.tilt_deg) == (0.0, 0.0)  # the input is not modified
    keep = {"heading_deg", "tilt_deg"}
    assert calibrated.model_dump(exclude=keep) == nominal.model_dump(exclude=keep)


def test_camera_without_entry_is_returned_unchanged():
    camera = _camera("syp-n-mobo-c")
    assert calibrated_camera(camera) is camera
    assert calibrated_camera(camera, sequence_id="20180718_FIRE_syp-w-mobo-c") is camera
    other = _camera("hp-n-mobo-c")
    assert calibrated_camera(other, sequence_id=WHITTIER) is other


def test_heading_is_wrapped_into_the_camera_range(tmp_path):
    path = tmp_path / "calibrations.json"
    entry = {
        "camera_id": "syp-n-mobo-c",
        "sequence_id": "s",
        "valid_from": "2017-01-01",
        "valid_to": "2017-12-31",
        "heading_deg": -10.0,
        "tilt_deg": 3.0,
    }
    path.write_text(json.dumps({"calibrations": [entry]}), encoding="utf-8")
    camera = calibrated_camera(_camera("syp-n-mobo-c"), day=date(2017, 6, 1), path=path)
    assert camera.heading_deg == 350.0
    assert camera.tilt_deg == 3.0


def test_calibration_file_is_consistent():
    cameras = json.loads(CAMERAS_JSON.read_text(encoding="utf-8"))["cameras"]
    splits = Path(__file__).resolve().parents[2] / "contracts" / "figlib_splits.csv"
    with splits.open(encoding="utf-8", newline="") as handle:
        sequences = {row["sequence_id"]: row["camera_id"] for row in csv.DictReader(handle)}
    entries = load_calibrations(CALIBRATIONS_JSON)
    assert entries
    for entry in entries:
        assert entry["camera_id"] in cameras
        assert 0 <= entry["heading_deg"] < 360
        assert -90 < entry["tilt_deg"] < 90
        assert entry["uncertainty"]["heading_deg"] > 0 and entry["uncertainty"]["tilt_deg"] > 0
        assert entry["lens"]["model"] in LENSES and entry["lens"]["f_px"] > 0
        assert date.fromisoformat(entry["valid_from"]) <= date.fromisoformat(entry["valid_to"])
        if "sequence_id" in entry:
            assert sequences[entry["sequence_id"]] == entry["camera_id"]


@pytest.mark.parametrize("camera_id", ["syp-n-mobo-c"])
def test_cameras_json_is_not_modified_by_the_calibration(camera_id):
    camera = _camera(camera_id)
    calibrated_camera(camera, sequence_id=WHITTIER)
    assert _camera(camera_id) == camera
