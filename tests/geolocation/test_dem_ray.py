"""Ray / DEM intersection on synthetic terrain with known answers."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
import rasterio
from pyproj import Geod
from rasterio.transform import from_origin

from emberwatch.common.contracts import Box, CameraMeta, LocationMethod
from emberwatch.geolocation import locate
from emberwatch.geolocation.dem import GridDem, TileDem, default_dem, tile_name
from emberwatch.geolocation.locate import (
    FALLBACK_UNCERTAINTY_M,
    MIN_UNCERTAINTY_M,
    intersect_ray_with_dem,
    locate_with_dem,
)

GEOD = Geod(ellps="WGS84")
CAMERAS = Path(__file__).resolve().parents[2] / "src/emberwatch/geolocation/cameras.json"
LAT0, LON0 = 33.0, -117.0
METRES_PER_DEG = 110_000.0  # slope of the synthetic DEMs, not a geodesic constant


def grid(height_of_lat, half_extent_deg: float = 1.0, res: float = 0.005) -> GridDem:
    """Synthetic DEM around (LAT0, LON0) whose height depends on latitude only."""
    n = int(2 * half_extent_deg / res)
    lats = LAT0 + half_extent_deg - (np.arange(n) + 0.5) * res
    values = np.repeat(height_of_lat(lats)[:, None], n, axis=1)
    return GridDem(values, LON0 - half_extent_deg, LAT0 + half_extent_deg, res, res)


def flat(height_m: float = 0.0) -> GridDem:
    return grid(lambda lat: np.full_like(lat, height_m))


def make_camera(**kwargs) -> CameraMeta:
    fields = dict(
        camera_id="synthetic", lat=LAT0, lon=LON0, height_m=100.0, heading_deg=90.0,
        hfov_deg=90.0, vfov_deg=90.0, image_width=1000, image_height=1000, tilt_deg=0.0,
    )  # fmt: skip
    return CameraMeta(**{**fields, **kwargs})


def test_flat_ground_hit_at_the_expected_range():
    hit = intersect_ray_with_dem(
        make_camera(), 90.0, -math.degrees(math.atan(0.1)), flat(), curvature=False
    )
    assert hit is not None
    assert hit.distance_m == pytest.approx(1000.0, abs=0.5)
    assert hit.elevation_m == pytest.approx(0.0, abs=0.01)
    azimuth, _, distance = GEOD.inv(LON0, LAT0, hit.lon, hit.lat)
    assert azimuth == pytest.approx(90.0, abs=1e-3)
    assert distance == pytest.approx(1000.0, abs=0.5)


def test_flat_ground_hit_follows_the_azimuth():
    hit = intersect_ray_with_dem(make_camera(), 225.0, -5.0, flat(), curvature=False)
    azimuth, _, distance = GEOD.inv(LON0, LAT0, hit.lon, hit.lat)
    assert azimuth % 360 == pytest.approx(225.0, abs=1e-3)
    assert distance == pytest.approx(100 / math.tan(math.radians(5.0)), abs=0.5)


def test_sloped_ground_facing_uphill():
    slope = 0.05  # rises 5 m per 100 m going north
    dem = grid(lambda lat: 200 + slope * (lat - LAT0) * METRES_PER_DEG)
    camera = make_camera(height_m=300.0)
    hit = intersect_ray_with_dem(camera, 0.0, 0.0, dem, curvature=False)
    # A horizontal ray at 300 m meets the terrain where it reaches 300 m.
    expected_lat = LAT0 + 100 / (slope * METRES_PER_DEG)
    assert hit.lat == pytest.approx(expected_lat, abs=2e-5)
    assert hit.elevation_m == pytest.approx(300.0, abs=0.1)


def test_sloped_ground_changes_the_hit_range():
    camera = make_camera(height_m=300.0)
    elevation = -math.degrees(math.atan(0.1))
    uphill = grid(lambda lat: 200 + 0.05 * (lat - LAT0) * METRES_PER_DEG)
    downhill = grid(lambda lat: 200 - 0.05 * (lat - LAT0) * METRES_PER_DEG)
    # Ray 300 - 0.1 d meets terrain 200 +/- 0.05 d at 100 / 0.15 and 100 / 0.05 metres.
    near = intersect_ray_with_dem(camera, 0.0, elevation, uphill, curvature=False)
    far = intersect_ray_with_dem(camera, 0.0, elevation, downhill, curvature=False)
    assert near.distance_m == pytest.approx(100 / 0.15, rel=0.01)
    assert far.distance_m == pytest.approx(100 / 0.05, rel=0.01)


def test_ray_pointing_above_the_horizon_never_hits():
    assert intersect_ray_with_dem(make_camera(), 90.0, 1.0, flat()) is None


def test_ray_beyond_the_maximum_range_never_hits():
    # 100 m high, 0.05 degrees below the horizon: ground would be 115 km away.
    assert intersect_ray_with_dem(make_camera(), 90.0, -0.05, flat(), curvature=False) is None


def test_earth_curvature_brings_the_hit_closer():
    flat_hit = intersect_ray_with_dem(make_camera(), 90.0, -0.2, flat(), curvature=False)
    curved_hit = intersect_ray_with_dem(make_camera(), 90.0, -0.2, flat(), curvature=True)
    assert curved_hit.distance_m < flat_hit.distance_m


def test_ray_leaving_the_dem_stops_without_a_hit():
    small = grid(lambda lat: np.zeros_like(lat), half_extent_deg=0.05)
    assert intersect_ray_with_dem(make_camera(), 90.0, -0.2, small) is None


def test_hill_between_camera_and_target_hides_the_ground_behind_it():
    # 300 m ridge about 5 km north of the camera.
    def ridge(lat):
        return np.where(np.abs((lat - LAT0) * METRES_PER_DEG - 5_000) < 300, 300.0, 0.0)

    hit = intersect_ray_with_dem(make_camera(), 0.0, -1.0, grid(ridge, res=0.001), curvature=False)
    assert hit.elevation_m > 10.0  # on the ridge, not on the plain behind it
    assert hit.distance_m < 100 / math.tan(math.radians(1.0)) - 500


def test_locate_on_flat_ground_with_uncertainty():
    box = Box(x1=495, y1=540, x2=505, y2=550)  # bottom edge 50 px below the axis: 5.7 degrees down
    location = locate_with_dem(box, make_camera(), flat())
    assert location.method == LocationMethod.DEM_RAY
    _, _, distance = GEOD.inv(LON0, LAT0, location.lon, location.lat)
    assert distance == pytest.approx(1000.0, rel=0.01)
    # +/- 0.5 degree of elevation moves the hit by about 90 m, the box width by about 10 m.
    assert 70 < location.uncertainty_m < 130


def test_wider_box_and_uncertain_heading_widen_the_uncertainty():
    box = Box(x1=495, y1=540, x2=505, y2=550)
    wide = Box(x1=300, y1=540, x2=700, y2=550)
    base = locate_with_dem(box, make_camera(), flat()).uncertainty_m
    assert locate_with_dem(wide, make_camera(), flat()).uncertainty_m > 2 * base
    flagged = make_camera(orientation_uncertain=True)  # not in cameras.json: default 20 degrees
    assert locate_with_dem(box, flagged, flat()).uncertainty_m > 3 * base


def test_edge_pixels_are_handled():
    camera = make_camera()
    left_edge = locate_with_dem(Box(x1=0, y1=700, x2=4, y2=704), camera, flat())
    right_edge = locate_with_dem(Box(x1=996, y1=700, x2=1000, y2=704), camera, flat())
    bottom = locate_with_dem(Box(x1=498, y1=996, x2=502, y2=1000), camera, flat())
    assert left_edge.method == right_edge.method == bottom.method == LocationMethod.DEM_RAY
    # Mirror images about the heading: same distance from the camera.
    d_left = GEOD.inv(LON0, LAT0, left_edge.lon, left_edge.lat)[2]
    d_right = GEOD.inv(LON0, LAT0, right_edge.lon, right_edge.lat)[2]
    assert d_left == pytest.approx(d_right, rel=1e-3)
    assert GEOD.inv(LON0, LAT0, bottom.lon, bottom.lat)[2] < 120  # 100 m tower, 45 degrees down


def test_box_above_the_horizon_falls_back_to_the_camera_position():
    location = locate_with_dem(Box(x1=495, y1=0, x2=505, y2=10), make_camera(), flat())
    assert location.method == LocationMethod.CAMERA_POSITION
    assert (location.lat, location.lon) == (LAT0, LON0)
    assert location.uncertainty_m == FALLBACK_UNCERTAINTY_M


def test_camera_with_unknown_heading_falls_back():
    entries = json.loads(CAMERAS.read_text(encoding="utf-8"))["cameras"]
    camera = CameraMeta.model_validate(entries["smer-tcs9-mobo-c"])
    dem = GridDem(np.zeros((400, 400)), camera.lon - 1, camera.lat + 1, 0.005, 0.005)
    location = locate_with_dem(Box(x1=1500, y1=1200, x2=1600, y2=1300), camera, dem)
    assert location.method == LocationMethod.CAMERA_POSITION
    assert location.uncertainty_m == 2 * FALLBACK_UNCERTAINTY_M


def test_uncertainty_has_a_floor():
    box = Box(x1=499.9, y1=700, x2=500.1, y2=700.1)
    assert locate_with_dem(box, make_camera(), flat()).uncertainty_m >= MIN_UNCERTAINTY_M


def test_bilinear_sampling_is_exact_on_a_plane():
    dem = grid(lambda lat: 10 + 2 * (lat - LAT0))
    lats = np.array([LAT0 + 0.1234, LAT0 - 0.4321])
    got = dem.elevation(lats, np.array([LON0, LON0 + 0.3]))
    assert got == pytest.approx(10 + 2 * (lats - LAT0), abs=1e-9)
    assert np.isnan(dem.elevation(np.array([LAT0 + 5.0]), np.array([LON0]))).all()


def write_tile(directory: Path, lat: int, lon: int, value: float) -> None:
    data = np.full((100, 100), value, dtype="float32")
    with rasterio.open(
        directory / f"{tile_name(lat, lon)}.tif", "w", driver="GTiff", height=100, width=100,
        count=1, dtype="float32", crs="EPSG:4326", transform=from_origin(lon, lat + 1, 0.01, 0.01),
    ) as dst:  # fmt: skip
        dst.write(data, 1)


def test_tile_names_follow_the_copernicus_convention():
    assert tile_name(33, -118) == "Copernicus_DSM_COG_10_N33_00_W118_00_DEM"
    assert tile_name(-5, 7) == "Copernicus_DSM_COG_10_S05_00_E007_00_DEM"


def test_tile_dem_reads_tiles_ocean_and_missing_data(tmp_path):
    write_tile(tmp_path, 33, -118, 250.0)
    (tmp_path / "ocean_tiles.txt").write_text(tile_name(32, -118) + "\n")
    dem = TileDem(tmp_path)
    got = dem.elevation(np.array([33.5, 32.5, 34.5]), np.array([-117.5, -117.5, -117.5]))
    assert got[0] == pytest.approx(250.0)
    assert got[1] == 0.0
    assert np.isnan(got[2])


def test_locate_uses_the_dem_folder_of_the_environment(monkeypatch, tmp_path):
    write_tile(tmp_path, 33, -118, 100.0)
    monkeypatch.setenv("EMBERWATCH_DEM_DIR", str(tmp_path))
    entries = json.loads(CAMERAS.read_text(encoding="utf-8"))["cameras"]
    camera = CameraMeta.model_validate(entries["rm-n-mobo-c"])  # 518 m, 418 m above the plain
    location = locate(Box(x1=1810, y1=942, x2=2075, y2=1180), camera)
    assert location.method == LocationMethod.DEM_RAY
    assert 0 < GEOD.inv(camera.lon, camera.lat, location.lon, location.lat)[2] < 3_000
    assert default_dem().directory == tmp_path


def test_ray_goes_through_the_bottom_of_the_box_by_default():
    box = Box(x1=495, y1=400, x2=505, y2=550)  # tall plume, base 5.7 degrees below the axis
    bottom = locate_with_dem(box, make_camera(), flat())
    centre = locate_with_dem(box, make_camera(), flat(), anchor="centre")
    distance = GEOD.inv(LON0, LAT0, bottom.lon, bottom.lat)[2]
    assert distance == pytest.approx(1000.0, rel=0.01)
    # The centre of the box is above the horizon: no hit, camera position.
    assert centre.method == LocationMethod.CAMERA_POSITION


def test_ray_crosses_a_tile_border_and_an_ocean_tile(tmp_path):
    write_tile(tmp_path, 33, -118, 0.0)
    write_tile(tmp_path, 33, -117, 0.0)
    (tmp_path / "ocean_tiles.txt").write_text(tile_name(32, -118) + "\n")
    dem = TileDem(tmp_path)
    camera = make_camera(lat=33.5, lon=-117.02, height_m=300.0)
    hit = intersect_ray_with_dem(camera, 270.0, -2.0, dem, curvature=False)  # crosses lon -117
    assert hit.lon < -117.0
    assert hit.distance_m == pytest.approx(300 / math.tan(math.radians(2.0)), abs=1.0)
    south = make_camera(lat=33.05, lon=-117.5, height_m=300.0)  # tile below is open sea
    hit = intersect_ray_with_dem(south, 180.0, -2.0, dem, curvature=False)
    assert hit.lat < 33.0 and hit.elevation_m == 0.0


def test_ray_into_a_missing_tile_stops_without_a_hit(tmp_path):
    write_tile(tmp_path, 33, -118, 0.0)  # nothing to the south, not listed as sea
    camera = make_camera(lat=33.05, lon=-117.5, height_m=300.0)
    assert intersect_ray_with_dem(camera, 180.0, -0.3, TileDem(tmp_path)) is None
