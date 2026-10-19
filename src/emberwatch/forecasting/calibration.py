"""Probability calibration and reliability metrics."""

from __future__ import annotations

import numpy as np


def expected_calibration_error(prob: np.ndarray, target: np.ndarray, n_bins: int = 15) -> float:
    """Expected calibration error over fire / no-fire pixels."""
    raise NotImplementedError


def fit_temperature(logits: np.ndarray, target: np.ndarray) -> float:
    """Temperature scaling fitted on validation pixels."""
    raise NotImplementedError
