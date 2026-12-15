"""Localisation error of `locate()` on FIgLib fires with a known ignition location.

For each sequence below a smoke box was drawn by hand on an early frame (the frame is named
in the table, the boxes are in the pixels of that frame). `locate()` is run on the box and the
distance to the reported fire location is written to reports/geolocation/known_fires.csv,
followed by the median and maximum error.

The reference point is the location published on the CAL FIRE incident page (usually the
road intersection of the first report), so it is itself accurate to a few hundred metres.

Both anchors are reported: the bottom-centre of the box (what `locate()` does) and the centre
of the box (comparison only). The choice of the bottom-centre was made after looking at these
5 sequences, so the numbers are indicative only, not an independent validation.

Needs the DEM tiles of data/raw/dem (scripts/geolocation/download_dem.py).

    python scripts/geolocation/known_fires.py
"""

from __future__ import annotations

import csv
import json
import statistics
from dataclasses import dataclass
from pathlib import Path

from pyproj import Geod

from emberwatch.common.contracts import Box, CameraMeta
from emberwatch.common.geo import haversine_m
from emberwatch.geolocation import pixel_to_bearing
from emberwatch.geolocation.dem import default_dem
from emberwatch.geolocation.locate import CAMERAS_JSON, locate_with_dem

OUT = Path(__file__).resolve().parents[2] / "reports/geolocation/known_fires.csv"
CAL_FIRE = "https://www.fire.ca.gov/incidents"
GEOD = Geod(ellps="WGS84")


@dataclass(frozen=True)
class KnownFire:
    sequence_id: str
    camera_id: str
    frame: str
    frame_size: tuple[int, int]
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 in the pixels of the frame
    lat: float
    lon: float
    source: str


FIRES = [
    KnownFire(
        "20200905_ValleyFire_lp-n-mobo-c", "lp-n-mobo-c", "1599341521_+00300.jpg", (3072, 2048),
        (2625, 735, 2730, 1010), 32.765615, -116.692705, f"{CAL_FIRE}/2020/9/5/valley-fire",
    ),
    KnownFire(
        "20200905_ValleyFire_pi-w-mobo-c", "pi-w-mobo-c", "1599341409_+00300.jpg", (2048, 1536),
        (1280, 688, 1335, 745), 32.765615, -116.692705, f"{CAL_FIRE}/2020/9/5/valley-fire",
    ),
    KnownFire(
        "20200905_ValleyFire_sm-e-mobo-c", "sm-e-mobo-c", "1599342269_+00900.jpg", (3072, 2048),
        (920, 813, 1115, 1048), 32.765615, -116.692705, f"{CAL_FIRE}/2020/9/5/valley-fire",
    ),
    KnownFire(
        "20240729_NixonFire_hp-n-mobo-c", "hp-n-mobo-c", "1722281856_+00900.jpg", (3072, 2048),
        (2170, 946, 2490, 1120), 33.4773, -116.7805, f"{CAL_FIRE}/2024/7/29/nixon-fire",
    ),
    KnownFire(
        "20250610_CahuillaFire_hp-n-mobo-c", "hp-n-mobo-c", "1749584374_+00899.jpg", (3072, 2048),
        (2175, 945, 2335, 1070), 33.540872, -116.740299, f"{CAL_FIRE}/2025/6/10/cahuilla-fire",
    ),
]  # fmt: skip

COLUMNS = [
    "fire", "sequence_id", "camera_id", "frame", "box_px", "camera_to_fire_km",
    "bottom_error_m", "bottom_method", "bottom_uncertainty_m", "bottom_bearing_error_deg",
    "centre_error_m", "centre_method", "centre_uncertainty_m", "centre_bearing_error_deg",
    "true_lat", "true_lon", "source",
]  # fmt: skip


def to_camera_pixels(box: tuple[float, ...], size: tuple[int, int], camera: CameraMeta) -> Box:
    """Express a box drawn on a frame of another size in the pixels of `camera.image_*`.

    The horizontal field of view is the same for every frame size of a camera, so the frame is
    scaled uniformly about its centre.
    """
    scale = camera.image_width / size[0]
    cx, cy = size[0] / 2, size[1] / 2
    x1, y1, x2, y2 = box
    return Box(
        x1=camera.image_width / 2 + (x1 - cx) * scale,
        y1=camera.image_height / 2 + (y1 - cy) * scale,
        x2=camera.image_width / 2 + (x2 - cx) * scale,
        y2=camera.image_height / 2 + (y2 - cy) * scale,
    )


def evaluate(fire: KnownFire, camera: CameraMeta, dem) -> dict:
    box = to_camera_pixels(fire.box, fire.frame_size, camera)
    true_azimuth, _, distance = GEOD.inv(camera.lon, camera.lat, fire.lon, fire.lat)
    row = {
        "fire": fire.sequence_id.split("_")[1],
        "sequence_id": fire.sequence_id,
        "camera_id": fire.camera_id,
        "frame": fire.frame,
        "box_px": " ".join(f"{v:.0f}" for v in fire.box),
        "camera_to_fire_km": f"{distance / 1000:.1f}",
        "true_lat": fire.lat,
        "true_lon": fire.lon,
        "source": fire.source,
    }
    x_centre = (box.x1 + box.x2) / 2
    azimuth = pixel_to_bearing(x_centre, camera.image_width, camera.heading_deg, camera.hfov_deg)
    bearing_error = ((azimuth - true_azimuth + 180) % 360) - 180
    for anchor in ("bottom", "centre"):
        location = locate_with_dem(box, camera, dem, anchor=anchor)
        row[f"{anchor}_error_m"] = haversine_m(location.lat, location.lon, fire.lat, fire.lon)
        row[f"{anchor}_method"] = location.method.value
        row[f"{anchor}_uncertainty_m"] = f"{location.uncertainty_m:.0f}"
        row[f"{anchor}_bearing_error_deg"] = f"{bearing_error:+.2f}"  # same column of the box
    return row


def main() -> None:
    cameras = json.loads(CAMERAS_JSON.read_text(encoding="utf-8"))["cameras"]
    dem = default_dem()
    rows = [
        evaluate(fire, CameraMeta.model_validate(cameras[fire.camera_id]), dem) for fire in FIRES
    ]
    errors = {a: [row[f"{a}_error_m"] for row in rows] for a in ("bottom", "centre")}
    for row in rows:
        for anchor in errors:
            row[f"{anchor}_error_m"] = f"{row[f'{anchor}_error_m']:.0f}"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        for name, fn in (("MEDIAN", statistics.median), ("MAX", max)):
            summary = {"sequence_id": name}
            summary.update({f"{a}_error_m": f"{fn(e):.0f}" for a, e in errors.items()})
            writer.writerow(summary)
    for row in rows:
        print(
            f"{row['sequence_id']:34s} {row['camera_to_fire_km']:>5s} km "
            f"bearing {row['bottom_bearing_error_deg']:>6s} | "
            f"bottom {row['bottom_error_m']:>6s} m {row['bottom_method']:<15s} | "
            f"centre {row['centre_error_m']:>6s} m {row['centre_method']}"
        )
    for a, e in errors.items():
        print(f"{a}: median {statistics.median(e):.0f} m, max {max(e):.0f} m")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
