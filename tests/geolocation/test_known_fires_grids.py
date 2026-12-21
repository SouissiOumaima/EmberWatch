"""Grids and second Whittier box of scripts/geolocation/known_fires.py."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from emberwatch.common.contracts import CameraMeta
from emberwatch.geolocation.calibrations import calibrated_camera, find_calibration
from emberwatch.geolocation.dem import default_dem
from emberwatch.geolocation.locate import CAMERAS_JSON

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/geolocation/known_fires.py"
WHITTIER = "20170708_Whittier_syp-n-mobo-c"
needs_dem = pytest.mark.skipif(
    not default_dem().has_data(34.55, -119.97),
    reason="DEM tiles of the Whittier area not downloaded",
)


@pytest.fixture(scope="module")
def known_fires():
    spec = importlib.util.spec_from_file_location("known_fires_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses reads its own module while it is built
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(spec.name, None)


def _camera() -> CameraMeta:
    cameras = json.loads(CAMERAS_JSON.read_text(encoding="utf-8"))["cameras"]
    return CameraMeta.model_validate(cameras["syp-n-mobo-c"])


def test_grids_move_heading_tilt_and_bottom_edge_around_the_dated_calibration(known_fires):
    entry = find_calibration("syp-n-mobo-c", sequence_id=WHITTIER)
    grids = known_fires.grid_cases(entry)
    assert {name: len(cases) for name, cases in grids.items()} == {
        "fit_range": 15,
        "stated_uncertainty": 25,
        "bottom_row": 3,
        "combined": 27,
    }
    centre = (entry["heading_deg"], entry["tilt_deg"], 0)
    assert all(centre in cases for cases in grids.values())

    stated = grids["stated_uncertainty"]  # cap +/- 1.5 deg, tilt +/- 1.0 deg, shift 0
    assert {round(h, 2) for h, _, _ in stated} == {20.93, 21.68, 22.43, 23.18, 23.93}
    assert {round(t, 2) for _, t, _ in stated} == {-11.19, -10.69, -10.19, -9.69, -9.19}
    assert {dy for _, _, dy in stated} == {0}
    assert {dy for *_, dy in grids["combined"]} == {-60, 0, 30}
    assert {(h, t) for h, t, _ in grids["bottom_row"]} == {
        (entry["heading_deg"], entry["tilt_deg"])
    }
    assert (min(h for h, _, _ in grids["fit_range"]), max(h for h, _, _ in grids["fit_range"])) == (
        20.5,
        24.0,
    )


def test_the_yolo_box_has_the_references_and_calibration_of_the_tile_box(known_fires):
    tile, yolo = known_fires.INDEPENDENT_FIRES
    assert tile.box == (1350.6, 818.0, 1721.4, 1147.6)  # the headline box is unchanged
    assert yolo.box == (1489.8, 984.7, 1763.1, 1079.9)
    assert yolo.frame == "1499546503_+00240.jpg" and tile.frame == "1499546623_+00360.jpg"
    for field in ("sequence_id", "camera_id", "frame_size", "lat", "lon", "alt_lat", "alt_lon"):
        assert getattr(yolo, field) == getattr(tile, field)
    assert yolo.independent and "outside the protocol" in yolo.note
    assert yolo.note != tile.note
    camera = _camera()
    assert calibrated_camera(camera, yolo.sequence_id) is not camera  # a dated entry applies


def test_summary_of_a_grid(known_fires):
    def row(error_a, error_b, uncertainty, impact=4.0, method="DEM_RAY"):
        return {
            "error_a_m": error_a, "error_b_m": error_b, "uncertainty_m": uncertainty,
            "impact_km": impact, "method": method,
        }  # fmt: skip

    rows = [row(1500, 700, 724), row(2400, 1300, 600), row(1400, 900, 1000, impact=None)]
    summary = known_fires.summarise_grid(rows)
    assert summary["n_cases"] == 3
    assert summary["error_b_m"] == (700, 1300) and summary["error_a_m"] == (1400, 2400)
    assert summary["impact_km"] == (4.0, 4.0)  # a case without a hit has no impact distance
    assert summary["b_inside_circle"] == 2  # 700 <= 724 and 900 <= 1000, not 1300 <= 600
    assert summary["b_within_1km"] == 2
    assert summary["methods_seen"] == "DEM_RAY"
    none = known_fires.summarise_grid([row(1, 2, 3, impact=None, method="CAMERA_POSITION")])
    assert none["impact_km"] == (None, None) and none["methods_seen"] == "CAMERA_POSITION"


@needs_dem
def test_both_whittier_boxes_with_the_dated_calibration(known_fires):
    tile, yolo = known_fires.INDEPENDENT_FIRES
    dem, camera = default_dem(), _camera()

    def central(fire):
        rows = known_fires.evaluate_independent(fire, camera, dem)
        return next(
            r
            for r in rows
            if r["calibration"] == "calibrated" and r["shift"] == "bottom" and r["shift_px"] == 0
        )

    headline = central(tile)  # 3.6 km from B, 2.5 km from A, on the near ridge
    assert int(headline["error_b_m"]) == pytest.approx(3628, abs=10)
    assert float(headline["impact_distance_km"]) == pytest.approx(1.41, abs=0.02)
    second = central(yolo)  # 0.67 km from B, 1.5 km from A, 4.4 km from the camera
    assert int(second["error_b_m"]) == pytest.approx(667, abs=10)
    assert int(second["error_a_m"]) == pytest.approx(1526, abs=10)
    assert float(second["impact_distance_km"]) == pytest.approx(4.39, abs=0.02)

    cases = known_fires.evaluate_grids(yolo, camera, dem)
    assert len(cases) == 70  # 15 + 25 + 3 + 27
    combined = known_fires.summarise_grid([c for c in cases if c["grid"] == "combined"])
    assert combined["n_cases"] == 27 and combined["methods_seen"] == "DEM_RAY"
    assert combined["error_b_m"][1] / 1000 == pytest.approx(3.66, abs=0.02)
    assert combined["b_within_1km"] == 18
