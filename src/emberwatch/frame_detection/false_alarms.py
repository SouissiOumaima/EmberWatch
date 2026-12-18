"""False-alarm taxonomy and hard-negative mining (M4).

`FalseAlarmCategory` is the single Python source of the M4 taxonomy: the gallery
(`error_gallery.M4_CATEGORIES`) is built from it, and a test checks that the frontend list
(`frontend/src/constants/dismissReasons.js`) holds the same codes. The contract
(`contracts/openapi.yaml`, `Decision.reason_code`) and the backend (`ReasonCode`) use the same
codes (checked by tests/test_alert_decision_reason.py). The hard-negative mining itself is in
`hard_negative_mining.py`.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import pandas as pd


class FalseAlarmCategory(StrEnum):
    CLOUD = "cloud"
    FOG_LOW_CLOUD = "fog_low_cloud"
    HAZE = "haze"
    DUST = "dust"
    SUN_GLARE = "sun_glare"
    LENS_OBSTRUCTION = "lens_obstruction"
    INDUSTRIAL_AGRICULTURAL_SMOKE = "industrial_agricultural_smoke"
    VEHICLE_DUST = "vehicle_dust"
    OTHER = "other"


def mine_hard_negatives(predictions: pd.DataFrame, out_dir: str | Path, conf: float = 0.3) -> int:
    """Save crops of confident detections on negative frames; returns the number written.

    Superseded by `hard_negative_mining.select_tiles` and scripts/frame_detection/
    mine_hard_negatives.py (FIgLib train, before ignition, human review of every tile).
    """
    raise NotImplementedError


def operating_point_curve(predictions: pd.DataFrame) -> pd.DataFrame:
    """False alarms per camera-day vs. time-to-detection for a range of thresholds."""
    raise NotImplementedError
