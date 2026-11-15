from pathlib import Path

import numpy as np
import pytest

h5py = pytest.importorskip("h5py")

from emberwatch.forecasting.data.datacube import (  # noqa: E402
    WSTS_ACTIVE_FIRE,
    WSTS_CHANNELS,
    WSTS_FORECAST_PRECIPITATION,
    WSTS_LAND_COVER,
    WstsStats,
    clean_wsts_days,
    compute_wsts_stats,
    encode_wsts,
    forward_fill_vegetation,
    load_or_compute_wsts_stats,
    load_wildfirespreadts,
    summarize_windows,
    wsts_files,
    wsts_layout,
)

N_BANDS = len(WSTS_CHANNELS)
UNIT_STATS = WstsStats([0.0] * N_BANDS, [1.0] * N_BANDS, [2018], 0)


def _bands(n_days: int, height: int, width: int) -> np.ndarray:
    """Each band holds 10 * (band + 1) + day, so an input value tells its band and its day."""
    days = np.arange(n_days, dtype=np.float16).reshape(-1, 1, 1, 1)
    bands = np.arange(N_BANDS, dtype=np.float16).reshape(1, -1, 1, 1)
    data = np.ones((n_days, N_BANDS, height, width), dtype=np.float16) * (10 * (bands + 1) + days)
    data[:, WSTS_ACTIVE_FIRE] = np.nan
    data[:, WSTS_LAND_COVER] = 3
    return data


def _write(path: Path, data: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(path, "w") as f:
        f.create_dataset("data", data=data)
        # Deliberately wrong: the loader must never read these names.
        f.attrs["channels"] = list(reversed(WSTS_CHANNELS))
    return path


@pytest.fixture
def root(tmp_path) -> Path:
    for year, name, n_days, height, width in [
        (2018, "fire_1", 8, 40, 50),
        (2018, "fire_2", 7, 150, 160),
        (2020, "fire_3", 7, 70, 90),
        (2021, "fire_4", 9, 70, 90),
    ]:
        data = _bands(n_days, height, width)
        data[3:, WSTS_ACTIVE_FIRE, 10:12, 20:22] = 1230.0  # fire from the fourth day
        _write(tmp_path / str(year) / f"{name}.h5", data)
    return tmp_path


def test_index_17_is_dropped_from_every_feature_set():
    for feature_set in ("vegetation", "multi", "all"):
        layout = wsts_layout(feature_set)
        assert WSTS_FORECAST_PRECIPITATION not in layout.continuous
        assert "forecast_precipitation" not in layout.names
    assert "forecast_precipitation" in wsts_layout("all", drop_channels=()).names


def test_all_uses_22_of_the_23_bands():
    layout = wsts_layout("all")
    bands = {*layout.continuous, *layout.circular, WSTS_LAND_COVER, WSTS_ACTIVE_FIRE}
    assert len(bands) == 22


def test_feature_sets_match_the_paper():
    vegetation = wsts_layout("vegetation")
    assert vegetation.continuous == (0, 1, 2, 3, 4)
    assert vegetation.names[-2:] == ("vegetation_missing", "active_fire_mask")
    multi = wsts_layout("multi")
    assert set(multi.continuous) == {0, 1, 2, 3, 4, 5, 6, 8, 9, 11, 12, 14}
    assert multi.circular == (7, 13)  # no ERC, drought or forecast
    assert multi.land_cover


def test_unknown_feature_set_is_rejected():
    with pytest.raises(ValueError, match="unknown feature set"):
        wsts_layout("everything")


def test_channels_are_selected_by_index_not_by_the_attribute(root):
    dataset = load_wildfirespreadts(root, [2021], 1, stats=UNIT_STATS, feature_set="multi")
    x, _, _ = dataset[0]
    layout = dataset.layout
    day = 0  # the first window of a one-day input
    assert x.shape[:2] == (1, len(layout.names))
    for c, band in enumerate(layout.continuous):
        assert x[0, c, 0, 0] == pytest.approx(10 * (band + 1) + day, rel=1e-3)


def test_fill_value_is_missing_only_in_reflectance_bands():
    data = _bands(1, 4, 4).astype(np.float32)
    data[0, [0, 1, 2], 0, 0] = -100
    data[0, 2, 1, 1] = -7  # a real negative reflectance
    data[0, 14, 0, 0] = -100  # elevation below sea level
    cleaned = clean_wsts_days(data)
    assert np.isnan(cleaned[0, [0, 1, 2], 0, 0]).all()
    assert cleaned[0, 2, 1, 1] == -7
    assert cleaned[0, 14, 0, 0] == -100
    assert data[0, 0, 0, 0] == -100  # the input is not modified


def test_forward_fill_uses_past_values_only_and_masks_them():
    days = _bands(3, 2, 2).astype(np.float32)
    days[0, [3, 4], 0, 0] = np.nan  # no earlier value
    days[1, [3, 4], 1, 1] = np.nan  # filled from day 0
    expected = days[0, 3, 1, 1]
    missing = forward_fill_vegetation(days)
    assert days[1, 3, 1, 1] == expected
    assert np.isnan(days[0, 3, 0, 0]) and days[1, 3, 0, 0] == 41  # never from the future
    assert missing[0, 0, 0] and missing[1, 1, 1] and missing.sum() == 2


def test_window_fills_ndvi_from_before_the_window(tmp_path):
    data = _bands(8, 80, 80)
    data[3:6, [3, 4]] = np.nan  # three days without NDVI at all
    data[:, [3, 4], 0, 0] = np.nan  # a pixel that never has a value
    path = _write(tmp_path / "2020" / "fire.h5", data)
    dataset = load_wildfirespreadts(path.parents[1], [2020], 1, stats=UNIT_STATS)
    x, _, _ = dataset[3]  # the input is day index 3, target day index 4
    names = dataset.layout.names
    ndvi = names.index("NDVI")
    assert x[0, ndvi, 5, 5] == pytest.approx(10 * 4 + 2, rel=1e-3)  # value of day index 2
    assert x[0, names.index("vegetation_missing"), 5, 5] == 1
    assert x[0, ndvi, 0, 0] == 0  # standardised mean, still flagged
    assert x[0, names.index("vegetation_missing"), 0, 0] == 1


def test_circular_bands_use_their_own_sin_and_cos():
    days = _bands(1, 2, 2).astype(np.float32)
    days[0, 7] = 90.0
    days[0, 19] = -90.0
    days[0, 13] = 180.0
    layout = wsts_layout("all")
    x = encode_wsts(days, layout, UNIT_STATS)
    names = layout.names
    assert x[0, names.index("wind_direction_sin"), 0, 0] == pytest.approx(1)
    assert x[0, names.index("forecast_wind_direction_sin"), 0, 0] == pytest.approx(-1)
    assert x[0, names.index("forecast_wind_direction_cos"), 0, 0] == pytest.approx(0, abs=1e-6)
    assert x[0, names.index("aspect_cos"), 0, 0] == pytest.approx(-1)
    assert "wind_direction" not in names and "aspect" not in names


def test_land_cover_is_one_hot():
    days = _bands(1, 2, 2).astype(np.float32)
    days[0, WSTS_LAND_COVER, 0, 0] = 17
    layout = wsts_layout("multi")
    x = encode_wsts(days, layout, UNIT_STATS)
    first = layout.names.index("land_cover_1")
    one_hot = x[0, first : first + 17]
    assert one_hot.sum(axis=0).tolist() == [[1, 1], [1, 1]]
    assert one_hot[16, 0, 0] == 1 and one_hot[2, 1, 1] == 1


def test_active_fire_mask_nan_is_no_fire_and_value_above_zero_is_fire():
    days = _bands(1, 2, 2).astype(np.float32)
    days[0, WSTS_ACTIVE_FIRE, 0, 0] = 1230.0
    days[0, WSTS_ACTIVE_FIRE, 0, 1] = 0.0
    layout = wsts_layout("vegetation")
    x = encode_wsts(days, layout, UNIT_STATS)
    assert x[0, layout.fire_channel].tolist() == [[1, 0], [0, 0]]


def test_target_is_the_day_after_the_window(root):
    dataset = load_wildfirespreadts(root, [2021], 3, stats=UNIT_STATS)
    # Fire starts on day index 3. The first target is day index 3: no fire in the inputs.
    x, target, valid = dataset[0]
    assert x.shape[0] == 3
    assert x[:, dataset.layout.fire_channel].sum() == 0
    assert target.sum() == 4 and valid.all()
    x, _, _ = dataset[1]
    assert x[-1, dataset.layout.fire_channel].sum() == 4


def test_day_6_rule_gives_the_same_targets_for_every_t(root):
    targets = {}
    for days in (1, 3, 5):
        dataset = load_wildfirespreadts(root, [2021], days, stats=UNIT_STATS, first_target_day=6)
        targets[days] = dataset.windows
        assert len(dataset[0][0]) == days
    assert targets[1] == targets[3] == targets[5] == [(0, t) for t in range(5, 9)]


def test_without_the_rule_every_window_is_used(root):
    assert len(load_wildfirespreadts(root, [2021], 1, stats=UNIT_STATS)) == 8
    assert len(load_wildfirespreadts(root, [2021], 5, stats=UNIT_STATS)) == 4


def test_target_day_without_enough_input_days_is_rejected(root):
    with pytest.raises(ValueError, match="no 5 days"):
        load_wildfirespreadts(root, [2021], 5, stats=UNIT_STATS, first_target_day=5)


def test_small_fire_is_padded_to_the_patch_size(root):
    dataset = load_wildfirespreadts(
        root, [2018], 1, stats=UNIT_STATS, patch_size=128, random_crop=True, max_fires=1
    )
    x, target, valid = dataset[0]
    assert x.shape[-2:] == target.shape == valid.shape == (128, 128)
    assert valid.sum() == 40 * 50
    assert not x[0, 0][~valid].any() and not target[~valid].any()


def test_large_fire_is_cropped_to_the_patch_size_and_keeps_the_target(root):
    dataset = load_wildfirespreadts(
        root, [2018], 3, stats=UNIT_STATS, patch_size=128, random_crop=True
    )
    index = next(i for i, (fire, t) in enumerate(dataset.windows) if fire == 1 and t == 4)
    x, target, valid = dataset[index]
    assert x.shape[-2:] == (128, 128) and valid.all()
    assert target.sum() == 4  # the best of ten positions contains the fire


def test_full_images_keep_all_pixels_and_pad_to_the_multiple(root):
    dataset = load_wildfirespreadts(root, [2021], 1, stats=UNIT_STATS, pad_multiple=8)
    x, target, valid = dataset[3]
    assert target.shape == (72, 96) and x.shape[-2:] == (72, 96)
    assert valid.sum() == 70 * 90
    assert target.sum() == 4


def test_years_stay_separate(root):
    assert [p.parent.name for p in wsts_files(root, [2018, 2020])] == ["2018", "2018", "2020"]
    stem = {p.stem for p in wsts_files(root, [2021])}
    assert stem == {"fire_4"}
    with pytest.raises(FileNotFoundError, match="2019"):
        wsts_files(root, [2019])


def test_max_fires_limits_each_year(root):
    assert len(wsts_files(root, [2018, 2021], max_fires=1)) == 2


def test_stats_use_the_training_years_and_ignore_fill_values(root, tmp_path):
    files = wsts_files(root, [2018])
    stats = compute_wsts_stats(files, [2018])
    assert stats.years == [2018]
    assert stats.n_days == 15

    values = _bands(2, 4, 4)
    values[0, 0] = -100
    path = _write(tmp_path / "other" / "2019" / "fire.h5", values)
    cleaned = compute_wsts_stats([path], [2019])
    assert cleaned.mean[0] == pytest.approx(values[1, 0, 0, 0])


def test_stats_file_is_reused_and_rejected_for_other_years(root, tmp_path):
    path = tmp_path / "stats.json"
    first = load_or_compute_wsts_stats(root, [2018], path)
    assert path.is_file()
    assert load_or_compute_wsts_stats(root, [2018], path).mean == first.mean
    with pytest.raises(ValueError, match="training years"):
        load_or_compute_wsts_stats(root, [2018, 2020], path)


def test_summarize_windows_counts_targets_without_fire(root):
    dataset = load_wildfirespreadts(root, [2021], 1, stats=UNIT_STATS)
    # Eight windows: targets on day index 1 to 8, fire from day index 3.
    assert summarize_windows(dataset) == {"windows": 8, "empty_target": 2, "fires": 1}


def test_dataset_works_with_a_dataloader(root):
    torch = pytest.importorskip("torch")
    dataset = load_wildfirespreadts(
        root, [2018], 3, stats=UNIT_STATS, patch_size=64, random_crop=True, pad_multiple=8
    )
    x, target, valid = next(iter(torch.utils.data.DataLoader(dataset, batch_size=2)))
    assert x.shape == (2, 3, len(dataset.layout.names), 64, 64)
    assert target.shape == valid.shape == (2, 64, 64)
    assert valid.dtype == torch.bool
