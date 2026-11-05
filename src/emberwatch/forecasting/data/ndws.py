"""PyTorch datasets for Next Day Wildfire Spread (NDWS)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import torch
from torch.utils.data import Dataset

from emberwatch.forecasting.data.datacube import (
    FIRE,
    NDWS_CHANNELS,
    NDWS_SPLITS,
    UNCERTAIN,
    ChannelStats,
    load_ndws_arrays,
    load_or_compute_stats,
    normalize,
)


@dataclass(frozen=True)
class _MemmapPath:
    path: str


class NdwsDataset(Dataset):
    """Samples (inputs C x h x w, target h x w, valid h x w).

    `target` is 1 for fire and 0 otherwise; `valid` is False where the label is uncertain,
    so these pixels can be left out of the loss and the metrics.
    With `crop_size`, samples are cropped at a random position (`random_crop=True`) or
    in the centre.
    """

    def __init__(
        self,
        inputs: np.ndarray,
        target: np.ndarray,
        stats: ChannelStats,
        crop_size: int | None = None,
        random_crop: bool = False,
    ) -> None:
        if len(inputs) != len(target):
            raise ValueError(f"{len(inputs)} inputs for {len(target)} targets")
        size = inputs.shape[-1]
        if crop_size is not None and not 0 < crop_size <= size:
            raise ValueError(f"crop_size must be in [1, {size}], got {crop_size}")
        self.inputs = inputs
        self.target = target
        self.stats = stats
        self.crop_size = crop_size
        self.random_crop = random_crop

    def __len__(self) -> int:
        return len(self.target)

    # DataLoader workers started with "spawn" (Windows) receive a pickled copy of the
    # dataset: pickle the memory-mapped files by path instead of copying their content.
    def __getstate__(self) -> dict[str, Any]:
        state = self.__dict__.copy()
        for key in ("inputs", "target"):
            array = state[key]
            if isinstance(array, np.memmap) and array.filename:
                state[key] = _MemmapPath(array.filename)
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        for key in ("inputs", "target"):
            if isinstance(state[key], _MemmapPath):
                state[key] = np.load(state[key].path, mmap_mode="r")
        self.__dict__.update(state)

    def _crop_origin(self, height: int, width: int) -> tuple[int, int]:
        size = self.crop_size
        if self.random_crop:
            top = int(torch.randint(0, height - size + 1, ()))
            left = int(torch.randint(0, width - size + 1, ()))
            return top, left
        return (height - size) // 2, (width - size) // 2

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        x = normalize(self.inputs[index], self.stats)
        y = np.asarray(self.target[index])
        if self.crop_size is not None:
            top, left = self._crop_origin(*y.shape)
            window = (slice(top, top + self.crop_size), slice(left, left + self.crop_size))
            x = x[(slice(None), *window)]
            y = y[window]
        return (
            torch.from_numpy(np.ascontiguousarray(x)),
            torch.from_numpy((y == FIRE).astype(np.float32)),
            torch.from_numpy(y != UNCERTAIN),
        )


def load_ndws(
    config: Mapping[str, Any],
    splits: Sequence[str] = NDWS_SPLITS,
    stats: ChannelStats | None = None,
) -> dict[str, NdwsDataset]:
    """Build the NDWS datasets described by `config["data"]["ndws"]`.

    Statistics come from the training split only (computed once, then read from
    `stats_file`), unless given (e.g. those stored in a model checkpoint). The training
    set uses random crops of `crop_size`; evaluation and test sets keep the full tiles.
    """
    cfg = config["data"]["ndws"]
    channels = list(cfg.get("channels", NDWS_CHANNELS))

    def arrays(split: str) -> tuple[np.ndarray, np.ndarray]:
        return load_ndws_arrays(cfg["raw_dir"], cfg["cache_dir"], split, channels)

    if stats is None:
        stats = load_or_compute_stats(arrays("train")[0], cfg)
    elif stats.channels != channels:
        raise ValueError(f"statistics for channels {stats.channels}, config uses {channels}")
    datasets = {}
    for split in splits:
        inputs, target = arrays(split)
        is_train = split == "train"
        datasets[split] = NdwsDataset(
            inputs,
            target,
            stats,
            crop_size=cfg.get("crop_size") if is_train else None,
            random_crop=is_train,
        )
    return datasets
