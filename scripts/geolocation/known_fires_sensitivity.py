"""Sensitivity of `locate()` to the box position on the known-fire sequences.

Same sequences, boxes, DEM and error definition as `known_fires.py` (bottom-centre anchor).
The box of each sequence is moved in the pixels of its own frame:

- bottom edge only (y2) by -2, -1, +1, +2 pixels (positive = lower in the image);
- whole box horizontally by -2 and +2 pixels.

Writes reports/geolocation/known_fires_sensitivity.csv: one row per shift (central ray elevation,
distance from the camera to the terrain hit, empty when the ray does not hit and the camera position
is returned), then one SUMMARY row per sequence (minimum and maximum error over all shifts, methods
seen).

    python scripts/geolocation/known_fires_sensitivity.py
"""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

from pyproj import Geod

sys.path.insert(0, str(Path(__file__).resolve().parent))
from known_fires import FIRES  # noqa: E402

from emberwatch.common.contracts import CameraMeta  # noqa: E402
from emberwatch.common.geo import haversine_m  # noqa: E402
from emberwatch.geolocation import pixel_to_elevation, rescale_box  # noqa: E402
from emberwatch.geolocation.dem import default_dem  # noqa: E402
from emberwatch.geolocation.locate import CAMERAS_JSON, locate_with_dem  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "reports/geolocation/known_fires_sensitivity.csv"
GEOD = Geod(ellps="WGS84")
SHIFTS = [
    ("bottom", -2), ("bottom", -1), ("bottom", 0), ("bottom", 1), ("bottom", 2),
    ("horizontal", -2), ("horizontal", 2),
]  # fmt: skip
COLUMNS = [
    "sequence_id", "camera_id", "camera_to_fire_km", "shift", "shift_px", "ray_elevation_deg",
    "impact_distance_km", "error_m", "method", "uncertainty_m", "error_min_m", "error_max_m",
    "methods_seen",
]  # fmt: skip


def shifted(box: tuple[float, ...], kind: str, px: int) -> tuple[float, ...]:
    x1, y1, x2, y2 = box
    if kind == "bottom":
        return x1, y1, x2, y2 + px
    return x1 + px, y1, x2 + px, y2


def main() -> None:
    cameras = json.loads(CAMERAS_JSON.read_text(encoding="utf-8"))["cameras"]
    dem = default_dem()
    rows, summary = [], []
    for fire in FIRES:
        camera = CameraMeta.model_validate(cameras[fire.camera_id])
        distance_km = GEOD.inv(camera.lon, camera.lat, fire.lon, fire.lat)[2] / 1000
        results = []
        for kind, px in SHIFTS:
            box = rescale_box(shifted(fire.box, kind, px), fire.frame_size, camera)
            loc = locate_with_dem(box, camera, dem, anchor="bottom")
            elevation = pixel_to_elevation(
                box.y2, camera.image_height, camera.vfov_deg, camera.tilt_deg
            )
            error = haversine_m(loc.lat, loc.lon, fire.lat, fire.lon)
            hit = loc.method.value == "DEM_RAY"
            impact_km = (
                GEOD.inv(camera.lon, camera.lat, loc.lon, loc.lat)[2] / 1000 if hit else None
            )
            results.append((kind, px, error, loc.method.value))
            rows.append(
                {
                    "sequence_id": fire.sequence_id, "camera_id": fire.camera_id,
                    "camera_to_fire_km": f"{distance_km:.1f}", "shift": kind, "shift_px": px,
                    "ray_elevation_deg": f"{elevation:+.3f}",
                    "impact_distance_km": "" if impact_km is None else f"{impact_km:.1f}",
                    "error_m": f"{error:.0f}",
                    "method": loc.method.value, "uncertainty_m": f"{loc.uncertainty_m:.0f}",
                }
            )  # fmt: skip
        errors = [r[2] for r in results]
        methods = sorted({r[3] for r in results})
        base = next(r for r in results if r[1] == 0 and r[0] == "bottom")
        summary.append(
            {
                "sequence_id": fire.sequence_id, "camera_id": fire.camera_id,
                "camera_to_fire_km": f"{distance_km:.1f}", "shift": "SUMMARY",
                "error_min_m": f"{min(errors):.0f}", "error_max_m": f"{max(errors):.0f}",
                "methods_seen": "+".join(methods),
            }
        )  # fmt: skip
        print(
            f"{fire.sequence_id:34s} base {base[2]:>6.0f} m {base[3]:<15s} "
            f"min {min(errors):>6.0f} max {max(errors):>6.0f} methods {'+'.join(methods)}"
        )
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        writer.writerows(summary)
    print(
        f"1 pixel = {math.degrees(math.atan(1 / 1536)):.4f} deg at the image centre (3072 x 2048)"
    )
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
