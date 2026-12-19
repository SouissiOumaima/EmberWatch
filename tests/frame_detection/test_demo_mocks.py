import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MOCKS = REPO / "frontend" / "src" / "mocks"
I5 = json.loads((REPO / "src/emberwatch/geolocation/cameras.json").read_text(encoding="utf-8"))

spec = importlib.util.spec_from_file_location(
    "build_demo_mocks", REPO / "scripts/frame_detection/build_demo_mocks.py"
)
build_demo_mocks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_demo_mocks)


def test_mock_cameras_are_copies_of_the_i5_file():
    for camera in json.loads((MOCKS / "cameras.json").read_text(encoding="utf-8")):
        entry = I5["cameras"][camera["camera_id"]]
        for field, value in camera.items():
            if field != "camera_id":
                assert entry[field] == value, (camera["camera_id"], field)


def test_mock_alerts_use_cameras_of_the_i5_file_and_of_the_mock():
    cameras = {c["camera_id"] for c in json.loads((MOCKS / "cameras.json").read_text("utf-8"))}
    alerts = json.loads((MOCKS / "alerts.json").read_text(encoding="utf-8"))
    assert alerts
    for alert in alerts:
        assert alert["camera_id"] in I5["cameras"]
        assert alert["camera_id"] in cameras
        assert alert["sequence_id"].endswith(alert["camera_id"])


def test_mock_camera_keeps_only_the_dashboard_fields():
    entry = {"lat": 1.0, "lon": 2.0, "heading_deg": 270.0, "site": "x", "tilt_deg": None}
    assert build_demo_mocks.mock_camera("cam", entry) == {
        "camera_id": "cam",
        "lat": 1.0,
        "lon": 2.0,
        "heading_deg": 270.0,
    }


def test_mock_alert_ids_are_stable():
    first = build_demo_mocks.mock_alert_id("20180718_FIRE_syp-w-mobo-c")
    assert first == build_demo_mocks.mock_alert_id("20180718_FIRE_syp-w-mobo-c")
    assert first != build_demo_mocks.mock_alert_id("20200614_DrumCanyon_syp-w-mobo-c")


def test_mock_forecasts_have_a_grid_with_the_raster_bounds():
    forecasts = json.loads((MOCKS / "forecasts.json").read_text(encoding="utf-8"))
    grids = json.loads((MOCKS / "forecast_grids.json").read_text(encoding="utf-8"))
    assert {f["forecast_id"] for f in forecasts} == set(grids)
    for grid in grids.values():
        (south, west), (north, east) = grid["bounds"]
        assert south < north and west < east
        values = [v for row in grid["probabilities"] for v in row]
        assert values and all(0.0 <= v <= 1.0 for v in values)


def test_mock_grid_rounds_probabilities():
    grid = {"bounds": [[0, 0], [1, 1]], "probabilities": [[0.123456, 0.9]]}
    assert build_demo_mocks.mock_grid(grid)["probabilities"] == [[0.123, 0.9]]
