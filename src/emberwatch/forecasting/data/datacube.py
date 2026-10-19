"""Datacube loading and normalisation (T x C x H x W tensors)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

FIRE_MASK_CHANNEL = "previous_fire_mask"


def load_ndws(root: str | Path, split: str) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Load NDWS samples: inputs N x C x H x W, targets N x H x W, channel names."""
    raise NotImplementedError


def load_wildfirespreadts(
    root: str | Path, years: list[int], input_days: int = 5
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Load WildfireSpreadTS windows: inputs N x T x C x H x W, targets N x H x W, channel names."""
    raise NotImplementedError


def compute_channel_stats(x: np.ndarray, channel_axis: int = -3) -> tuple[np.ndarray, np.ndarray]:
    """Per-channel mean and std ignoring NaNs."""
    raise NotImplementedError


def normalize(x: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    """Standardise channels and replace missing values by 0."""
    raise NotImplementedError
