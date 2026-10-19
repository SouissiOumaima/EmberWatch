"""Sliced (SAHI) inference for small, distant smoke on high-resolution frames."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from emberwatch.common.contracts import Box


def detect_sliced(
    image: np.ndarray,
    weights: str | Path,
    slice_size: int = 640,
    overlap: float = 0.2,
    conf: float = 0.25,
) -> list[tuple[Box, float]]:
    """Run sliced detection on one frame; returns (box in original pixels, confidence) pairs."""
    raise NotImplementedError
