"""Datacube loading and normalisation (C x H x W samples), numpy only.

NDWS TFRecords are converted once into numpy arrays in the cache folder
(`<split>_inputs.npy`: N x C x 64 x 64 float32, `<split>_target.npy`: N x 64 x 64 int8)
and read back with memory mapping. The PyTorch datasets are in `ndws.py`.

WildfireSpreadTS fires are HDF5 files (days x 23 x H x W float16) of different sizes, read
lazily: see `load_wildfirespreadts`. Channels are always selected by index, because the
`channels` attribute of a file only holds the names of the first day of that fire.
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

# WildfireSpreadTS bands, by index in the HDF5 files.
WSTS_CHANNELS = (
    "M11", "I2", "I1", "NDVI", "EVI2", "total_precipitation", "wind_speed", "wind_direction",
    "minimum_temperature", "maximum_temperature", "energy_release_component",
    "specific_humidity", "slope", "aspect", "elevation", "pdsi", "land_cover",
    "forecast_precipitation", "forecast_wind_speed", "forecast_wind_direction",
    "forecast_temperature", "forecast_specific_humidity", "active_fire",
)  # fmt: skip
WSTS_REFLECTANCE = (0, 1, 2)
WSTS_FILL_VALUE = -100.0  # missing reflectance, other negative values are real measurements
WSTS_VEGETATION_INDICES = (3, 4)  # NDVI and EVI2 come from one product, missing together
WSTS_NDVI, WSTS_LAND_COVER, WSTS_FORECAST_PRECIPITATION, WSTS_ACTIVE_FIRE = 3, 16, 17, 22
WSTS_N_LAND_COVER = 17  # classes 1 to 17
# Degrees. Aspect and observed wind span 0-360, forecast wind -90 to 90: each angle gets its
# own sin / cos pair, so the two wind conventions are never mixed.
WSTS_CIRCULAR = (7, 13, 19)
WSTS_GROUPS = {
    "vegetation": (0, 1, 2, 3, 4),
    "land_cover": (16,),
    "topography": (12, 13, 14),
    "weather": (5, 6, 7, 8, 9, 11),
    "erc_drought": (10, 15),
    "forecast": (17, 18, 19, 20, 21),
}
# Same sets as the WildfireSpreadTS paper; the fire mask is always added.
WSTS_FEATURE_SETS = {
    "vegetation": ("vegetation",),
    "multi": ("vegetation", "land_cover", "topography", "weather"),
    "all": tuple(WSTS_GROUPS),
}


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


@dataclass(frozen=True)
class WstsLayout:
    """Channels of the encoded inputs: standardised, sin / cos, masks, one-hot, fire mask."""

    continuous: tuple[int, ...]
    circular: tuple[int, ...]
    vegetation_mask: bool
    land_cover: bool
    names: tuple[str, ...]

    @property
    def fire_channel(self) -> int:
        return len(self.names) - 1


def wsts_layout(
    feature_set: str = "vegetation", drop_channels: Sequence[int] = (WSTS_FORECAST_PRECIPITATION,)
) -> WstsLayout:
    """Encoded channels of a feature set, without the bands of `drop_channels`."""
    if feature_set not in WSTS_FEATURE_SETS:
        raise ValueError(f"unknown feature set {feature_set!r}, use {sorted(WSTS_FEATURE_SETS)}")
    bands = {band for group in WSTS_FEATURE_SETS[feature_set] for band in WSTS_GROUPS[group]}
    bands -= set(drop_channels)
    circular = tuple(sorted(bands & set(WSTS_CIRCULAR)))
    land_cover = WSTS_LAND_COVER in bands
    continuous = tuple(sorted(bands - set(circular) - {WSTS_LAND_COVER}))
    vegetation_mask = WSTS_NDVI in bands
    names = [WSTS_CHANNELS[i] for i in continuous]
    for i in circular:
        names += [f"{WSTS_CHANNELS[i]}_sin", f"{WSTS_CHANNELS[i]}_cos"]
    if vegetation_mask:
        names.append("vegetation_missing")
    if land_cover:
        names += [f"land_cover_{k}" for k in range(1, WSTS_N_LAND_COVER + 1)]
    names.append("active_fire_mask")
    return WstsLayout(continuous, circular, vegetation_mask, land_cover, tuple(names))


@dataclass
class WstsStats:
    """Mean and standard deviation of the 23 bands over the training years."""

    mean: list[float]
    std: list[float]
    years: list[int]
    n_days: int
    max_fires: int | None = None

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> WstsStats:
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


def active_fire_mask(values: np.ndarray) -> np.ndarray:
    """Fire where the detection time is positive; NaN means no detection."""
    return np.nan_to_num(values, nan=0.0) > 0


def clean_wsts_days(days: np.ndarray) -> np.ndarray:
    """float32 copy of T x 23 x H x W bands, with the reflectance fill value as NaN."""
    days = days.astype(np.float32)
    bands = list(WSTS_REFLECTANCE)
    days[:, bands] = np.where(days[:, bands] == WSTS_FILL_VALUE, np.nan, days[:, bands])
    return days


def forward_fill_vegetation(days: np.ndarray, previous: np.ndarray | None = None) -> np.ndarray:
    """Fill NDVI and EVI2 of T x 23 x H x W bands in time, in place.

    `previous` (2 x H x W) holds the values before the first day. Returns the T x H x W mask
    of pixels whose NDVI was missing, whether they could be filled or not.
    """
    bands = list(WSTS_VEGETATION_INDICES)
    missing = np.isnan(days[:, WSTS_NDVI])
    last = previous
    for t in range(days.shape[0]):
        if last is not None:
            days[t, bands] = np.where(np.isnan(days[t, bands]), last, days[t, bands])
        last = days[t, bands]
    return missing


def encode_wsts(
    days: np.ndarray,
    layout: WstsLayout,
    stats: WstsStats,
    vegetation_missing: np.ndarray | None = None,
) -> np.ndarray:
    """Encode cleaned T x 23 x H x W bands as T x C x H x W float32 inputs.

    Missing continuous values become 0, the mean of the channel after standardisation.
    """
    n_days, _, height, width = days.shape
    out = np.zeros((n_days, len(layout.names), height, width), dtype=np.float32)
    c = 0
    for band in layout.continuous:
        out[:, c] = np.nan_to_num((days[:, band] - stats.mean[band]) / stats.std[band], nan=0.0)
        c += 1
    for band in layout.circular:
        angle = np.deg2rad(days[:, band])
        out[:, c] = np.nan_to_num(np.sin(angle), nan=0.0)
        out[:, c + 1] = np.nan_to_num(np.cos(angle), nan=0.0)
        c += 2
    if layout.vegetation_mask:
        if vegetation_missing is None:
            vegetation_missing = np.isnan(days[:, WSTS_NDVI])
        out[:, c] = vegetation_missing
        c += 1
    if layout.land_cover:
        classes = np.nan_to_num(days[:, WSTS_LAND_COVER], nan=0.0).astype(np.int64)
        for value in range(1, WSTS_N_LAND_COVER + 1):
            out[:, c] = classes == value
            c += 1
    out[:, c] = active_fire_mask(days[:, WSTS_ACTIVE_FIRE])
    return out


def wsts_files(root: str | Path, years: Sequence[int], max_fires: int | None = None) -> list[Path]:
    """HDF5 files of the selected years; `max_fires` keeps the first fires of each year."""
    files: list[Path] = []
    for year in years:
        found = sorted((Path(root) / str(year)).glob("*.h5"))
        if not found:
            raise FileNotFoundError(
                f"no WildfireSpreadTS file in {Path(root) / str(year)}; "
                "run scripts/forecasting/download_wildfirespreadts.py"
            )
        files += found[:max_fires]
    return files


def compute_wsts_stats(files: Sequence[Path], years: Sequence[int]) -> WstsStats:
    """Per-band mean and std over every valid value of the given fires."""
    import h5py

    n_bands = len(WSTS_CHANNELS)
    total, total_sq, count = np.zeros(n_bands), np.zeros(n_bands), np.zeros(n_bands)
    n_days = 0
    for path in files:
        with h5py.File(path, "r") as f:
            data = f["data"]
            for t in range(data.shape[0]):
                values = clean_wsts_days(data[t : t + 1])[0].astype(np.float64)
                valid = np.isfinite(values)
                values = np.where(valid, values, 0.0)
                total += values.sum(axis=(1, 2))
                total_sq += np.square(values).sum(axis=(1, 2))
                count += valid.sum(axis=(1, 2))
            n_days += data.shape[0]
    count = np.maximum(count, 1)
    mean = total / count
    std = np.sqrt(np.maximum(total_sq / count - np.square(mean), 0.0))
    std = np.where(std > 0, std, 1.0)
    return WstsStats(mean.tolist(), std.tolist(), [int(y) for y in years], n_days)


def load_or_compute_wsts_stats(
    root: str | Path,
    train_years: Sequence[int],
    stats_file: str | Path | None = None,
    max_fires: int | None = None,
) -> WstsStats:
    """Statistics of the training years, read from `stats_file` when it matches them."""
    years = [int(y) for y in train_years]
    if stats_file is not None and Path(stats_file).is_file():
        stats = WstsStats.load(stats_file)
        if stats.years != years or stats.max_fires != max_fires:
            raise ValueError(f"{stats_file} does not match the training years: delete it")
        return stats
    stats = compute_wsts_stats(wsts_files(root, years, max_fires), years)
    stats.max_fires = max_fires
    if stats_file is not None:
        stats.save(stats_file)
    return stats


class WildfireSpreadTSDataset:
    """Windows of `input_days` consecutive days and the fire mask of the next day.

    Samples are (inputs T x C x h x w, target h x w, valid h x w). `valid` is False on padding.
    Only real days are used as inputs: the first target of a fire is day `input_days + 1`, or
    `first_target_day` (counted from 1) when it is later. With `random_crop`, a patch of
    `patch_size` is chosen as in the paper of the dataset: the best of `crop_tries` random
    positions, scored mainly on the fire of the target. Smaller images are padded to
    `patch_size` and to a multiple of `pad_multiple`, at a random position with `random_crop`.
    """

    def __init__(
        self,
        files: Sequence[Path],
        layout: WstsLayout,
        stats: WstsStats,
        input_days: int = 5,
        first_target_day: int | None = None,
        patch_size: int | None = None,
        random_crop: bool = False,
        pad_multiple: int = 1,
        crop_tries: int = 10,
    ) -> None:
        import h5py

        first_target_day = first_target_day or input_days + 1
        if first_target_day <= input_days:
            raise ValueError(f"day {first_target_day} has no {input_days} days of input")
        if random_crop and patch_size is None:
            raise ValueError("random_crop needs a patch_size")
        self.files = [str(p) for p in files]
        self.layout = layout
        self.stats = stats
        self.input_days = input_days
        self.first_target_day = first_target_day
        self.patch_size = patch_size
        self.random_crop = random_crop
        self.pad_multiple = pad_multiple
        self.crop_tries = crop_tries
        self.windows: list[tuple[int, int]] = []
        for fire, path in enumerate(self.files):
            with h5py.File(path, "r") as f:
                n_days = f["data"].shape[0]
            self.windows += [(fire, t) for t in range(first_target_day - 1, n_days)]

    def __len__(self) -> int:
        return len(self.windows)

    @staticmethod
    def _previous_vegetation(data: Any, first_day: int) -> np.ndarray | None:
        """NDVI and EVI2 of the latest day with any value before `first_day`.

        The search stops there, otherwise pixels that never have a value (up to 18% of a fire)
        would read the whole fire for every window.
        """
        bands = list(WSTS_VEGETATION_INDICES)
        for t in range(first_day - 1, -1, -1):
            values = data[t, bands].astype(np.float32)
            if np.isfinite(values).any():
                return values
        return None

    def _crop_origin(self, fire: np.ndarray, target: np.ndarray) -> tuple[int, int]:
        size = self.patch_size
        height, width = target.shape
        best, origin = -1.0, (0, 0)
        for _ in range(self.crop_tries):
            top = int(np.random.randint(0, max(height - size, 0) + 1))
            left = int(np.random.randint(0, max(width - size, 0) + 1))
            window = (slice(top, top + size), slice(left, left + size))
            score = float(fire[(slice(None), *window)].mean() + 1000 * target[window].mean())
            if score > best:
                best, origin = score, (top, left)
        return origin

    def _pad(self, x: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        height, width = target.shape
        size = self.patch_size or 0
        new_height = int(np.ceil(max(height, size) / self.pad_multiple)) * self.pad_multiple
        new_width = int(np.ceil(max(width, size) / self.pad_multiple)) * self.pad_multiple
        if self.random_crop:
            top = int(np.random.randint(0, new_height - height + 1))
            left = int(np.random.randint(0, new_width - width + 1))
        else:
            top, left = (new_height - height) // 2, (new_width - width) // 2
        padded_x = np.zeros((*x.shape[:2], new_height, new_width), dtype=np.float32)
        padded_x[..., top : top + height, left : left + width] = x
        padded_target = np.zeros((new_height, new_width), dtype=np.float32)
        padded_target[top : top + height, left : left + width] = target
        valid = np.zeros((new_height, new_width), dtype=bool)
        valid[top : top + height, left : left + width] = True
        return padded_x, padded_target, valid

    def __getitem__(self, index: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        import h5py

        fire, t = self.windows[index]
        first_day = t - self.input_days
        with h5py.File(self.files[fire], "r") as f:
            data = f["data"]
            days = clean_wsts_days(data[first_day:t])
            target = active_fire_mask(data[t, WSTS_ACTIVE_FIRE].astype(np.float32))
            missing = None
            if self.layout.vegetation_mask:
                previous = None
                if np.isnan(days[0, WSTS_NDVI]).any():
                    previous = self._previous_vegetation(data, first_day)
                missing = forward_fill_vegetation(days, previous)

        if self.random_crop:
            fire_days = active_fire_mask(days[:, WSTS_ACTIVE_FIRE])
            top, left = self._crop_origin(fire_days, target)
            rows, cols = slice(top, top + self.patch_size), slice(left, left + self.patch_size)
            days, target = days[:, :, rows, cols], target[rows, cols]
            missing = None if missing is None else missing[:, rows, cols]
        return self._pad(encode_wsts(days, self.layout, self.stats, missing), target)


def load_wildfirespreadts(
    root: str | Path,
    years: Sequence[int],
    input_days: int = 5,
    *,
    stats: WstsStats,
    feature_set: str = "vegetation",
    drop_channels: Sequence[int] = (WSTS_FORECAST_PRECIPITATION,),
    first_target_day: int | None = None,
    patch_size: int | None = None,
    random_crop: bool = False,
    pad_multiple: int = 1,
    max_fires: int | None = None,
) -> WildfireSpreadTSDataset:
    """Windows of the fires of `years` in `root`, read lazily.

    Fires differ in size, so the samples cannot be stacked in one array. The result works with
    a torch `DataLoader`. `stats` must come from the training years.
    """
    return WildfireSpreadTSDataset(
        wsts_files(root, years, max_fires),
        wsts_layout(feature_set, drop_channels),
        stats,
        input_days,
        first_target_day,
        patch_size,
        random_crop,
        pad_multiple,
    )


def summarize_windows(dataset: WildfireSpreadTSDataset) -> dict[str, int]:
    """Number of windows, of windows without fire on the target day, and of fires."""
    import h5py

    empty = 0
    targets_by_fire: dict[int, list[int]] = {}
    for fire, t in dataset.windows:
        targets_by_fire.setdefault(fire, []).append(t)
    for fire, targets in targets_by_fire.items():
        with h5py.File(dataset.files[fire], "r") as f:
            data = f["data"]
            for t in targets:
                empty += not active_fire_mask(data[t, WSTS_ACTIVE_FIRE].astype(np.float32)).any()
    return {"windows": len(dataset), "empty_target": empty, "fires": len(targets_by_fire)}
