"""Read the cached tile embeddings of FIgLib frames (work package 1.3, input of M3).

A cache folder, written by `emberwatch.temporal_detection.embed_cache`, holds:

    frames.csv        one row per frame: row, sequence_id, fire_id, camera_id, split,
                      frame_index, timestamp, offset_s, label
    embeddings.npy    float16, frames x tiles x D: the tile embeddings of the encoder
    tile_logits.npy   float16, frames x tiles: the tile scores of the single-frame baseline
    meta.json         encoder, checkpoint, tile grid and a sanity check

Row `row` of `frames.csv` is row `row` of both arrays. The arrays are memory-mapped, so a
dataset only reads the frames it serves, and they are opened lazily in each DataLoader
worker (a memory map is not sent between processes).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from emberwatch.temporal_detection.data.sequences import frame_stacks


class EmbeddingCache:
    """Frame table and memory-mapped arrays of one cache folder."""

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)
        self.meta = json.loads((self.folder / "meta.json").read_text(encoding="utf-8"))
        frames = pd.read_csv(self.folder / "frames.csv")
        frames["timestamp"] = pd.to_datetime(frames["timestamp"], utc=True, format="ISO8601")
        frames["split"] = frames["split"].fillna("")
        self.frames = frames
        self._embeddings: np.ndarray | None = None
        self._tile_logits: np.ndarray | None = None

    @property
    def embeddings(self) -> np.ndarray:
        if self._embeddings is None:
            self._embeddings = np.load(self.folder / "embeddings.npy", mmap_mode="r")
        return self._embeddings

    @property
    def tile_logits(self) -> np.ndarray:
        if self._tile_logits is None:
            self._tile_logits = np.load(self.folder / "tile_logits.npy", mmap_mode="r")
        return self._tile_logits

    def __getstate__(self) -> dict:
        state = self.__dict__.copy()
        state["_embeddings"] = state["_tile_logits"] = None  # reopened in the worker
        return state


class EmbeddingStackDataset:
    """For every frame of `split`, the embeddings of it and the `n_frames - 1` frames before.

    Same stacking as `FrameStackDataset` (no mixing of sequences, first frame repeated or
    skipped at the start, `dt_s` in seconds between stacked frames), on cached embeddings
    instead of images. Items: `embeddings` (T x tiles x D, float32), `dt_s`, `label`,
    `offset_s`, `sequence_id`, `frame_index`, `row`. Sequences in `exclude` are left out.
    """

    def __init__(
        self,
        cache: EmbeddingCache | str | Path,
        split: str | None = None,
        n_frames: int = 3,
        pad: str = "repeat",
        exclude: set[str] | None = None,
    ) -> None:
        self.cache = cache if isinstance(cache, EmbeddingCache) else EmbeddingCache(cache)
        frames = self.cache.frames
        if split is not None:
            frames = frames[frames["split"] == split]
        if exclude:
            frames = frames[~frames["sequence_id"].isin(exclude)]
        self.frames = frames.sort_values(["sequence_id", "frame_index"], ignore_index=True)
        self.n_frames = n_frames
        self.stacks = frame_stacks(self.frames, n_frames, pad)
        # plain arrays: reading them per item is much faster than pandas rows
        self._rows = self.frames["row"].to_numpy()
        epoch = pd.Timestamp(0, tz="UTC")
        self._seconds = (self.frames["timestamp"] - epoch).dt.total_seconds().to_numpy()

    def __len__(self) -> int:
        return len(self.stacks)

    def labels(self) -> np.ndarray:
        """Label of the current frame of every item, in order."""
        return self.frames["label"].to_numpy()[[picks[-1] for picks in self.stacks]]

    def __getitem__(self, i: int) -> dict[str, object]:
        picks = list(self.stacks[i])
        current = self.frames.iloc[picks[-1]]
        return {
            "embeddings": np.asarray(self.cache.embeddings[self._rows[picks]], np.float32),
            "dt_s": np.diff(self._seconds[picks]).astype(np.float32),
            "label": int(current["label"]),
            "offset_s": int(current["offset_s"]),
            "sequence_id": current["sequence_id"],
            "frame_index": int(current["frame_index"]),
            "row": int(current["row"]),
        }
