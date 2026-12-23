"""Interface I2: smoke box to WGS84 location (viewing ray intersected with the DEM)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from pyproj import Geod

from emberwatch.common.contracts import Box, CameraMeta, Location, LocationMethod
from emberwatch.common.geo import EARTH_RADIUS_M, haversine_m
from emberwatch.geolocation.bearing import pixel_to_bearing, pixel_to_elevation
from emberwatch.geolocation.dem import Dem, default_dem

CAMERAS_JSON = Path(__file__).with_name("cameras.json")

# Used when the ray cannot be intersected with the terrain (no DEM, ray above the horizon,
# unknown heading): the camera position is returned with a large uncertainty.
FALLBACK_UNCERTAINTY_M = 10_000.0
# Applied when the heading of the camera cannot be trusted (`orientation_uncertain`).
ORIENTATION_UNCERTAINTY_FACTOR = 2.0

MAX_RANGE_M = 40_000.0
STEP_M = 25.0  # a bit finer than the 30 m DEM grid
REFRACTION_COEFFICIENT = 0.13  # standard atmosphere, reduces the curvature drop
TILT_ERROR_DEG = 0.5  # assumed error on the elevation angle of a pixel
MIN_UNCERTAINTY_M = 30.0  # one DEM cell
# Flagged cameras without a measured value, and the limit above which the heading is useless.
DEFAULT_FLAGGED_BEARING_UNCERTAINTY_DEG = 20.0
UNKNOWN_BEARING_DEG = 90.0

_GEOD = Geod(ellps="WGS84")


@dataclass(frozen=True)
class RayHit:
    """Point where a viewing ray meets the terrain."""

    lat: float
    lon: float
    distance_m: float
    elevation_m: float


@lru_cache(maxsize=1)
def _quality() -> dict[str, dict]:
    return json.loads(CAMERAS_JSON.read_text(encoding="utf-8")).get("quality", {})


def bearing_uncertainty_deg(camera: CameraMeta) -> float:
    """Heading uncertainty of a flagged camera (from the I5 `quality` section), else 0."""
    if not camera.orientation_uncertain:
        return 0.0
    value = _quality().get(camera.camera_id, {}).get("bearing_uncertainty_deg")
    return float(value) if value is not None else DEFAULT_FLAGGED_BEARING_UNCERTAINTY_DEG


def _trace(
    camera: CameraMeta,
    bearing_deg: float,
    elevation_deg: float,
    dem: Dem,
    max_range_m: float,
    step_m: float,
    curvature: bool,
) -> tuple[RayHit | None, tuple[float, float]]:
    """March along a ray. Returns the terrain hit (or None) and the last point with DEM data."""
    distance = np.arange(step_m, max_range_m + step_m / 2, step_m)
    lons, lats, _ = _GEOD.fwd(
        np.full_like(distance, camera.lon),
        np.full_like(distance, camera.lat),
        np.full_like(distance, bearing_deg),
        distance,
    )
    slope = math.tan(math.radians(max(-89.9, min(89.9, elevation_deg))))
    drop = (1 - REFRACTION_COEFFICIENT) * distance**2 / (2 * EARTH_RADIUS_M) if curvature else 0.0
    ray_height = camera.height_m + distance * slope - drop
    terrain = dem.elevation(lats, lons)

    nan = np.flatnonzero(np.isnan(terrain))
    valid = nan[0] if nan.size else terrain.size  # the ray stops where the DEM stops
    if valid == 0:
        return None, (camera.lat, camera.lon)
    last = (float(lats[valid - 1]), float(lons[valid - 1]))

    clearance = (ray_height - terrain)[:valid]
    above = clearance > 0
    if not above.any():  # camera below the surface model: no usable ray
        return None, last
    start = int(np.argmax(above))
    below = ~above[start:]
    if not below.any():
        return None, last
    j = start + int(np.argmax(below))
    t = clearance[j - 1] / (clearance[j - 1] - clearance[j])
    hit_distance = float(distance[j - 1] + t * step_m)
    lon, lat, _ = _GEOD.fwd(camera.lon, camera.lat, bearing_deg, hit_distance)
    ground = float(terrain[j - 1] + t * (terrain[j] - terrain[j - 1]))
    return RayHit(float(lat), float(lon), hit_distance, ground), last


def intersect_ray_with_dem(
    camera: CameraMeta,
    bearing_deg: float,
    elevation_deg: float,
    dem: Dem,
    max_range_m: float = MAX_RANGE_M,
    step_m: float = STEP_M,
    curvature: bool = True,
) -> RayHit | None:
    """First intersection of the viewing ray with the DEM surface, or None.

    The ray starts at the camera (`camera.height_m` above sea level) with the given azimuth
    and elevation angle, and is sampled every `step_m` up to `max_range_m` with bilinear DEM
    interpolation. The hit is refined linearly between the two samples around the crossing.
    """
    return _trace(camera, bearing_deg, elevation_deg, dem, max_range_m, step_m, curvature)[0]


def _fallback(camera: CameraMeta) -> Location:
    uncertainty_m = FALLBACK_UNCERTAINTY_M
    if camera.orientation_uncertain:
        uncertainty_m *= ORIENTATION_UNCERTAINTY_FACTOR
    return Location(
        lat=camera.lat,
        lon=camera.lon,
        uncertainty_m=uncertainty_m,
        method=LocationMethod.CAMERA_POSITION,
    )


def locate_with_dem(
    box: Box,
    camera: CameraMeta,
    dem: Dem,
    anchor: Literal["bottom", "centre"] = "bottom",
) -> Location:
    """`locate()` with an explicit DEM.

    The central ray goes through the bottom-centre of the box (`anchor="bottom"`, the base of
    the plume where the fire is) or through its centre (`anchor="centre"`, kept for comparison
    only). Four more rays give the uncertainty: the left and right edges of the box (widened by
    the heading uncertainty of flagged cameras) and the central elevation +/-
    `TILT_ERROR_DEG`. `uncertainty_m` is the largest distance between the central hit and the
    other hits, at least `MIN_UNCERTAINTY_M`. A side ray that misses the terrain counts with its
    last point inside the DEM.
    Falls back to the camera position when the central ray never hits the terrain or the
    heading is unknown. The box must be in `camera.image_width` x `camera.image_height` pixels.
    """
    heading_error = bearing_uncertainty_deg(camera)
    if heading_error >= UNKNOWN_BEARING_DEG:
        return _fallback(camera)

    x_centre = (box.x1 + box.x2) / 2
    y_centre = box.y2 if anchor == "bottom" else (box.y1 + box.y2) / 2
    azimuth = pixel_to_bearing(x_centre, camera.image_width, camera.heading_deg, camera.hfov_deg)
    elevation = pixel_to_elevation(y_centre, camera.image_height, camera.vfov_deg, camera.tilt_deg)
    left = pixel_to_bearing(box.x1, camera.image_width, camera.heading_deg, camera.hfov_deg)
    right = pixel_to_bearing(box.x2, camera.image_width, camera.heading_deg, camera.hfov_deg)
    # Left and right are measured from the central azimuth so the wrap at 360 degrees is safe.
    left_offset = ((left - azimuth + 180) % 360) - 180
    right_offset = ((right - azimuth + 180) % 360) - 180
    rays = [
        (azimuth + left_offset - heading_error, elevation),
        (azimuth + right_offset + heading_error, elevation),
        (azimuth, elevation + TILT_ERROR_DEG),
        (azimuth, elevation - TILT_ERROR_DEG),
    ]

    centre, _ = _trace(camera, azimuth, elevation, dem, MAX_RANGE_M, STEP_M, True)
    if centre is None:
        return _fallback(camera)
    spread = MIN_UNCERTAINTY_M
    for ray_azimuth, ray_elevation in rays:
        hit, last = _trace(camera, ray_azimuth, ray_elevation, dem, MAX_RANGE_M, STEP_M, True)
        lat, lon = (hit.lat, hit.lon) if hit is not None else last
        spread = max(spread, haversine_m(centre.lat, centre.lon, lat, lon))
    return Location(
        lat=centre.lat, lon=centre.lon, uncertainty_m=spread, method=LocationMethod.DEM_RAY
    )


def locate(box: Box, camera: CameraMeta) -> Location:
    """Estimate the ground position of the plume base in `box` seen from `camera`.

    Intersects the viewing ray of the bottom-centre of the box with the Copernicus DEM found in
    `data/raw/dem` (or `$EMBERWATCH_DEM_DIR`); returns the camera position with a large
    uncertainty (`CAMERA_POSITION`) when that is not possible. The signature is frozen (I2).
    """
    return locate_with_dem(box, camera, default_dem())
