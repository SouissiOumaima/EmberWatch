"""FIgLib sequence index, splits and frame-stack dataset.

Layout of a FIgLib download (one folder per sequence):

    <root>/<YYYYMMDD>_<fire name>_<camera>/<unix timestamp>_<offset>.jpg
    e.g. 20160604_FIRE_rm-n-mobo-c/1465065308_-02400.jpg

The offset is in seconds relative to the first frame where smoke is visible:
negative before, zero on that frame, positive after. A frame is labelled smoke
when its offset is >= 0.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

SPLIT_COLUMNS = ("sequence_id", "fire_id", "camera_id", "split")
INDEX_COLUMNS = (
    "sequence_id",
    "fire_id",
    "camera_id",
    "path",
    "timestamp",
    "offset_s",
    "label",
)
SPLITS = ("train", "val", "test")

_FRAME_NAME = re.compile(r"^(?P<ts>\d+)_(?P<offset>[+-]?\d+)\.jpe?g$", re.IGNORECASE)


@dataclass(frozen=True)
class FrameRecord:
    """One frame of a FIgLib sequence."""

    sequence_id: str
    path: Path
    timestamp: datetime
    offset_s: int  # seconds relative to the first frame with visible smoke

    @property
    def is_smoke(self) -> bool:
        return self.offset_s >= 0


def parse_sequence_name(name: str) -> tuple[str, str]:
    """Split a sequence folder name into (fire_id, camera_id).

    "20160604_FIRE_rm-n-mobo-c" -> ("20160604_FIRE", "rm-n-mobo-c")
    """
    parts = name.split("_", 2)
    if len(parts) != 3 or not (parts[0].isdigit() and len(parts[0]) == 8):
        raise ValueError(f"not a FIgLib sequence folder name: {name!r}")
    date, fire, camera = parts
    return f"{date}_{fire}", camera


def parse_frame_name(name: str) -> tuple[datetime, int] | None:
    """Return (UTC timestamp, offset in seconds) for a frame file name, None otherwise."""
    match = _FRAME_NAME.match(name)
    if match is None:
        return None
    timestamp = datetime.fromtimestamp(int(match["ts"]), tz=UTC)
    return timestamp, int(match["offset"])


def index_sequences(root: str | Path, exclude: set[str] | None = None) -> pd.DataFrame:
    """Scan a FIgLib download and return one row per frame with its ignition offset.

    Folders that are not sequences and files that are not frames (videos, label files)
    are skipped. `exclude` lists sequence ids to leave out (night, black-and-white...).
    """
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"FIgLib root not found: {root}")
    exclude = exclude or set()

    rows = []
    for seq_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if seq_dir.name in exclude:
            continue
        try:
            fire_id, camera_id = parse_sequence_name(seq_dir.name)
        except ValueError:
            continue
        for frame_path in seq_dir.iterdir():
            parsed = parse_frame_name(frame_path.name)
            if parsed is None:
                continue
            timestamp, offset_s = parsed
            rows.append(
                {
                    "sequence_id": seq_dir.name,
                    "fire_id": fire_id,
                    "camera_id": camera_id,
                    "path": frame_path,
                    "timestamp": timestamp,
                    "offset_s": offset_s,
                    "label": int(offset_s >= 0),
                }
            )

    index = pd.DataFrame(rows, columns=list(INDEX_COLUMNS))
    return index.sort_values(["sequence_id", "timestamp"], ignore_index=True)


def make_splits(
    index: pd.DataFrame, val_frac: float = 0.15, test_frac: float = 0.15, seed: int = 0
) -> pd.DataFrame:
    """Split sequences by fire event (I1 format: sequence_id, fire_id, camera_id, split).

    All sequences of a fire (one per camera) go to the same split, so no fire is seen
    both in training and in evaluation.
    """
    if not (0 <= val_frac < 1 and 0 <= test_frac < 1 and val_frac + test_frac < 1):
        raise ValueError("val_frac and test_frac must be in [0, 1) and sum to less than 1")

    sequences = (
        index[["sequence_id", "fire_id", "camera_id"]]
        .drop_duplicates()
        .sort_values("sequence_id", ignore_index=True)
    )
    fires = np.array(sorted(sequences["fire_id"].unique()))
    rng = np.random.default_rng(seed)
    rng.shuffle(fires)

    n_test = round(len(fires) * test_frac)
    n_val = round(len(fires) * val_frac)
    split_of_fire = {fire: "test" for fire in fires[:n_test]}
    split_of_fire |= {fire: "val" for fire in fires[n_test : n_test + n_val]}
    split_of_fire |= {fire: "train" for fire in fires[n_test + n_val :]}

    sequences["split"] = sequences["fire_id"].map(split_of_fire)
    return sequences[list(SPLIT_COLUMNS)]


def leakage_report(splits: pd.DataFrame) -> dict[str, object]:
    """Check that no fire appears in two splits; return counts per split.

    The report is the "rapport de non-fuite" required by the specification (M1).
    """
    splits_per_fire = splits.groupby("fire_id")["split"].nunique()
    leaking = sorted(splits_per_fire[splits_per_fire > 1].index)
    return {
        "ok": not leaking,
        "leaking_fires": leaking,
        "fires": splits.groupby("split")["fire_id"].nunique().to_dict(),
        "sequences": splits["split"].value_counts().to_dict(),
        "cameras": splits.groupby("split")["camera_id"].nunique().to_dict(),
    }


def load_splits(path: str | Path) -> pd.DataFrame:
    """Read an I1 splits file and check its columns."""
    df = pd.read_csv(path)
    missing = set(SPLIT_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"missing columns in {path}: {sorted(missing)}")
    return df


def _tile_starts(length: int, tile_size: int, stride: int) -> list[int]:
    starts = list(range(0, length - tile_size + 1, stride))
    if starts[-1] + tile_size < length:
        starts.append(length - tile_size)  # last tile flush with the border
    return starts


def tile_frame(
    frame: np.ndarray, tile_size: int = 224, overlap: int = 20
) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """Cut a H x W x C frame into overlapping tiles; returns tiles and their top-left corners.

    Tiles cover the whole frame. With the SmokeyNet settings (1040 x 1856 after resize and
    crop, 224 px tiles, 20 px overlap) this gives 5 x 9 = 45 tiles.
    """
    if frame.ndim != 3:
        raise ValueError(f"expected a H x W x C frame, got shape {frame.shape}")
    if not 0 <= overlap < tile_size:
        raise ValueError("overlap must be in [0, tile_size)")
    height, width = frame.shape[:2]
    if height < tile_size or width < tile_size:
        raise ValueError(f"frame {height}x{width} is smaller than one tile ({tile_size})")

    stride = tile_size - overlap
    corners = [
        (y, x)
        for y in _tile_starts(height, tile_size, stride)
        for x in _tile_starts(width, tile_size, stride)
    ]
    tiles = np.stack([frame[y : y + tile_size, x : x + tile_size] for y, x in corners])
    return tiles, corners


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
