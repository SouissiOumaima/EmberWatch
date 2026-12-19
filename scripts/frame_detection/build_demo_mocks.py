"""Rebuild the dashboard mock data (frontend/src/mocks) for the demo video scenario.

Scenario: « Whittier 2017 (détection) / Alisal 2021 (prévision) » around Santa Ynez Peak.

- Cameras: the two Santa Ynez Peak cameras of FIgLib (syp-n, syp-w), copied from cameras.json
  (they replace the invented Tunisian CAM-01 to CAM-07, which are not in the I5 file).
- Alert: the real demo pipeline on the FIgLib test sequence of the Whittier fire (syp-n):
  cached M2 detections (predict_figlib.py), the k-of-n rule chosen on val, build_alert() and
  locate() with the DEM, with the dated calibration of that sequence (member 3's
  camera_calibrations.json, as `demo_replay.py --dated-calibrations` and the worker). Only the
  status is set by hand (pending).
- Forecast: member 3's calibrated I6 forecast of the Alisal Fire (fire_25639187, 2021-10-13)
  from data/forecasts/, and its coarse grid computed by the API's own reader (block means).

Needs data/ (not in Git): the cached detections, the preprocessed FIgLib frames index, the DEM
tiles (scripts/geolocation/download_dem.py) and the forecast (i6_calibrated_santa_barbara.zip
unzipped into data/forecasts/).

    python scripts/frame_detection/build_demo_mocks.py
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MOCKS = REPO / "frontend" / "src" / "mocks"
CAMERA_FIELDS = (
    "camera_id",
    "lat",
    "lon",
    "height_m",
    "heading_deg",
    "hfov_deg",
    "vfov_deg",
    "image_width",
    "image_height",
    "tilt_deg",
)
# FIgLib test sequence of the scenario and the display state of its mock alert
SEQUENCES = {"20170708_Whittier_syp-n-mobo-c": "PENDING_CONFIRMATION"}
FORECAST_JSON = REPO / "data/forecasts/fire_25639187_2021-10-13_forecast.json"
CALIBRATIONS = REPO / "src/emberwatch/geolocation/camera_calibrations.json"
GRID_DECIMALS = 3
CAMERAS = ("syp-n-mobo-c", "syp-w-mobo-c")
# stable ids, so a rebuild does not change the mock file when nothing else changes
ID_NAMESPACE = uuid.UUID("7d0d6b0e-5a43-4f0b-9d0c-2f1c0e0a5e11")


def mock_camera(camera_id: str, entry: dict) -> dict:
    """Camera of the mock file: the I5 fields the dashboard reads, copied as they are."""
    data = {"camera_id": camera_id, **entry}
    return {field: data[field] for field in CAMERA_FIELDS if data.get(field) is not None}


def mock_alert_id(sequence_id: str) -> str:
    return str(uuid.uuid5(ID_NAMESPACE, sequence_id))


def first_alert(sequence_id: str, start_offset: int = -600) -> dict | None:
    """The first alert of the demo pipeline on `sequence_id` (I3, JSON-ready), or None."""
    sys.path.insert(0, str(REPO / "scripts" / "frame_detection"))
    import demo_replay as demo

    from backend.app.alerts.cameras import load_cameras
    from emberwatch.common.persistence import KOfNAlertRule
    from emberwatch.frame_detection.replay import (
        build_alert,
        cached_detector,
        replay,
        sequence_frames,
    )
    from emberwatch.geolocation.locate import locate
    from emberwatch.temporal_detection.data.figlib import index_sequences
    from emberwatch.temporal_detection.frame_sizes import load_frame_sizes

    selection = json.loads(Path(demo.DEFAULT_SELECTION).read_text(encoding="utf-8"))
    rule = KOfNAlertRule(k=selection["k"], n=selection["n"], threshold=selection["threshold"])
    frames = sequence_frames(index_sequences(demo.DEFAULT_ROOT), sequence_id, start_offset)
    cameras = load_cameras()
    seen: list[str] = []
    for step in replay(frames, cached_detector(demo.DEFAULT_CACHE), rule):
        seen.append(f"{sequence_id}/{Path(step.frame['path']).name}")
        if step.fired:
            camera = demo.camera_for_sequence(
                cameras, str(step.frame["camera_id"]), sequence_id, CALIBRATIONS
            )
            alert = build_alert(
                step,
                seen[-4:],
                camera,
                locate=locate,
                frame_size=load_frame_sizes().get(sequence_id),
            )
            return json.loads(alert.model_dump_json())
    return None


def mock_grid(grid: dict, decimals: int = GRID_DECIMALS) -> dict:
    """Coarse grid of the API ({bounds, probabilities}) with rounded probabilities."""
    rows = grid["probabilities"]
    return {
        "bounds": grid["bounds"],
        "probabilities": [[round(float(v), decimals) for v in row] for row in rows],
    }


def forecast_mocks(forecast_json: Path) -> tuple[list[dict], dict]:
    """The I6 record and its map grid, read as the API reads them."""
    sys.path.insert(0, str(REPO / "backend"))
    from app.forecasts.raster import coarse_grid, read_probability_geotiff

    record = json.loads(forecast_json.read_text(encoding="utf-8"))
    raster_path = forecast_json.parent.parent / record["raster"]
    grid = coarse_grid(read_probability_geotiff(raster_path))
    return [record], {record["forecast_id"]: mock_grid(grid)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=MOCKS)
    args = parser.parse_args(argv)

    i5 = json.loads((REPO / "src/emberwatch/geolocation/cameras.json").read_text(encoding="utf-8"))[
        "cameras"
    ]
    cameras = [mock_camera(camera_id, i5[camera_id]) for camera_id in CAMERAS]

    alerts = []
    for sequence_id, status in SEQUENCES.items():
        alert = first_alert(sequence_id)
        if alert is None:
            print(f"{sequence_id}: no alert, skipped", file=sys.stderr)
            continue
        alert["alert_id"] = mock_alert_id(sequence_id)
        alert["status"] = status
        alerts.append(alert)
        location = alert.get("location") or {}
        print(
            f"{sequence_id}: confidence {alert['confidence']}, "
            f"{location.get('method')} +/- {location.get('uncertainty_m')} m"
        )

    forecasts, grids = forecast_mocks(FORECAST_JSON)
    print(f"forecast {forecasts[0]['fire_event_id']} for {forecasts[0]['issued_for']}")

    for name, payload in (
        ("cameras.json", cameras),
        ("alerts.json", alerts),
        ("forecasts.json", forecasts),
        ("forecast_grids.json", grids),
    ):
        (args.out / name).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    print(f"written: {args.out / 'cameras.json'}, {args.out / 'alerts.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
