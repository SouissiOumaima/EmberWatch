"""Pinhole camera model: image coordinates to viewing angles."""

from __future__ import annotations

import math

from emberwatch.common.geo import normalize_bearing


def _focal_px(size_px: float, fov_deg: float) -> float:
    return (size_px / 2) / math.tan(math.radians(fov_deg) / 2)


def pixel_to_bearing(x: float, width: int, heading_deg: float, hfov_deg: float) -> float:
    """Azimuth in degrees [0, 360) of image column `x` for a camera pointing at `heading_deg`."""
    if width <= 0:
        raise ValueError("width must be positive")
    if not 0 < hfov_deg < 180:
        raise ValueError("hfov_deg must be in (0, 180)")
    f = _focal_px(width, hfov_deg)
    offset = math.degrees(math.atan((x - width / 2) / f))
    return normalize_bearing(heading_deg + offset)


def pixel_to_elevation(y: float, height: int, vfov_deg: float, tilt_deg: float = 0.0) -> float:
    """Elevation angle in degrees of image row `y` (positive above the horizon)."""
    if height <= 0:
        raise ValueError("height must be positive")
    if not 0 < vfov_deg < 180:
        raise ValueError("vfov_deg must be in (0, 180)")
    f = _focal_px(height, vfov_deg)
    # Image rows grow downwards, so rows below the centre look below the optical axis.
    return tilt_deg - math.degrees(math.atan((y - height / 2) / f))
