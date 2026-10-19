"""FIgLib sequence index, splits and frame-stack dataset."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

SPLIT_COLUMNS = ("sequence_id", "fire_id", "camera_id", "split")


@dataclass(frozen=True)
class FrameRecord:
    """One frame of a FIgLib sequence."""

    sequence_id: str
    path: Path
    timestamp: datetime
    offset_s: int  # seconds relative to ignition (negative before)

    @property
    def is_smoke(self) -> bool:
        return self.offset_s > 0


def index_sequences(root: str | Path) -> pd.DataFrame:
    """Scan a FIgLib download and return one row per frame with its ignition offset."""
    raise NotImplementedError


def make_splits(
    index: pd.DataFrame, val_frac: float = 0.15, test_frac: float = 0.15, seed: int = 0
) -> pd.DataFrame:
    """Split sequences by fire event (I1 format: sequence_id, fire_id, camera_id, split)."""
    raise NotImplementedError


def load_splits(path: str | Path) -> pd.DataFrame:
    """Read an I1 splits file and check its columns."""
    df = pd.read_csv(path)
    missing = set(SPLIT_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"missing columns in {path}: {sorted(missing)}")
    return df


def tile_frame(
    frame: np.ndarray, tile_size: int = 224, overlap: int = 20
) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """Cut a H x W x C frame into overlapping tiles; returns tiles and their top-left corners."""
    raise NotImplementedError


class FrameStackDataset:
    """Rolling stacks of the last N frames of each sequence, tiled, with labels."""

    def __init__(self, index: pd.DataFrame, n_frames: int = 3, tile_size: int = 224) -> None:
        self.index = index
        self.n_frames = n_frames
        self.tile_size = tile_size

    def __len__(self) -> int:
        raise NotImplementedError

    def __getitem__(self, i: int) -> tuple[np.ndarray, np.ndarray, int]:
        """Return (tiles T x N x C x H x W, tile labels, image label)."""
        raise NotImplementedError
