"""Small geodesy helpers shared by geolocation and forecasting."""

from __future__ import annotations

import math

WGS84_EPSG = 4326
WGS84_A = 6_378_137.0  # semi-major axis (m)
WGS84_F = 1 / 298.257223563  # flattening
EARTH_RADIUS_M = 6_371_008.8  # mean radius (m)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres between two WGS84 points."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def normalize_bearing(deg: float) -> float:
    """Wrap an azimuth to [0, 360)."""
    return deg % 360.0
