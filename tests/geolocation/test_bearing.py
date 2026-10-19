import math

import pytest

from emberwatch.common.contracts import Box, CameraMeta, LocationMethod
from emberwatch.geolocation import locate, pixel_to_bearing, pixel_to_elevation

WIDTH = 3072
HFOV = 110.0


def test_center_pixel_gives_heading():
    assert pixel_to_bearing(WIDTH / 2, WIDTH, 90.0, HFOV) == pytest.approx(90.0)


def test_edges_give_half_fov():
    assert pixel_to_bearing(0, WIDTH, 90.0, HFOV) == pytest.approx(90.0 - HFOV / 2)
    assert pixel_to_bearing(WIDTH, WIDTH, 90.0, HFOV) == pytest.approx(90.0 + HFOV / 2)


def test_wraps_around_north():
    assert pixel_to_bearing(0, WIDTH, 10.0, HFOV) == pytest.approx(360.0 + 10.0 - HFOV / 2)
    assert 0 <= pixel_to_bearing(WIDTH, WIDTH, 350.0, HFOV) < 360


def test_pinhole_is_not_linear():
    # Halfway between centre and edge: atan(tan(hfov / 2) / 2), larger than hfov / 4.
    expected = math.degrees(math.atan(math.tan(math.radians(HFOV / 2)) / 2))
    offset = pixel_to_bearing(WIDTH * 3 / 4, WIDTH, 0.0, HFOV)
    assert offset == pytest.approx(expected)
    assert offset > HFOV / 4


def test_elevation_sign():
    assert pixel_to_elevation(1024, 2048, 60.0) == pytest.approx(0.0)
    assert pixel_to_elevation(2048, 2048, 60.0) == pytest.approx(-30.0)


def test_invalid_fov():
    with pytest.raises(ValueError):
        pixel_to_bearing(0, WIDTH, 0.0, 0.0)


def test_locate_stub_returns_camera_position():
    camera = CameraMeta(
        camera_id="CAM-03",
        lat=36.8,
        lon=10.2,
        height_m=500,
        heading_deg=210,
        hfov_deg=HFOV,
        vfov_deg=70,
        image_width=WIDTH,
        image_height=2048,
    )
    location = locate(Box(x1=1810, y1=942, x2=2075, y2=1180), camera)
    assert (location.lat, location.lon) == (36.8, 10.2)
    assert location.method == LocationMethod.CAMERA_POSITION
    assert location.uncertainty_m > 1000
