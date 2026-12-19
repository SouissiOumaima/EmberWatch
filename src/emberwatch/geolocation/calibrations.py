"""Dated per-sequence camera calibrations (companion of cameras.json, interface I5).

`cameras.json` holds one heading and tilt per camera, taken from the current HPWREN calibration.
A camera can have been aimed differently on the date of a recorded sequence, so
`camera_calibrations.json` lists calibrations fitted on a given sequence. This module only reads
that file; `locate()` does not use it, callers choose to apply a calibration.
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from emberwatch.common.contracts import CameraMeta

CALIBRATIONS_JSON = Path(__file__).with_name("camera_calibrations.json")


@lru_cache(maxsize=4)
def load_calibrations(path: Path = CALIBRATIONS_JSON) -> tuple[dict[str, Any], ...]:
    """All entries of the calibration file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return tuple(data["calibrations"])


def find_calibration(
    camera_id: str,
    sequence_id: str | None = None,
    day: date | None = None,
    path: Path = CALIBRATIONS_JSON,
) -> dict[str, Any] | None:
    """Entry of `camera_id` for a sequence id, else for a day inside `valid_from`..`valid_to`."""
    for entry in load_calibrations(path):
        if entry["camera_id"] != camera_id:
            continue
        if sequence_id is not None and entry.get("sequence_id") == sequence_id:
            return entry
        if day is not None and (
            date.fromisoformat(entry["valid_from"]) <= day <= date.fromisoformat(entry["valid_to"])
        ):
            return entry
    return None


def calibrated_camera(
    camera: CameraMeta,
    sequence_id: str | None = None,
    day: date | None = None,
    path: Path = CALIBRATIONS_JSON,
) -> CameraMeta:
    """Copy of `camera` with the heading and tilt of its dated calibration.

    Only `heading_deg` and `tilt_deg` are replaced, because `locate()` is a pinhole model. The
    lens model, roll and principal point of the entry are not applied: for a fisheye-like lens
    the pinhole mapping stays approximate away from the image centre. Returns `camera`
    unchanged when no entry matches.
    """
    entry = find_calibration(camera.camera_id, sequence_id, day, path)
    if entry is None:
        return camera
    return camera.model_copy(
        update={"heading_deg": entry["heading_deg"] % 360, "tilt_deg": entry["tilt_deg"]}
    )
