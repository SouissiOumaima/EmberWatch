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

`INDEPENDENT_FIRES` holds sequences evaluated after that choice was frozen. They are reported
separately (reports/geolocation/known_fires_independent.csv) and never enter the median and the
maximum above. Each one is run twice: with the heading and tilt of cameras.json ("nominal") and
with the dated calibration of camera_calibrations.json ("calibrated", only heading and tilt are
applied because `locate()` is a pinhole model). The calibration was fitted on the frame itself
without the fire position, but the box and the nominal result had been seen before the fit.

For an independent sequence the headline figure is the error against reference B (`error_b_m`),
the point that agrees with the visible plume; the CAL FIRE error (`error_a_m`) is reported next
to it. The CAL FIRE reference is kept unchanged for the 5 sequences above.

Whittier has two boxes: the tile sent by the temporal detector (the headline) and, outside the
protocol, the box of the alert that the M2 YOLO demo pipeline of the platform (member 2) raises
earlier in the same sequence. That box was not chosen by us and tunes nothing; it is run with the
same dated calibration.

Around the dated calibration of each independent box, four grids move the heading, the tilt and
the bottom edge of the box (`grid_cases`). Every case, then one SUMMARY row per grid (minimum and
maximum errors, how often B is inside the uncertainty circle), is written to
reports/geolocation/known_fires_independent_grids.csv and the summaries are printed.

Needs the DEM tiles of data/raw/dem (scripts/geolocation/download_dem.py).

    python scripts/geolocation/known_fires.py
"""

from __future__ import annotations

import csv
import json
import statistics
from dataclasses import dataclass, replace
from pathlib import Path

from pyproj import Geod

from emberwatch.common.contracts import CameraMeta
from emberwatch.common.geo import haversine_m
from emberwatch.geolocation import pixel_to_bearing, pixel_to_elevation, rescale_box
from emberwatch.geolocation.calibrations import calibrated_camera, find_calibration
from emberwatch.geolocation.dem import default_dem
from emberwatch.geolocation.locate import CAMERAS_JSON, locate_with_dem

OUT = Path(__file__).resolve().parents[2] / "reports/geolocation/known_fires.csv"
OUT_INDEPENDENT = (
    Path(__file__).resolve().parents[2] / "reports/geolocation/known_fires_independent.csv"
)
OUT_GRIDS = (
    Path(__file__).resolve().parents[2] / "reports/geolocation/known_fires_independent_grids.csv"
)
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
    independent: bool = False  # evaluated after the anchor choice was frozen
    alt_lat: float | None = None  # second reference point, reported in addition
    alt_lon: float | None = None
    alt_source: str = ""
    note: str = ""  # copied to every row of the independent CSV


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

WHITTIER_NOTE = (
    "headline figure: error_b_m (Wikipedia point, consistent with the visible plume; the less "
    "favourable of the two once calibrated). error_a_m (CAL FIRE) is reported next to it: that "
    "point is more than 600 px from the plume with a clear line of sight, and the calibrated ray "
    "points the right way but lands short of the fire (near ridge), so a small error against A "
    "is partly a coincidence"
)

WHITTIER_YOLO_NOTE = (
    "second box of the same sequence, outside the protocol: the box of the alert that the M2 YOLO "
    "demo pipeline of the platform (member 2) raises at +240 s, tight on the smoke. It was not "
    "chosen by us and tunes nothing. The dated calibration was fitted on the +360 s frame and is "
    "applied to this earlier frame of the same sequence (same aim assumed). The headline of the "
    "Whittier test stays the tile box"
)

# Box of the detector as sent (tile box in original pixels, converted from the 1856 x 1040 tile
# frame), not drawn by hand: its bottom edge is the edge of a tile, not the base of the smoke.
WHITTIER_TILE = KnownFire(
    "20170708_Whittier_syp-n-mobo-c", "syp-n-mobo-c", "1499546623_+00360.jpg", (3072, 2048),
    (1350.6, 818.0, 1721.4, 1147.6), 34.55096, -119.9494, f"{CAL_FIRE}/2017/7/8/whittier-fire",
    independent=True, alt_lat=34.567, alt_lon=-119.953, alt_source="Wikipedia, Whittier Fire",
    note=WHITTIER_NOTE,
)  # fmt: skip

# Box of the M2 YOLO alert of the demo (scripts/frame_detection/build_demo_mocks.py, member 2),
# already in the pixels of the 3072 x 2048 camera image; same references as the tile box.
WHITTIER_YOLO = replace(
    WHITTIER_TILE,
    frame="1499546503_+00240.jpg",
    box=(1489.8, 984.7, 1763.1, 1079.9),
    note=WHITTIER_YOLO_NOTE,
)

INDEPENDENT_FIRES = [WHITTIER_TILE, WHITTIER_YOLO]

SHIFTS = [
    ("bottom", -2), ("bottom", -1), ("bottom", 0), ("bottom", 1), ("bottom", 2),
    ("horizontal", -2), ("horizontal", 2),
]  # fmt: skip

COLUMNS = [
    "fire", "sequence_id", "camera_id", "frame", "box_px", "camera_to_fire_km",
    "bottom_error_m", "bottom_method", "bottom_uncertainty_m", "bottom_bearing_error_deg",
    "centre_error_m", "centre_method", "centre_uncertainty_m", "centre_bearing_error_deg",
    "true_lat", "true_lon", "source",
]  # fmt: skip


# Spread of the horizon fit of the Whittier calibration (chapter M5, section 7): heading from the
# lens models and the column windows, tilt from the fit. The row shifts are in image pixels
# (positive = lower in the image).
FIT_HEADINGS = (20.5, 21.5, 22.43, 23.3, 24.0)
FIT_TILTS = (-9.4, -10.19, -11.1)
ROW_SHIFTS = (-60, 0, 30)

GRID_COLUMNS = [
    "sequence_id", "frame", "box_px", "row", "grid", "heading_deg", "tilt_deg", "bottom_shift_px",
    "method", "lat", "lon", "uncertainty_m", "impact_distance_km", "error_a_m", "error_b_m",
    "b_inside_circle", "n_cases", "error_b_min_m", "error_b_max_m", "error_a_min_m",
    "error_a_max_m", "impact_min_km", "impact_max_km", "b_inside_count", "b_within_1km_count",
    "methods_seen",
]  # fmt: skip

INDEPENDENT_COLUMNS = [
    "sequence_id", "camera_id", "frame", "box_px", "calibration", "heading_deg", "tilt_deg",
    "shift", "shift_px", "ray_azimuth_deg", "ray_elevation_deg", "method", "lat", "lon",
    "uncertainty_m", "impact_distance_km", "error_a_m", "error_b_m", "camera_to_a_km",
    "camera_to_b_km", "bearing_error_a_deg", "bearing_error_b_deg", "source_a", "source_b", "note",
]  # fmt: skip


def evaluate_independent(fire: KnownFire, camera: CameraMeta, dem) -> list[dict]:
    """Nominal and calibrated runs on the box of `fire`, bottom-centre anchor, 7 box positions.

    Reference A is the CAL FIRE point (`lat`, `lon`), reference B the second point (`alt_*`).
    """
    assert fire.alt_lat is not None and fire.alt_lon is not None
    calibrated = calibrated_camera(camera, fire.sequence_id)
    if calibrated is camera:
        raise ValueError(f"no calibration for {fire.sequence_id} in camera_calibrations.json")
    references = {"a": (fire.lat, fire.lon), "b": (fire.alt_lat, fire.alt_lon)}
    rows = []
    for label, cam in (("nominal", camera), ("calibrated", calibrated)):
        truth = {
            k: GEOD.inv(cam.lon, cam.lat, lon, lat) for k, (lat, lon) in references.items()
        }  # (azimuth, back azimuth, distance)
        for kind, px in SHIFTS:
            x1, y1, x2, y2 = fire.box
            moved = (x1, y1, x2, y2 + px) if kind == "bottom" else (x1 + px, y1, x2 + px, y2)
            box = rescale_box(moved, fire.frame_size, cam)
            location = locate_with_dem(box, cam, dem, anchor="bottom")
            azimuth = pixel_to_bearing(
                (box.x1 + box.x2) / 2, cam.image_width, cam.heading_deg, cam.hfov_deg
            )
            elevation = pixel_to_elevation(box.y2, cam.image_height, cam.vfov_deg, cam.tilt_deg)
            hit = location.method.value == "DEM_RAY"
            impact_km = GEOD.inv(cam.lon, cam.lat, location.lon, location.lat)[2] / 1000
            rows.append(
                {
                    "sequence_id": fire.sequence_id, "camera_id": fire.camera_id,
                    "frame": fire.frame, "box_px": " ".join(f"{v:.1f}" for v in fire.box),
                    "calibration": label, "heading_deg": f"{cam.heading_deg:.2f}",
                    "tilt_deg": f"{cam.tilt_deg:.2f}", "shift": kind, "shift_px": px,
                    "ray_azimuth_deg": f"{azimuth:.2f}", "ray_elevation_deg": f"{elevation:+.3f}",
                    "method": location.method.value, "lat": f"{location.lat:.5f}",
                    "lon": f"{location.lon:.5f}", "uncertainty_m": f"{location.uncertainty_m:.0f}",
                    "impact_distance_km": f"{impact_km:.2f}" if hit else "",
                    "error_a_m": f"{haversine_m(location.lat, location.lon, *references['a']):.0f}",
                    "error_b_m": f"{haversine_m(location.lat, location.lon, *references['b']):.0f}",
                    "camera_to_a_km": f"{truth['a'][2] / 1000:.2f}",
                    "camera_to_b_km": f"{truth['b'][2] / 1000:.2f}",
                    "bearing_error_a_deg": f"{((azimuth - truth['a'][0] + 180) % 360) - 180:+.2f}",
                    "bearing_error_b_deg": f"{((azimuth - truth['b'][0] + 180) % 360) - 180:+.2f}",
                    "source_a": fire.source, "source_b": fire.alt_source, "note": fire.note,
                }
            )  # fmt: skip
    return rows


def grid_cases(entry: dict) -> dict[str, list[tuple[float, float, int]]]:
    """(heading, tilt, bottom-edge shift) of every case of the four grids of a dated calibration.

    fit_range: the spread of the fit (15 cases). stated_uncertainty: heading and tilt within the
    stated uncertainty of the entry, 5 x 5 values. bottom_row: the central calibration with the
    bottom edge of the box moved. combined: heading, tilt and bottom edge at three values each.
    """
    heading, tilt = entry["heading_deg"], entry["tilt_deg"]
    d_heading, d_tilt = entry["uncertainty"]["heading_deg"], entry["uncertainty"]["tilt_deg"]
    five, three = (-1.0, -0.5, 0.0, 0.5, 1.0), (-1.0, 0.0, 1.0)
    return {
        "fit_range": [(h, t, 0) for h in FIT_HEADINGS for t in FIT_TILTS],
        "stated_uncertainty": [
            (heading + a * d_heading, tilt + b * d_tilt, 0) for a in five for b in five
        ],
        "bottom_row": [(heading, tilt, dy) for dy in ROW_SHIFTS],
        "combined": [
            (heading + a * d_heading, tilt + b * d_tilt, dy)
            for a in three
            for b in three
            for dy in ROW_SHIFTS
        ],
    }


def evaluate_grids(fire: KnownFire, camera: CameraMeta, dem) -> list[dict]:
    """`locate()` on the box of `fire` for every case of `grid_cases`, bottom-centre anchor.

    Errors and uncertainty are in metres, `impact_km` is None when the ray misses the terrain.
    """
    entry = find_calibration(fire.camera_id, sequence_id=fire.sequence_id)
    calibrated = calibrated_camera(camera, fire.sequence_id)
    if entry is None or calibrated is camera:
        raise ValueError(f"no calibration for {fire.sequence_id} in camera_calibrations.json")
    assert fire.alt_lat is not None and fire.alt_lon is not None
    x1, y1, x2, y2 = fire.box
    reference_a, reference_b = (fire.lat, fire.lon), (fire.alt_lat, fire.alt_lon)
    rows = []
    for grid, cases in grid_cases(entry).items():
        for heading, tilt, shift in cases:
            cam = calibrated.model_copy(update={"heading_deg": heading, "tilt_deg": tilt})
            box = rescale_box((x1, y1, x2, y2 + shift), fire.frame_size, cam)
            location = locate_with_dem(box, cam, dem, anchor="bottom")
            hit = location.method.value == "DEM_RAY"
            rows.append(
                {
                    "grid": grid, "heading_deg": heading, "tilt_deg": tilt, "shift_px": shift,
                    "method": location.method.value, "lat": location.lat, "lon": location.lon,
                    "uncertainty_m": location.uncertainty_m,
                    "impact_km": GEOD.inv(cam.lon, cam.lat, location.lon, location.lat)[2] / 1000
                    if hit
                    else None,
                    "error_a_m": haversine_m(location.lat, location.lon, *reference_a),
                    "error_b_m": haversine_m(location.lat, location.lon, *reference_b),
                }
            )  # fmt: skip
    return rows


def summarise_grid(rows: list[dict]) -> dict:
    """Minimum and maximum errors of the cases of one grid, and where B sits in the circle."""

    def span(key: str) -> tuple[float | None, float | None]:
        values = [row[key] for row in rows if row[key] is not None]
        return (min(values), max(values)) if values else (None, None)

    return {
        "n_cases": len(rows),
        "error_b_m": span("error_b_m"),
        "error_a_m": span("error_a_m"),
        "impact_km": span("impact_km"),
        "b_inside_circle": sum(row["error_b_m"] <= row["uncertainty_m"] for row in rows),
        "b_within_1km": sum(row["error_b_m"] <= 1000 for row in rows),
        "methods_seen": "+".join(sorted({row["method"] for row in rows})),
    }


def write_grids(fires: list[KnownFire], cameras: dict, dem) -> None:
    """Write every case and one SUMMARY row per grid of each fire, and print the summaries."""
    out_rows = []
    print("independent test, grids around the dated calibration (errors in km):")
    for fire in fires:
        cases = evaluate_grids(fire, CameraMeta.model_validate(cameras[fire.camera_id]), dem)
        common = {
            "sequence_id": fire.sequence_id, "frame": fire.frame,
            "box_px": " ".join(f"{v:.1f}" for v in fire.box),
        }  # fmt: skip
        for row in cases:
            impact = row["impact_km"]
            out_rows.append(
                {
                    **common, "row": "case", "grid": row["grid"],
                    "heading_deg": f"{row['heading_deg']:.2f}",
                    "tilt_deg": f"{row['tilt_deg']:.2f}",
                    "bottom_shift_px": row["shift_px"], "method": row["method"],
                    "lat": f"{row['lat']:.5f}", "lon": f"{row['lon']:.5f}",
                    "uncertainty_m": f"{row['uncertainty_m']:.0f}",
                    "impact_distance_km": "" if impact is None else f"{impact:.2f}",
                    "error_a_m": f"{row['error_a_m']:.0f}", "error_b_m": f"{row['error_b_m']:.0f}",
                    "b_inside_circle": row["error_b_m"] <= row["uncertainty_m"],
                }
            )  # fmt: skip
        for grid in dict.fromkeys(row["grid"] for row in cases):
            s = summarise_grid([row for row in cases if row["grid"] == grid])
            (b_lo, b_hi), (a_lo, a_hi) = s["error_b_m"], s["error_a_m"]
            i_lo, i_hi = s["impact_km"]
            out_rows.append(
                {
                    **common, "row": "SUMMARY", "grid": grid, "n_cases": s["n_cases"],
                    "error_b_min_m": f"{b_lo:.1f}", "error_b_max_m": f"{b_hi:.1f}",
                    "error_a_min_m": f"{a_lo:.1f}", "error_a_max_m": f"{a_hi:.1f}",
                    "impact_min_km": "" if i_lo is None else f"{i_lo:.2f}",
                    "impact_max_km": "" if i_hi is None else f"{i_hi:.2f}",
                    "b_inside_count": s["b_inside_circle"], "b_within_1km_count": s["b_within_1km"],
                    "methods_seen": s["methods_seen"],
                }
            )  # fmt: skip
            impact = "no hit" if i_lo is None else f"{i_lo:.1f}-{i_hi:.1f}"
            print(
                f"{fire.frame:22s} {grid:<19s} n={s['n_cases']:>2d}  "
                f"B {b_lo / 1000:.2f}-{b_hi / 1000:.2f}  A {a_lo / 1000:.2f}-{a_hi / 1000:.2f}  "
                f"impact {impact} km  B in circle {s['b_inside_circle']}/{s['n_cases']}  "
                f"B < 1 km {s['b_within_1km']}/{s['n_cases']}  {s['methods_seen']}"
            )
    with OUT_GRIDS.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=GRID_COLUMNS)
        writer.writeheader()
        writer.writerows(out_rows)
    print(f"-> {OUT_GRIDS}")


def evaluate(fire: KnownFire, camera: CameraMeta, dem) -> dict:
    box = rescale_box(fire.box, fire.frame_size, camera)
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

    independent = [
        row
        for fire in INDEPENDENT_FIRES
        for row in evaluate_independent(
            fire, CameraMeta.model_validate(cameras[fire.camera_id]), dem
        )
    ]
    with OUT_INDEPENDENT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=INDEPENDENT_COLUMNS)
        writer.writeheader()
        writer.writerows(independent)
    print("independent test (not in the median):")
    for row in independent:
        if row["shift"] == "bottom" and row["shift_px"] == 0:
            print(
                f"{row['sequence_id']:34s} {row['frame']:22s} {row['calibration']:<10s} "
                f"{row['method']:<9s} B (headline) {row['error_b_m']:>6s} m  "
                f"A {row['error_a_m']:>6s} m  impact {row['impact_distance_km']:>5s} km  "
                f"bearing B {row['bearing_error_b_deg']:>7s} A {row['bearing_error_a_deg']:>7s}"
            )
    print(f"-> {OUT_INDEPENDENT}")
    write_grids(INDEPENDENT_FIRES, cameras, dem)


if __name__ == "__main__":
    main()
