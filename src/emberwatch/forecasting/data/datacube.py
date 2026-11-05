"""Datacube loading and normalisation (C x H x W samples), numpy only.

NDWS TFRecords are converted once into numpy arrays in the cache folder
(`<split>_inputs.npy`: N x C x 64 x 64 float32, `<split>_target.npy`: N x 64 x 64 int8)
and read back with memory mapping. The PyTorch datasets are in `ndws.py`.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from emberwatch.forecasting.data.tfrecord import count_records, iter_records, parse_example

NDWS_SPLITS = ("train", "eval", "test")
NDWS_TARGET = "FireMask"
NDWS_TILE_SIZE = 64
FIRE, NO_FIRE, UNCERTAIN = 1, 0, -1
# Same channel order as the reference implementation of the NDWS paper.
NDWS_CHANNELS = (
    "elevation", "pdsi", "NDVI", "pr", "sph", "th",
    "tmmn", "tmmx", "vs", "erc", "population", "PrevFireMask",
)  # fmt: skip


@dataclass
class ChannelStats:
    """Per-channel normalisation statistics, computed on the training split only.

    Continuous channels: values outside [valid_min, valid_max] or non-finite are missing,
    the others are clipped to [clip_min, clip_max] and standardised with mean and std.
    Categorical channels are kept as they are.
    """

    channels: list[str]
    categorical: list[str]
    valid_min: list[float | None]
    valid_max: list[float | None]
    clip_min: list[float | None]
    clip_max: list[float | None]
    mean: list[float]
    std: list[float]
    missing_fraction: list[float]
    clip_percentiles: list[float] = field(default_factory=lambda: [0.1, 99.9])
    n_samples: int = 0

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> ChannelStats:
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


def _column(values: Sequence[float | None], default: float) -> np.ndarray:
    """Per-channel values as a C x 1 x 1 array, `None` replaced by `default`."""
    column = [default if v is None else v for v in values]
    return np.asarray(column, dtype=np.float32)[:, None, None]


def ndws_files(raw_dir: str | Path, split: str) -> list[Path]:
    files = sorted(Path(raw_dir).glob(f"next_day_wildfire_spread_{split}_*.tfrecord"))
    if not files:
        raise FileNotFoundError(
            f"no NDWS {split} files in {raw_dir}; run scripts/forecasting/download_ndws.py"
        )
    return files


def _cache_paths(cache_dir: Path, split: str) -> tuple[Path, Path, Path]:
    return (
        cache_dir / f"{split}_inputs.npy",
        cache_dir / f"{split}_target.npy",
        cache_dir / f"{split}_channels.json",
    )


def convert_ndws_split(
    raw_dir: str | Path, cache_dir: str | Path, split: str, channels: Sequence[str] = NDWS_CHANNELS
) -> None:
    """Convert the TFRecords of one split into numpy arrays, unless already done."""
    cache_dir = Path(cache_dir)
    inputs_path, target_path, channels_path = _cache_paths(cache_dir, split)
    if inputs_path.is_file() and target_path.is_file() and channels_path.is_file():
        if json.loads(channels_path.read_text(encoding="utf-8")) == list(channels):
            return

    files = ndws_files(raw_dir, split)
    n = sum(count_records(f) for f in files)
    shape = (NDWS_TILE_SIZE, NDWS_TILE_SIZE)
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp_inputs = inputs_path.with_suffix(".tmp.npy")
    tmp_target = target_path.with_suffix(".tmp.npy")
    inputs = np.lib.format.open_memmap(
        tmp_inputs, mode="w+", dtype=np.float32, shape=(n, len(channels), *shape)
    )
    target = np.lib.format.open_memmap(tmp_target, mode="w+", dtype=np.int8, shape=(n, *shape))
    i = 0
    for path in files:
        for record in iter_records(path):
            example = parse_example(record)
            missing = [k for k in (*channels, NDWS_TARGET) if k not in example]
            if missing:
                raise KeyError(f"{path.name}, record {i}: missing features {missing}")
            for c, name in enumerate(channels):
                inputs[i, c] = example[name].reshape(shape)
            target[i] = example[NDWS_TARGET].reshape(shape)
            i += 1
    inputs.flush()
    target.flush()
    # The memory maps must be closed before the files can be renamed on Windows.
    del inputs, target
    os.replace(tmp_inputs, inputs_path)
    os.replace(tmp_target, target_path)
    channels_path.write_text(json.dumps(list(channels)), encoding="utf-8")


def load_ndws_arrays(
    raw_dir: str | Path, cache_dir: str | Path, split: str, channels: Sequence[str] = NDWS_CHANNELS
) -> tuple[np.ndarray, np.ndarray]:
    """Raw (not normalised) inputs N x C x H x W and targets N x H x W, memory-mapped."""
    convert_ndws_split(raw_dir, cache_dir, split, channels)
    inputs_path, target_path, _ = _cache_paths(Path(cache_dir), split)
    return np.load(inputs_path, mmap_mode="r"), np.load(target_path, mmap_mode="r")


def _valid_range(name: str, valid_ranges: Mapping[str, Sequence[float | None]]):
    low, high = valid_ranges.get(name, (None, None))
    return low, high


def _missing(values: np.ndarray, low: float | None, high: float | None) -> np.ndarray:
    missing = ~np.isfinite(values)
    if low is not None:
        missing |= values < low
    if high is not None:
        missing |= values > high
    return missing


def compute_channel_stats(
    inputs: np.ndarray,
    channels: Sequence[str],
    categorical: Sequence[str] = ("PrevFireMask",),
    valid_ranges: Mapping[str, Sequence[float | None]] | None = None,
    clip_percentiles: Sequence[float] = (0.1, 99.9),
    max_samples: int | None = 2000,
    seed: int = 0,
    chunk_size: int = 256,
) -> ChannelStats:
    """Statistics of the training inputs (N x C x H x W).

    Clip bounds are percentiles of the valid values of a random subset of `max_samples`
    samples; mean, std and the missing fraction use every sample, after clipping.
    """
    valid_ranges = valid_ranges or {}
    n, n_channels = inputs.shape[:2]
    rng = np.random.default_rng(seed)
    subset = np.arange(n)
    if max_samples is not None and n > max_samples:
        subset = np.sort(rng.choice(n, size=max_samples, replace=False))

    lows, highs, clip_min, clip_max = [], [], [], []
    for c, name in enumerate(channels):
        low, high = (None, None) if name in categorical else _valid_range(name, valid_ranges)
        lows.append(low)
        highs.append(high)
        if name in categorical:
            clip_min.append(None)
            clip_max.append(None)
            continue
        values = np.asarray(inputs[subset, c], dtype=np.float32).ravel()
        values = values[~_missing(values, low, high)]
        if values.size == 0:
            raise ValueError(f"channel {name}: no valid values in the sampled training data")
        p_low, p_high = np.percentile(values, clip_percentiles)
        clip_min.append(float(p_low))
        clip_max.append(float(p_high))

    total = np.zeros(n_channels)
    total_sq = np.zeros(n_channels)
    count = np.zeros(n_channels)
    missing = np.zeros(n_channels)
    for start in range(0, n, chunk_size):
        block = np.asarray(inputs[start : start + chunk_size], dtype=np.float64)
        for c, name in enumerate(channels):
            if name in categorical:
                continue
            values = block[:, c]
            is_missing = _missing(values, lows[c], highs[c])
            values = np.clip(values[~is_missing], clip_min[c], clip_max[c])
            total[c] += values.sum()
            total_sq[c] += np.square(values).sum()
            count[c] += values.size
            missing[c] += is_missing.sum()

    pixels_per_channel = n * inputs.shape[2] * inputs.shape[3]
    means, stds = [], []
    for c, name in enumerate(channels):
        if name in categorical or count[c] == 0:
            means.append(0.0)
            stds.append(1.0)
            continue
        mean = total[c] / count[c]
        variance = max(total_sq[c] / count[c] - mean**2, 0.0)
        means.append(float(mean))
        stds.append(float(np.sqrt(variance)) or 1.0)

    return ChannelStats(
        channels=list(channels),
        categorical=[c for c in channels if c in categorical],
        valid_min=lows,
        valid_max=highs,
        clip_min=clip_min,
        clip_max=clip_max,
        mean=means,
        std=stds,
        missing_fraction=[float(m / pixels_per_channel) for m in missing],
        clip_percentiles=[float(p) for p in clip_percentiles],
        n_samples=int(n),
    )


def normalize(x: np.ndarray, stats: ChannelStats) -> np.ndarray:
    """Normalise inputs (... x C x H x W): clip, standardise, missing values set to 0.

    0 is the channel mean after standardisation. Categorical channels keep their values;
    only their non-finite values are set to 0.
    """
    x = np.asarray(x, dtype=np.float32)
    if x.shape[-3] != len(stats.channels):
        raise ValueError(f"expected {len(stats.channels)} channels, got shape {x.shape}")
    continuous = np.array([c not in stats.categorical for c in stats.channels])[:, None, None]
    low = _column(stats.valid_min, -np.inf)
    high = _column(stats.valid_max, np.inf)
    missing = ~np.isfinite(x) | (continuous & ((x < low) | (x > high)))
    clipped = np.clip(x, _column(stats.clip_min, -np.inf), _column(stats.clip_max, np.inf))
    scaled = (clipped - _column(stats.mean, 0.0)) / _column(stats.std, 1.0)
    out = np.where(continuous, scaled, x)
    out[missing] = 0.0
    return out.astype(np.float32, copy=False)


def _settings_mismatch(stats: ChannelStats, channels: list[str], kwargs: Mapping[str, Any]) -> str:
    """Name of the first setting that differs between a stats file and the config, or ''."""
    if stats.channels != channels:
        return "channels"
    if stats.categorical != [c for c in channels if c in kwargs["categorical"]]:
        return "categorical_channels"
    if stats.clip_percentiles != [float(p) for p in kwargs["clip_percentiles"]]:
        return "clip_percentiles"
    for c, name in enumerate(channels):
        if name in stats.categorical:
            continue
        low, high = _valid_range(name, kwargs["valid_ranges"])
        if (stats.valid_min[c], stats.valid_max[c]) != (low, high):
            return f"valid_ranges.{name}"
    return ""


def load_or_compute_stats(train_inputs: np.ndarray, ndws_config: Mapping[str, Any]) -> ChannelStats:
    """Read the statistics file, or compute it on the training inputs and save it.

    A file computed with other settings is rejected rather than silently reused, since
    trained models depend on it.
    """
    path = Path(ndws_config["stats_file"])
    channels = list(ndws_config.get("channels", NDWS_CHANNELS))
    kwargs = {
        "categorical": ndws_config.get("categorical_channels", ["PrevFireMask"]),
        "valid_ranges": ndws_config.get("valid_ranges", {}),
        "clip_percentiles": ndws_config.get("clip_percentiles", [0.1, 99.9]),
    }
    if path.is_file():
        stats = ChannelStats.load(path)
        mismatch = _settings_mismatch(stats, channels, kwargs)
        if mismatch:
            raise ValueError(f"{path} was computed with other {mismatch}; delete it to recompute")
        return stats
    stats = compute_channel_stats(
        train_inputs,
        channels,
        max_samples=ndws_config.get("stats_max_samples", 2000),
        seed=ndws_config.get("seed", 0),
        **kwargs,
    )
    stats.save(path)
    return stats


def crop_border(a: np.ndarray, border: int) -> np.ndarray:
    """Remove `border` pixels on each side of the last two axes."""
    if border == 0:
        return a
    return a[..., border:-border, border:-border]


def load_wildfirespreadts(
    root: str | Path, years: list[int], input_days: int = 5
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Load WildfireSpreadTS windows: inputs N x T x C x H x W, targets N x H x W, channel names."""
    raise NotImplementedError
