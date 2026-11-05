import json

import numpy as np
import pytest
from conftest import CHANNEL_MEANS, SPLIT_SIZES, encode_example

from emberwatch.forecasting.data.datacube import (
    NDWS_CHANNELS,
    ChannelStats,
    compute_channel_stats,
    crop_border,
    load_ndws_arrays,
    load_or_compute_stats,
    normalize,
)
from emberwatch.forecasting.data.tfrecord import parse_example


def test_parse_example_float_and_int_features():
    record = encode_example({"a": [1.5, -2.0, 3.25], "b": [0, 7, -1]})
    parsed = parse_example(record)
    np.testing.assert_array_equal(parsed["a"], np.array([1.5, -2.0, 3.25], dtype=np.float32))
    np.testing.assert_array_equal(parsed["b"], [0, 7, -1])


def test_load_arrays_shapes_and_cache(ndws_config):
    cfg = ndws_config["data"]["ndws"]
    for split, n in SPLIT_SIZES.items():
        inputs, target = load_ndws_arrays(cfg["raw_dir"], cfg["cache_dir"], split)
        assert inputs.shape == (n, len(NDWS_CHANNELS), 64, 64)
        assert inputs.dtype == np.float32
        assert target.shape == (n, 64, 64)
        assert set(np.unique(target)) <= {-1, 0, 1}
    # Second call reads the cache instead of converting again.
    cached = load_ndws_arrays(cfg["raw_dir"], cfg["cache_dir"], "train")[0]
    assert isinstance(cached, np.memmap)


def test_missing_raw_files_explain_how_to_download(tmp_path):
    with pytest.raises(FileNotFoundError, match="download_ndws.py"):
        load_ndws_arrays(tmp_path, tmp_path / "cache", "train")


def _stats(**overrides) -> ChannelStats:
    values = dict(
        channels=["t", "mask"],
        categorical=["mask"],
        valid_min=[200.0, None],
        valid_max=[340.0, None],
        clip_min=[250.0, None],
        clip_max=[310.0, None],
        mean=[280.0, 0.0],
        std=[10.0, 1.0],
        missing_fraction=[0.0, 0.0],
    )
    return ChannelStats(**{**values, **overrides})


def test_normalize_standardises_clips_and_fills_missing():
    x = np.array([280.0, 290.0, 400.0, 320.0, 0.0, np.nan], dtype=np.float32)
    mask = np.array([-1.0, 0.0, 1.0, 1.0, 0.0, np.nan], dtype=np.float32)
    out = normalize(np.stack([x, mask])[:, None, :], _stats())

    # 280 -> 0, 290 -> 1, 400 and 0 are outside the valid range and NaN is missing -> 0,
    # 320 is valid but clipped to 310 -> 3.
    np.testing.assert_allclose(out[0, 0], [0.0, 1.0, 0.0, 3.0, 0.0, 0.0])
    # Categorical channel unchanged, NaN -> 0.
    np.testing.assert_array_equal(out[1, 0], [-1.0, 0.0, 1.0, 1.0, 0.0, 0.0])
    assert out.dtype == np.float32


def test_normalize_rejects_wrong_channel_count():
    with pytest.raises(ValueError):
        normalize(np.zeros((3, 4, 4)), _stats())


def test_channel_stats_ignore_missing_values():
    rng = np.random.default_rng(1)
    x = rng.normal(280.0, 5.0, size=(50, 2, 8, 8)).astype(np.float32)
    x[:, 1] = rng.choice([-1.0, 0.0, 1.0], size=(50, 8, 8))
    x[:10, 0, 0, :] = 0.0  # 10 * 8 missing values out of 50 * 64
    stats = compute_channel_stats(
        x, ["t", "mask"], categorical=["mask"], valid_ranges={"t": [200, 340]}, max_samples=20
    )
    assert stats.missing_fraction[0] == pytest.approx(80 / 3200)
    assert stats.mean[0] == pytest.approx(280.0, abs=0.5)
    assert stats.std[0] == pytest.approx(5.0, abs=0.5)
    assert 250 < stats.clip_min[0] < stats.clip_max[0] < 310
    assert (stats.mean[1], stats.std[1], stats.clip_min[1]) == (0.0, 1.0, None)
    assert stats.n_samples == 50


def test_stats_come_from_train_only_and_are_saved(ndws_config):
    cfg = ndws_config["data"]["ndws"]
    train_inputs = load_ndws_arrays(cfg["raw_dir"], cfg["cache_dir"], "train")[0]
    stats = load_or_compute_stats(train_inputs, cfg)

    c = NDWS_CHANNELS.index("elevation")
    # Eval and test are shifted by +100: train-only stats stay near the train mean.
    assert stats.mean[c] == pytest.approx(CHANNEL_MEANS["elevation"], abs=0.5)
    # The 0 K values (first row of every tile) are counted as missing, not averaged.
    t = NDWS_CHANNELS.index("tmmn")
    assert stats.missing_fraction[t] == pytest.approx(1 / 64)
    assert stats.mean[t] == pytest.approx(CHANNEL_MEANS["tmmn"], abs=0.5)

    saved = json.loads(open(cfg["stats_file"], encoding="utf-8").read())
    assert saved["channels"] == list(NDWS_CHANNELS)
    assert saved["clip_min"][NDWS_CHANNELS.index("PrevFireMask")] is None
    # The saved file is reused as is.
    assert load_or_compute_stats(train_inputs, cfg) == stats


def test_stats_file_for_other_channels_is_rejected(ndws_config):
    cfg = ndws_config["data"]["ndws"]
    _stats().save(cfg["stats_file"])
    with pytest.raises(ValueError, match="other channels"):
        load_or_compute_stats(np.zeros((1, 12, 64, 64)), cfg)


def test_stats_file_with_other_valid_ranges_is_rejected(ndws_config):
    cfg = ndws_config["data"]["ndws"]
    train_inputs = load_ndws_arrays(cfg["raw_dir"], cfg["cache_dir"], "train")[0]
    load_or_compute_stats(train_inputs, cfg)
    changed = {**cfg, "valid_ranges": {"tmmn": [2, 1000]}}
    with pytest.raises(ValueError, match="valid_ranges.tmmn"):
        load_or_compute_stats(train_inputs, changed)


def test_crop_border():
    a = np.arange(2 * 5 * 5).reshape(2, 5, 5)
    assert crop_border(a, 1).shape == (2, 3, 3)
    assert crop_border(a, 0) is a
