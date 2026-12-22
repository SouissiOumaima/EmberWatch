"""Position of a smoke seen by two cameras: intersection of their lines of sight.

For each alert, the azimuth of the smoke comes from the camera (I5: position, heading, horizontal
field of view, image width) and the alert box (I3, camera pixels), with a pinhole model:

    azimuth = heading + atan((x_centre - width / 2) / f),   f = (width / 2) / tan(hfov / 2)

Its uncertainty (1 sigma) is half the angular width of the box: the smoke may be anywhere across
the box. Two alerts of different cameras whose first detections are less than `window` apart
(default 10 minutes, `TRIANGULATION_WINDOW_MIN`) are intersected in a local metric plane around
the first camera. The intersection must lie in front of both cameras and within `max_range_m`
(default 40 km, `TRIANGULATION_MAX_RANGE_KM`), and the lines must not be near-parallel (angle
between them at least `min_angle_deg`, default 5°): otherwise there is no triangulation and the
alert keeps its own position (camera position, ± 10 km, from `locate()`).

The 95 % ellipse comes from the covariance of the intersection, propagated from the two azimuth
uncertainties through the Jacobian (finite differences), scaled by sqrt(5.991) (chi-square, 2
degrees of freedom).
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass

EARTH_M_PER_DEG_LAT = 110_540.0
EARTH_M_PER_DEG_LON_EQ = 111_320.0
CHI2_95_2D = 5.991


@dataclass(frozen=True)
class Sight:
    camera_id: str
    lat: float
    lon: float
    azimuth_deg: float
    sigma_deg: float


@dataclass(frozen=True)
class Triangulation:
    lat: float
    lon: float
    semi_major_m: float
    semi_minor_m: float
    orientation_deg: float  # azimuth of the major axis, degrees clockwise from north
    angle_between_deg: float
    ranges_m: tuple[float, float]


def settings() -> tuple[float, float, float]:
    window_min = float(os.getenv("TRIANGULATION_WINDOW_MIN", "10"))
    max_range_m = float(os.getenv("TRIANGULATION_MAX_RANGE_KM", "40")) * 1000
    return window_min, max_range_m, 5.0


def sight_from_box(
    camera_id: str,
    lat: float,
    lon: float,
    heading_deg: float,
    hfov_deg: float,
    image_width: int,
    box: list[float],
) -> Sight:
    """Line of sight of the centre of `box` = [x1, y1, x2, y2] in camera pixels."""
    focal = (image_width / 2) / math.tan(math.radians(hfov_deg) / 2)

    def angle(x: float) -> float:
        return math.degrees(math.atan((x - image_width / 2) / focal))

    x1, _, x2, _ = box
    centre = angle((x1 + x2) / 2)
    half_width = abs(angle(x2) - angle(x1)) / 2
    one_pixel = abs(angle(image_width / 2 + 1) - angle(image_width / 2))
    return Sight(
        camera_id=camera_id,
        lat=lat,
        lon=lon,
        azimuth_deg=(heading_deg + centre) % 360,
        sigma_deg=max(half_width, one_pixel),
    )


def _to_plane(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    x = (lon - lon0) * EARTH_M_PER_DEG_LON_EQ * math.cos(math.radians(lat0))
    y = (lat - lat0) * EARTH_M_PER_DEG_LAT
    return x, y


def _from_plane(lat0: float, lon0: float, x: float, y: float) -> tuple[float, float]:
    lat = lat0 + y / EARTH_M_PER_DEG_LAT
    lon = lon0 + x / (EARTH_M_PER_DEG_LON_EQ * math.cos(math.radians(lat0)))
    return lat, lon


def _intersect(
    p1: tuple[float, float], az1: float, p2: tuple[float, float], az2: float
) -> tuple[float, float, float, float] | None:
    """Point where the two rays meet and the distances along each; None if parallel."""
    d1 = (math.sin(math.radians(az1)), math.cos(math.radians(az1)))
    d2 = (math.sin(math.radians(az2)), math.cos(math.radians(az2)))
    det = d1[0] * (-d2[1]) - d1[1] * (-d2[0])
    if abs(det) < 1e-12:
        return None
    bx, by = p2[0] - p1[0], p2[1] - p1[1]
    t1 = (bx * (-d2[1]) - by * (-d2[0])) / det
    t2 = (d1[0] * by - d1[1] * bx) / det
    return p1[0] + t1 * d1[0], p1[1] + t1 * d1[1], t1, t2


def triangulate(a: Sight, b: Sight, max_range_m: float, min_angle_deg: float = 5.0):
    """Intersection of two sights with its 95 % ellipse, or None (see the module docstring)."""
    if a.camera_id == b.camera_id:
        return None
    lat0, lon0 = a.lat, a.lon
    p1 = (0.0, 0.0)
    p2 = _to_plane(lat0, lon0, b.lat, b.lon)
    hit = _intersect(p1, a.azimuth_deg, p2, b.azimuth_deg)
    if hit is None:
        return None
    x, y, t1, t2 = hit
    if t1 <= 0 or t2 <= 0 or t1 > max_range_m or t2 > max_range_m:
        return None
    between = abs((a.azimuth_deg - b.azimuth_deg + 180) % 360 - 180)
    between = min(between, 180 - between)
    if between < min_angle_deg:
        return None

    # Jacobian of (x, y) with respect to the two azimuths (degrees), by finite differences
    step = 1e-3
    columns = []
    for da, db in ((step, 0.0), (0.0, step)):
        moved = _intersect(p1, a.azimuth_deg + da, p2, b.azimuth_deg + db)
        if moved is None:
            return None
        columns.append(((moved[0] - x) / step, (moved[1] - y) / step))
    (j11, j21), (j12, j22) = columns
    s1, s2 = a.sigma_deg**2, b.sigma_deg**2
    cxx = j11 * j11 * s1 + j12 * j12 * s2
    cyy = j21 * j21 * s1 + j22 * j22 * s2
    cxy = j11 * j21 * s1 + j12 * j22 * s2
    trace, det = cxx + cyy, cxx * cyy - cxy * cxy
    gap = math.sqrt(max(trace * trace / 4 - det, 0.0))
    major, minor = trace / 2 + gap, max(trace / 2 - gap, 0.0)
    # eigenvector of the largest eigenvalue, as an azimuth (x east, y north)
    if abs(cxy) > 1e-12:
        vx, vy = major - cyy, cxy
    else:
        vx, vy = (1.0, 0.0) if cxx >= cyy else (0.0, 1.0)
    orientation = math.degrees(math.atan2(vx, vy)) % 180
    scale = math.sqrt(CHI2_95_2D)
    lat, lon = _from_plane(lat0, lon0, x, y)
    return Triangulation(
        lat=lat,
        lon=lon,
        semi_major_m=scale * math.sqrt(major),
        semi_minor_m=scale * math.sqrt(minor),
        orientation_deg=orientation,
        angle_between_deg=between,
        ranges_m=(t1, t2),
    )


def ellipse_polygon(t: Triangulation, points: int = 48) -> list[list[float]]:
    """The ellipse as [lat, lon] points, for the map."""
    theta = math.radians(t.orientation_deg)
    out = []
    for i in range(points):
        u = 2 * math.pi * i / points
        a, b = t.semi_major_m * math.cos(u), t.semi_minor_m * math.sin(u)
        # major axis along azimuth theta: unit (sin, cos); minor axis perpendicular
        x = a * math.sin(theta) + b * math.cos(theta)
        y = a * math.cos(theta) - b * math.sin(theta)
        lat, lon = _from_plane(t.lat, t.lon, x, y)
        out.append([round(lat, 6), round(lon, 6)])
    return out
