import inspect
import json
from pathlib import Path
from typing import get_type_hints

import pytest

from emberwatch.common.contracts import Box, CameraMeta, Location, LocationMethod
from emberwatch.geolocation import locate, pixel_to_bearing, pixel_to_elevation
from emberwatch.geolocation.locate import FALLBACK_UNCERTAINTY_M

CAMERAS = Path(__file__).resolve().parents[2] / "src/emberwatch/geolocation/cameras.json"
BOX = Box(x1=1810, y1=942, x2=2075, y2=1180)


@pytest.fixture(scope="module")
def cameras() -> dict[str, CameraMeta]:
    entries = json.loads(CAMERAS.read_text(encoding="utf-8"))["cameras"]
    return {camera_id: CameraMeta.model_validate(entry) for camera_id, entry in entries.items()}


def test_locate_signature_is_frozen():
    assert list(inspect.signature(locate).parameters) == ["box", "camera"]
    assert get_type_hints(locate) == {"box": Box, "camera": CameraMeta, "return": Location}


@pytest.fixture
def no_dem(monkeypatch, tmp_path):
    """Point `locate()` at an empty DEM folder."""
    monkeypatch.setenv("EMBERWATCH_DEM_DIR", str(tmp_path))


def test_without_dem_locate_returns_the_camera_position(cameras, no_dem):
    camera = cameras["rm-n-mobo-c"]
    location = locate(BOX, camera)
    assert (location.lat, location.lon) == (camera.lat, camera.lon)
    assert location.method == LocationMethod.CAMERA_POSITION
    assert location.uncertainty_m == FALLBACK_UNCERTAINTY_M


@pytest.mark.parametrize("camera_id", ["lo-s-mobo-c", "smer-tcs9-mobo-c"])
def test_uncertain_orientation_gives_a_larger_uncertainty(cameras, camera_id, no_dem):
    assert locate(BOX, cameras[camera_id]).uncertainty_m > FALLBACK_UNCERTAINTY_M


def test_image_centre_points_along_the_heading_of_every_camera(cameras):
    for camera in cameras.values():
        bearing = pixel_to_bearing(
            camera.image_width / 2, camera.image_width, camera.heading_deg, camera.hfov_deg
        )
        assert bearing == pytest.approx(camera.heading_deg)


def test_image_centre_is_at_the_tilt_of_every_camera(cameras):
    for camera in cameras.values():
        elevation = pixel_to_elevation(
            camera.image_height / 2, camera.image_height, camera.vfov_deg, camera.tilt_deg
        )
        assert elevation == pytest.approx(camera.tilt_deg)
