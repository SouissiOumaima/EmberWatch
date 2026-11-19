"""FIgLib frames on disk, ready for training and evaluation (work package 1.3).

The same code reads the three layouts the team uses:

    local download     <root>/<sequence id>/<timestamp>_<offset>.jpg
    Kaggle datasets    <root>/figlib_1040x1856_partN/<sequence id>/<sequence id>/<frame>.jpg
    several roots      e.g. the two Kaggle datasets, /kaggle/input/figlib-1040x1856-part1 and -part2

A folder is a sequence folder when its name parses as a sequence id and it directly holds
frames. Frames are not evenly spaced in every sequence: some frames are missing on HPWREN,
and a few cameras take one image every 30 s (or 2 min for the old iqeye cameras) instead of
every minute. `sequence_summary` reports this, and `FrameStackDataset` gives the time between
the stacked frames so that a model does not have to assume a fixed interval.

Example:
    frames = frame_table(["/kaggle/input/figlib-1040x1856-part1",
                          "/kaggle/input/figlib-1040x1856-part2"],
                         splits="contracts/figlib_splits.csv", require_all=True)
    train = FrameStackDataset(frames[frames["split"] == "train"], n_frames=2)
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.temporal_detection.data.figlib import (
    load_frame,
    load_splits,
    parse_frame_name,
    parse_sequence_name,
    tile_frame,
)

FRAME_COLUMNS = (
    "sequence_id",
    "fire_id",
    "camera_id",
    "split",
    "frame_index",
    "timestamp",
    "offset_s",
    "label",
    "path",
)


def _is_sequence_id(name: str) -> bool:
    try:
        parse_sequence_name(name)
    except ValueError:
        return False
    return True


def _frame_names(folder: Path) -> list[str]:
    with os.scandir(folder) as entries:
        return [e.name for e in entries if e.is_file() and parse_frame_name(e.name)]


def find_sequence_folders(roots: str | Path | Iterable[str | Path], max_depth: int = 4) -> dict:
    """Map each sequence id to the folder that holds its frames, searching every root.

    Folders up to `max_depth` levels below a root are searched; the search stops inside a
    sequence folder. A sequence found in two places is an error (overlapping datasets).
    """
    roots = [roots] if isinstance(roots, str | Path) else list(roots)
    found: dict[str, Path] = {}
    for root in map(Path, roots):
        if not root.is_dir():
            raise FileNotFoundError(f"FIgLib root not found: {root}")
        pending = [(root, 0)]
        while pending:
            folder, depth = pending.pop()
            if _is_sequence_id(folder.name) and _frame_names(folder):
                if folder.name in found and found[folder.name] != folder:
                    raise ValueError(
                        f"{folder.name} found twice: {found[folder.name]} and {folder}"
                    )
                found[folder.name] = folder
                continue
            if depth < max_depth:
                with os.scandir(folder) as entries:
                    subfolders = [Path(e.path) for e in entries if e.is_dir()]
                pending.extend((sub, depth + 1) for sub in subfolders)
    return dict(sorted(found.items()))


def frame_table(
    roots: str | Path | Iterable[str | Path],
    splits: str | Path | pd.DataFrame | None = None,
    require_all: bool = False,
) -> pd.DataFrame:
    """One row per frame (columns `FRAME_COLUMNS`), sorted by sequence and time.

    With `splits` (I1 file or table), only the sequences of the split are kept and the
    `split` column is filled. Sequences of the split missing on disk raise an error when
    `require_all` is true, and a warning otherwise.
    """
    folders = find_sequence_folders(roots)
    split_of: dict[str, str] | None = None
    if splits is not None:
        table = splits if isinstance(splits, pd.DataFrame) else load_splits(splits)
        split_of = dict(zip(table["sequence_id"], table["split"], strict=True))
        missing = sorted(set(split_of) - set(folders))
        if missing:
            message = f"{len(missing)} sequences of the split not found on disk: {missing[:5]}"
            if require_all:
                raise FileNotFoundError(message)
            warnings.warn(message, stacklevel=2)
        folders = {s: f for s, f in folders.items() if s in split_of}

    rows = []
    for sequence_id, folder in folders.items():
        fire_id, camera_id = parse_sequence_name(sequence_id)
        frames = sorted(
            (parse_frame_name(name), name) for name in _frame_names(folder)
        )  # sorted by timestamp
        for frame_index, ((timestamp, offset_s), name) in enumerate(frames):
            rows.append(
                (
                    sequence_id,
                    fire_id,
                    camera_id,
                    split_of[sequence_id] if split_of else "",
                    frame_index,
                    timestamp,
                    offset_s,
                    int(offset_s >= 0),
                    folder / name,
                )
            )
    return pd.DataFrame(rows, columns=list(FRAME_COLUMNS))


def sequence_summary(frames: pd.DataFrame, gap_factor: float = 1.5) -> pd.DataFrame:
    """One row per sequence: frame counts, usual interval and gaps (missing frames).

    `interval_s` is the median time between two frames; a step longer than
    `gap_factor` x interval counts as a gap.
    """
    rows = []
    for sequence_id, seq in frames.groupby("sequence_id", sort=True):
        seconds = seq["timestamp"].map(lambda t: t.timestamp()).to_numpy()
        steps = np.diff(seconds)
        interval = float(np.median(steps)) if len(steps) else float("nan")
        smoke = seq.loc[seq["label"] == 1, "offset_s"]
        rows.append(
            {
                "sequence_id": sequence_id,
                "split": seq["split"].iloc[0],
                "n_frames": len(seq),
                "n_before": int((seq["label"] == 0).sum()),
                "n_smoke": int(len(smoke)),
                "first_smoke_offset_s": int(smoke.min()) if len(smoke) else None,
                "interval_s": interval,
                "n_gaps": int((steps > gap_factor * interval).sum()) if len(steps) else 0,
                "max_step_s": float(steps.max()) if len(steps) else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def frame_stacks(frames: pd.DataFrame, n_frames: int, pad: str = "repeat") -> list[tuple[int, ...]]:
    """For every frame, the row positions (oldest first) of it and the frames before it.

    `frames` must be sorted by sequence and frame index. A stack never mixes sequences; at
    the start of a sequence the first frame is repeated (`pad="repeat"`) or the frames
    without enough history are left out (`pad="skip"`).
    """
    if n_frames < 1:
        raise ValueError("n_frames must be >= 1")
    if pad not in ("repeat", "skip"):
        raise ValueError("pad must be 'repeat' or 'skip'")
    stacks = []
    for rows in frames.groupby("sequence_id", sort=False).indices.values():
        rows = sorted(rows)
        for i in range(len(rows)):
            if pad == "skip" and i < n_frames - 1:
                continue
            stacks.append(tuple(rows[max(j, 0)] for j in range(i - n_frames + 1, i + 1)))
    return stacks


class FrameStackDataset:
    """For every frame, the stack of that frame and the `n_frames - 1` frames before it.

    Stacks follow the frames that exist, so a missing frame on HPWREN makes one step of
    the stack longer: `dt_s` gives the seconds between consecutive frames of the stack.
    At the start of a sequence the first frame is repeated (`pad="repeat"`, so that every
    frame gets a prediction, as the alert rule needs) or those frames are left out
    (`pad="skip"`); `dt_s` is 0 for a repeated frame. The label is the label of the last
    (current) frame.

    Items are dicts of numpy arrays, so the class works as a PyTorch `Dataset` as is.
    """

    def __init__(
        self,
        frames: pd.DataFrame,
        n_frames: int = 2,
        tiles: bool = True,
        tile_size: int = 224,
        overlap: int = 20,
        pad: str = "repeat",
        loader: Callable[[Path], np.ndarray] = load_frame,
    ) -> None:
        self.frames = frames.sort_values(["sequence_id", "frame_index"], ignore_index=True)
        self.n_frames, self.tiles = n_frames, tiles
        self.tile_size, self.overlap, self.loader = tile_size, overlap, loader
        self.stacks = frame_stacks(self.frames, n_frames, pad)  # rows of self.frames

    def __len__(self) -> int:
        return len(self.stacks)

    def __getitem__(self, i: int) -> dict[str, object]:
        picks = self.stacks[i]
        rows = self.frames.iloc[list(picks)]
        images = np.stack([self.loader(path) for path in rows["path"]])  # T x H x W x C
        seconds = rows["timestamp"].map(lambda t: t.timestamp()).to_numpy()
        current = rows.iloc[-1]
        item: dict[str, object] = {
            "sequence_id": current["sequence_id"],
            "frame_index": int(current["frame_index"]),
            "offset_s": int(current["offset_s"]),
            "label": int(current["label"]),
            "dt_s": np.diff(seconds).astype(np.float32),
        }
        if self.tiles:
            tiled = [tile_frame(image, self.tile_size, self.overlap)[0] for image in images]
            item["tiles"] = np.stack(tiled)  # T x N_tiles x tile x tile x C
        else:
            item["frames"] = images
        return item
