import importlib.util
import json
from pathlib import Path

import pytest

from emberwatch.geolocation.bearing import pixel_to_bearing

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "alisal_scenario", REPO / "scripts/frame_detection/alisal_scenario.py"
)
alisal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(alisal)
CAMERAS = json.loads(alisal.CAMERAS_JSON.read_text(encoding="utf-8"))["cameras"]


def test_only_syp_w_has_the_alisal_origin_in_its_field_of_view():
    lat, lon = alisal.ALISAL_ORIGIN
    west = alisal.view_of(CAMERAS["syp-w-mobo-c"], lat, lon)
    north = alisal.view_of(CAMERAS["syp-n-mobo-c"], lat, lon)
    assert west["in_view"] and not north["in_view"]
    assert north["expected_column_px"] is None
    assert west["distance_km"] == north["distance_km"]  # same tower
    assert 14 < west["distance_km"] < 16  # "about 15 km from syp"


def test_expected_column_is_the_inverse_of_pixel_to_bearing():
    camera = CAMERAS["syp-w-mobo-c"]
    lat, lon = alisal.ALISAL_ORIGIN
    view = alisal.view_of(camera, lat, lon)
    back = pixel_to_bearing(
        view["expected_column_px"], camera["image_width"], camera["heading_deg"], camera["hfov_deg"]
    )
    assert back == pytest.approx(view["azimuth_deg"], abs=0.05)


def test_point_straight_ahead_is_the_image_centre():
    camera = {"lat": 0.0, "lon": 0.0, "heading_deg": 0.0, "hfov_deg": 90.0, "image_width": 3000}
    view = alisal.view_of(camera, 0.1, 0.0)  # due north
    assert view["azimuth_deg"] == pytest.approx(0.0, abs=0.1) or view["azimuth_deg"] == 360.0
    assert view["expected_column_px"] == 1500
