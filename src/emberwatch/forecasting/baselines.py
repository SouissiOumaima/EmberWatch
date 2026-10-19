"""Reference baselines for next-day spread."""

from __future__ import annotations

import numpy as np


def persistence_forecast(fire_mask: np.ndarray) -> np.ndarray:
    """Tomorrow = today: next-day probability equals the latest fire mask.

    Accepts H x W (single day) or T x H x W (time series, last day is used).
    Missing values (NaN or negative labels) are treated as no fire.
    """
    mask = np.asarray(fire_mask)
    if mask.ndim == 3:
        mask = mask[-1]
    if mask.ndim != 2:
        raise ValueError(f"expected H x W or T x H x W, got shape {fire_mask.shape}")
    prob = np.nan_to_num(mask.astype(np.float32), nan=0.0)
    return (prob > 0).astype(np.float32)


def fit_logistic_regression(x: np.ndarray, y: np.ndarray):
    """Per-pixel logistic regression on flattened channels (second baseline)."""
    raise NotImplementedError
