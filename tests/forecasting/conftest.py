import struct
from pathlib import Path

import numpy as np
import pytest

from emberwatch.forecasting.data.datacube import NDWS_CHANNELS


def _varint(n: int) -> bytes:
    n &= 0xFFFFFFFFFFFFFFFF  # negative int64 values use two's complement
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | 0x80 if n else byte)
        if not n:
            return bytes(out)


def _field(number: int, payload: bytes) -> bytes:
    """Length-delimited protobuf field."""
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def encode_example(features: dict[str, list[float] | list[int]]) -> bytes:
    """Serialize a tf.train.Example: floats as FloatList (2), ints as Int64List (3)."""
    entries = b""
    for key, values in features.items():
        if all(isinstance(v, int) for v in values):
            feature = _field(3, _field(1, b"".join(_varint(v) for v in values)))
        else:
            feature = _field(2, _field(1, struct.pack(f"<{len(values)}f", *values)))
        entries += _field(1, _field(1, key.encode()) + _field(2, feature))
    return _field(1, entries)


def write_tfrecord(path: Path, records: list[bytes]) -> Path:
    with open(path, "wb") as f:
        for record in records:
            f.write(struct.pack("<QI", len(record), 0))
            f.write(record)
            f.write(b"\0\0\0\0")
    return path


@pytest.fixture
def ndws_record() -> bytes:
    return encode_example(
        {"elevation": [1.0, 2.0], "vs": [3.5], "PrevFireMask": [0, 1], "FireMask": [1, 1]}
    )


SPLIT_SIZES = {"train": 6, "eval": 3, "test": 2}
# Mean of each synthetic channel in the training split; eval and test are shifted by +100
# so that statistics accidentally computed on them would be detected.
CHANNEL_MEANS = {name: 10.0 * (i + 1) for i, name in enumerate(NDWS_CHANNELS)}


def make_ndws_sample(rng: np.random.Generator, shift: float = 0.0) -> dict[str, list[float]]:
    sample = {}
    for name in NDWS_CHANNELS:
        if name == "PrevFireMask":
            values = rng.choice([-1.0, 0.0, 1.0], size=64 * 64, p=[0.05, 0.85, 0.10])
        else:
            values = rng.normal(CHANNEL_MEANS[name] + shift, 2.0, size=64 * 64)
        sample[name] = values.tolist()
    # Missing temperatures are encoded as 0 K in NDWS.
    sample["tmmn"][:64] = [0.0] * 64
    sample["FireMask"] = rng.choice([-1.0, 0.0, 1.0], size=64 * 64, p=[0.05, 0.80, 0.15]).tolist()
    return sample


@pytest.fixture(scope="session")
def ndws_raw_dir(tmp_path_factory) -> Path:
    """Small NDWS-like dataset: 64 x 64 tiles, all features, 6 / 3 / 2 samples."""
    raw = tmp_path_factory.mktemp("ndws_raw")
    rng = np.random.default_rng(0)
    for split, n in SPLIT_SIZES.items():
        shift = 0.0 if split == "train" else 100.0
        records = [encode_example(make_ndws_sample(rng, shift)) for _ in range(n)]
        write_tfrecord(raw / f"next_day_wildfire_spread_{split}_00.tfrecord", records)
    return raw


@pytest.fixture
def ndws_config(tmp_path, ndws_raw_dir) -> dict:
    return {
        "data": {
            "ndws": {
                "raw_dir": str(ndws_raw_dir),
                "cache_dir": str(tmp_path / "interim"),
                "stats_file": str(tmp_path / "processed" / "channel_stats.json"),
                "channels": list(NDWS_CHANNELS),
                "categorical_channels": ["PrevFireMask"],
                "valid_ranges": {"tmmn": [1, 1000]},
                "clip_percentiles": [0.1, 99.9],
                "stats_max_samples": 4,
                "crop_size": 32,
                "seed": 0,
            }
        },
        "baselines": {"logistic_regression": {"max_train_pixels": 5000, "max_iter": 200}},
        "evaluation": {"border": 1, "reports_dir": str(tmp_path / "reports")},
    }
