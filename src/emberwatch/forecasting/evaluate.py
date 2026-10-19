"""Pixel-level evaluation of spread forecasts (AP, F1 on fire pixels)."""

from __future__ import annotations

import numpy as np


def spread_metrics(
    prob: np.ndarray, target: np.ndarray, threshold: float = 0.5
) -> dict[str, float]:
    """Average precision, precision, recall and F1 on valid pixels (target >= 0)."""
    raise NotImplementedError
