"""Sequence-level evaluation: F1, time-to-detection, false alarms per camera-day."""

from __future__ import annotations

import pandas as pd


def time_to_detection(alert_offsets_s: pd.Series) -> pd.Series:
    """Minutes from ignition to first alert per positive sequence (NaN if missed)."""
    raise NotImplementedError


def sequence_metrics(predictions: pd.DataFrame) -> dict[str, float]:
    """Precision, recall, F1 and mean time-to-detection from per-frame predictions (I4 format)."""
    raise NotImplementedError


def false_alarms_per_camera_day(predictions: pd.DataFrame) -> float:
    """Alerts raised on negative frames, normalised by camera-days observed."""
    raise NotImplementedError
