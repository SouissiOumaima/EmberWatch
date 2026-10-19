"""False-alarm taxonomy and hard-negative mining (M4)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import pandas as pd


class FalseAlarmCategory(StrEnum):
    CLOUD = "cloud"
    FOG_LOW_CLOUD = "fog_low_cloud"
    HAZE = "haze"
    DUST = "dust"
    GLARE = "glare"
    LENS = "lens"
    INDUSTRIAL_SMOKE = "industrial_smoke"
    VEHICLE_DUST = "vehicle_dust"
    OTHER = "other"


def mine_hard_negatives(
    predictions: pd.DataFrame, out_dir: str | Path, conf: float = 0.3
) -> int:
    """Save crops of confident detections on negative frames; returns the number written."""
    raise NotImplementedError


def operating_point_curve(predictions: pd.DataFrame) -> pd.DataFrame:
    """False alarms per camera-day vs. time-to-detection for a range of thresholds."""
    raise NotImplementedError
