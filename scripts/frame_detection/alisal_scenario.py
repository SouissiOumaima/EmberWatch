"""Geometry of the Alisal Fire (Santa Barbara County, 11 October 2021) seen from Santa Ynez Peak.

Context for the demo video, not a detection: FIgLib has no Alisal sequence (none in
contracts/figlib_splits.csv nor in the online FIgLib index) and the HPWREN image archive was
not reachable, so no image of this fire goes through M2. The script only computes, from the
I5 camera file and the published origin of the fire, which Santa Ynez Peak camera has the
origin in its field of view, at what distance and azimuth, and in which image column the
pinhole model of locate() expects it.

Origin: CAL FIRE, https://www.fire.ca.gov/incidents/2021/10/11/alisal-fire/ and its incident
API (https://incidents.fire.ca.gov/umbraco/api/IncidentApi/List?inactive=true&year=2021, read on
2026-12-20): latitude 34.553, longitude -120.136, started 2021-10-11T21:30:12Z (2:30 PM PDT).

    python scripts/frame_detection/alisal_scenario.py
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from pyproj import Geod

REPO = Path(__file__).resolve().parents[2]
CAMERAS_JSON = REPO / "src/emberwatch/geolocation/cameras.json"
ALISAL_ORIGIN = (34.553, -120.136)  # lat, lon (CAL FIRE incident page)
ALISAL_SOURCE = "https://www.fire.ca.gov/incidents/2021/10/11/alisal-fire/"
SYP_CAMERAS = ("syp-n-mobo-c", "syp-w-mobo-c")
_GEOD = Geod(ellps="WGS84")


def view_of(camera: dict, lat: float, lon: float) -> dict:
    """Distance, azimuth and expected image column of (lat, lon) for an I5 camera entry.

    The column uses the pinhole model of `pixel_to_bearing` (inverse); it is None when the
    point is outside the horizontal field of view.
    """
    azimuth, _, distance_m = _GEOD.inv(camera["lon"], camera["lat"], lon, lat)
    azimuth %= 360
    offset = ((azimuth - camera["heading_deg"] + 180) % 360) - 180
    in_view = abs(offset) < camera["hfov_deg"] / 2
    column = None
    if in_view:
        width = camera["image_width"]
        focal = (width / 2) / math.tan(math.radians(camera["hfov_deg"]) / 2)
        column = width / 2 + focal * math.tan(math.radians(offset))
    return {
        "distance_km": round(distance_m / 1000, 2),
        "azimuth_deg": round(azimuth, 1),
        "offset_from_heading_deg": round(offset, 1),
        "in_view": in_view,
        "expected_column_px": None if column is None else round(column),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cameras", type=Path, default=CAMERAS_JSON)
    args = parser.parse_args(argv)
    cameras = json.loads(args.cameras.read_text(encoding="utf-8"))["cameras"]
    lat, lon = ALISAL_ORIGIN
    print(f"Alisal Fire origin {lat}, {lon} ({ALISAL_SOURCE})")
    for camera_id in SYP_CAMERAS:
        camera = cameras[camera_id]
        view = view_of(camera, lat, lon)
        print(
            f"{camera_id}: heading {camera['heading_deg']} deg, field {camera['hfov_deg']} deg -> "
            + ", ".join(f"{key} {value}" for key, value in view.items())
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
