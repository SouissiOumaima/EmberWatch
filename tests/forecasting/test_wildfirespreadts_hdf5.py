import sys
from pathlib import Path

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")
h5py = pytest.importorskip("h5py")
from affine import Affine  # noqa: E402

from scripts.forecasting.download_wildfirespreadts import (  # noqa: E402
    Crop,
    ZipEntry,
    check_days,
    check_fire_hdf5,
    convert_fire,
    fire_crop,
    group_by_fire,
    is_converted,
    main,
    process_fire,
    resolve_processed,
    to_float16,
)

CHANNELS = ["M11", "elevation", "specific humidity", "active fire"]
HEIGHT, WIDTH = 120, 150
TRANSFORM = Affine(375.0, 0.0, 500_000.0, 0.0, -375.0, 4_200_000.0)
KEY = "2019/fire_1"
DATES = ["2019-07-01", "2019-07-02", "2019-07-03", "2019-07-04"]


def _day(day: int) -> np.ndarray:
    rng = np.random.default_rng(day)
    data = np.empty((len(CHANNELS), HEIGHT, WIDTH), dtype=np.float32)
    data[0] = rng.uniform(0, 15_000, (HEIGHT, WIDTH))
    data[1] = rng.uniform(0, 3_000, (HEIGHT, WIDTH))
    data[2] = rng.uniform(0.001, 0.01, (HEIGHT, WIDTH))
    data[1, 10, 30:35] = np.nan  # missing values inside the crop
    fire = np.full((HEIGHT, WIDTH), np.nan, dtype=np.float32)
    # Detections move across days: their union spans rows 40-59 and columns 60-89.
    fire[40 + 5 * day : 45 + 5 * day, 60 + 7 * day : 69 + 7 * day] = 1230.0
    data[3] = fire
    return data


def _write_tif(path: Path, data: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = dict(
        driver="GTiff",
        count=data.shape[0],
        height=data.shape[1],
        width=data.shape[2],
        dtype="float32",
        crs="EPSG:32610",
        transform=TRANSFORM,
        compress="lzw",
    )
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data)
        for band, name in enumerate(CHANNELS, start=1):
            dst.set_band_description(band, name)


@pytest.fixture
def raw(tmp_path) -> tuple[Path, list[Path]]:
    out = tmp_path / "raw"
    tifs = []
    for day, date in enumerate(DATES):
        tif = out / KEY / f"{date}.tif"
        _write_tif(tif, _day(day))
        tifs.append(tif)
    return out, tifs


def _entries(tifs: list[Path]) -> list[ZipEntry]:
    return [ZipEntry(f"{KEY}/{t.name}", 8, 1, t.stat().st_size, i, 0) for i, t in enumerate(tifs)]


def test_fire_crop_adds_margin_around_union():
    mask = np.zeros((300, 300), dtype=bool)
    mask[100:120, 150:200] = True
    mask[130, 140] = True
    assert fire_crop(mask) == Crop(row_off=68, col_off=108, height=95, width=124)


def test_fire_crop_has_minimum_size_centred_on_detections():
    mask = np.zeros((300, 300), dtype=bool)
    mask[150, 150] = True
    crop = fire_crop(mask, margin=10, minimum=64)
    assert (crop.height, crop.width) == (64, 64)
    assert crop.row_off <= 150 < crop.row_off + 64
    assert abs((crop.row_off + 32) - 150) <= 1


def test_fire_crop_is_shifted_inside_the_image():
    mask = np.zeros((100, 200), dtype=bool)
    mask[2, 195] = True
    crop = fire_crop(mask)
    assert (crop.row_off, crop.col_off, crop.height, crop.width) == (0, 135, 65, 65)


def test_fire_crop_small_image_or_no_fire_keeps_everything():
    assert fire_crop(np.ones((40, 50), dtype=bool)) == Crop(0, 0, 40, 50)
    assert fire_crop(np.zeros((90, 80), dtype=bool)) == Crop(0, 0, 90, 80)


def test_to_float16_keeps_nan_and_rejects_overflow():
    values = np.array([np.nan, 1.5, 0.0035, 15_000.0], dtype=np.float32)
    converted = to_float16(values)
    assert converted.dtype == np.float16
    assert np.isnan(converted[0])
    np.testing.assert_allclose(converted[1:], values[1:], rtol=2**-11)
    with pytest.raises(ValueError):
        to_float16(np.array([70_000.0], dtype=np.float32))


def test_check_days():
    assert check_days(1) == [0]
    assert check_days(2) == [0, 1]
    days = check_days(10)
    assert len(days) == 3 and days[0] == 0 and days[-1] == 9


def test_convert_fire_writes_cropped_float16_with_metadata(raw, tmp_path):
    _, tifs = raw
    dest = tmp_path / "fire_1.h5"
    crop = convert_fire(tifs, dest, KEY)
    # Union rows 40-59, columns 60-89 (+ 32 margin on each side).
    assert crop == Crop(row_off=8, col_off=28, height=84, width=94)

    with h5py.File(dest, "r") as f:
        data = f["data"]
        assert data.dtype == np.float16
        assert data.shape == (len(DATES), len(CHANNELS), 84, 94)
        assert data.compression == "gzip"
        assert list(f.attrs["dates"]) == DATES
        assert list(f.attrs["channels"]) == CHANNELS
        assert list(f.attrs["crop_offset"]) == [8, 28]
        assert list(f.attrs["source_shape"]) == [HEIGHT, WIDTH]
        assert list(f.attrs["geotransform"]) == list(TRANSFORM.to_gdal())
        x0, dx, _, y0, _, dy = f.attrs["crop_geotransform"]
        assert (x0, y0) == (500_000.0 + 28 * 375.0, 4_200_000.0 - 8 * 375.0)
        assert (dx, dy) == (375.0, -375.0)
        assert "32610" in f.attrs["crs"]

        expected = _day(2)[:, 8:92, 28:122]
        np.testing.assert_array_equal(data[2], expected.astype(np.float16))
        assert np.isnan(data[0, 1, 2, 2])
        np.testing.assert_allclose(data[2].astype(np.float32), expected, rtol=2**-11)


def test_check_passes_on_converted_file(raw, tmp_path):
    _, tifs = raw
    dest = tmp_path / "fire_1.h5"
    convert_fire(tifs, dest, KEY)
    result = check_fire_hdf5(dest, tifs, KEY)
    assert result.passed, result.errors
    assert result.days_compared == 3
    assert 0 < result.max_rel_error <= 2**-11


def test_check_detects_changed_values(raw, tmp_path):
    _, tifs = raw
    dest = tmp_path / "fire_1.h5"
    convert_fire(tifs, dest, KEY)
    with h5py.File(dest, "r+") as f:
        f["data"][0, 0, 10, 10] += 100
    result = check_fire_hdf5(dest, tifs, KEY)
    assert not result.passed
    assert "values differ" in result.errors[0]


def test_check_detects_missing_day(raw, tmp_path):
    _, tifs = raw
    dest = tmp_path / "fire_1.h5"
    convert_fire(tifs[:3], dest, KEY)
    assert not check_fire_hdf5(dest, tifs, KEY).passed


def test_convert_rejects_grid_change(raw, tmp_path):
    _, tifs = raw
    _write_tif(tifs[1], _day(1)[:, :100, :])
    with pytest.raises(ValueError):
        convert_fire(tifs, tmp_path / "fire_1.h5", KEY)


def test_group_by_fire_sorts_days():
    entries = [
        ZipEntry("2019/fire_2/2019-08-02.tif", 8, 1, 1, 0, 0),
        ZipEntry("2019/fire_2/2019-08-01.tif", 8, 1, 1, 1, 0),
        ZipEntry("2019/fire_1/2019-07-01.tif", 8, 1, 1, 2, 0),
        ZipEntry("2019/readme.txt", 8, 1, 1, 3, 0),
    ]
    fires = group_by_fire(entries)
    assert list(fires) == ["2019/fire_2", "2019/fire_1"]
    assert [e.name[-14:] for e in fires["2019/fire_2"]] == ["2019-08-01.tif", "2019-08-02.tif"]


def _no_download(entry: ZipEntry) -> None:
    raise AssertionError(f"unexpected download of {entry.name}")


def test_process_fire_deletes_raw_only_after_check(raw, tmp_path):
    out, tifs = raw
    processed = tmp_path / "processed"
    entries = _entries(tifs)
    result = process_fire(KEY, entries, out, processed, _no_download, delete_raw=True)
    assert result is not None and result.passed
    dest = processed / "2019" / "fire_1.h5"
    assert is_converted(dest, len(DATES))
    assert not (out / KEY).exists()
    assert not list(processed.rglob("*.part"))

    # Resume: the fire is skipped although its raw files are gone.
    assert process_fire(KEY, entries, out, processed, _no_download, delete_raw=True) is None


def test_process_fire_keeps_raw_when_check_fails(raw, tmp_path, monkeypatch):
    out, tifs = raw
    processed = tmp_path / "processed"
    import scripts.forecasting.download_wildfirespreadts as module

    original = module.check_fire_hdf5

    def failing_check(path, tifs_, key):
        result = original(path, tifs_, key)
        result.errors.append("forced failure")
        return result

    monkeypatch.setattr(module, "check_fire_hdf5", failing_check)
    result = process_fire(KEY, _entries(tifs), out, processed, _no_download, delete_raw=True)
    assert result is not None and not result.passed
    assert all(t.exists() for t in tifs)
    assert not list(processed.rglob("*.h5*"))


def test_process_fire_downloads_missing_days_and_keeps_raw(raw, tmp_path):
    out, tifs = raw
    entries = _entries(tifs)
    saved = tifs[1].read_bytes()
    tifs[1].unlink()
    downloaded = []

    def download(entry: ZipEntry) -> None:
        downloaded.append(entry.name)
        tifs[1].write_bytes(saved)

    processed = tmp_path / "processed"
    result = process_fire(KEY, entries, out, processed, download, delete_raw=False)
    assert downloaded == [entries[1].name]
    assert result is not None and result.passed
    assert all(t.exists() for t in tifs)
    assert process_fire(KEY, entries, out, processed, _no_download) is None


def test_convert_fire_no_crop_keeps_the_whole_image(raw, tmp_path):
    _, tifs = raw
    dest = tmp_path / "fire_1.h5"
    assert convert_fire(tifs, dest, KEY, full_image=True) == Crop(0, 0, HEIGHT, WIDTH)

    with h5py.File(dest, "r") as f:
        assert f["data"].dtype == np.float16
        assert f["data"].shape == (len(DATES), len(CHANNELS), HEIGHT, WIDTH)
        assert f["data"].compression == "gzip"
        assert list(f.attrs["crop_offset"]) == [0, 0]
        assert list(f.attrs["crop_shape"]) == [HEIGHT, WIDTH]
        assert list(f.attrs["source_shape"]) == [HEIGHT, WIDTH]
        assert list(f.attrs["crop_geotransform"]) == list(f.attrs["geotransform"])
        np.testing.assert_array_equal(f["data"][2], _day(2).astype(np.float16))


def test_no_crop_file_has_the_same_format_as_a_cropped_file(raw, tmp_path):
    _, tifs = raw
    cropped, full = tmp_path / "cropped.h5", tmp_path / "full.h5"
    convert_fire(tifs, cropped, KEY)
    convert_fire(tifs, full, KEY, full_image=True)

    with h5py.File(cropped, "r") as a, h5py.File(full, "r") as b:
        assert list(a.keys()) == list(b.keys())
        assert sorted(a.attrs) == sorted(b.attrs)
        assert a["data"].dtype == b["data"].dtype
        assert a["data"].shape[:2] == b["data"].shape[:2]
        assert a["data"].compression_opts == b["data"].compression_opts
        for name in ("dates", "channels", "layout", "fire", "year", "n_days", "crs"):
            assert np.array_equal(a.attrs[name], b.attrs[name])
        row, col = (int(v) for v in a.attrs["crop_offset"])
        height, width = (int(v) for v in a.attrs["crop_shape"])
        np.testing.assert_array_equal(
            a["data"][1], b["data"][1, :, row : row + height, col : col + width]
        )


def test_check_covers_the_area_outside_the_crop(raw, tmp_path):
    _, tifs = raw
    dest = tmp_path / "fire_1.h5"
    convert_fire(tifs, dest, KEY, full_image=True)
    assert check_fire_hdf5(dest, tifs, KEY).passed
    with h5py.File(dest, "r+") as f:
        f["data"][0, 0, HEIGHT - 1, 0] += 100  # outside the crop of the fixture
    assert not check_fire_hdf5(dest, tifs, KEY).passed


def test_process_fire_no_crop_deletes_raw_after_check_and_resumes(raw, tmp_path):
    out, tifs = raw
    processed = tmp_path / "full"
    entries = _entries(tifs)
    result = process_fire(
        KEY, entries, out, processed, _no_download, delete_raw=True, full_image=True
    )
    assert result is not None and result.passed
    assert result.crop == Crop(0, 0, HEIGHT, WIDTH)
    assert is_converted(processed / "2019" / "fire_1.h5", len(DATES))
    assert not (out / KEY).exists()
    assert not list(processed.rglob("*.part"))

    resumed = process_fire(
        KEY, entries, out, processed, _no_download, delete_raw=True, full_image=True
    )
    assert resumed is None


def test_process_fire_no_crop_keeps_raw_when_check_fails(raw, tmp_path, monkeypatch):
    out, tifs = raw
    processed = tmp_path / "full"
    import scripts.forecasting.download_wildfirespreadts as module

    original = module.check_fire_hdf5

    def failing_check(path, tifs_, key):
        result = original(path, tifs_, key)
        result.errors.append("forced failure")
        return result

    monkeypatch.setattr(module, "check_fire_hdf5", failing_check)
    result = process_fire(
        KEY, _entries(tifs), out, processed, _no_download, delete_raw=True, full_image=True
    )
    assert result is not None and not result.passed
    assert all(t.exists() for t in tifs)
    assert not list(processed.rglob("*.h5*"))


def test_resolve_processed_defaults():
    assert resolve_processed(None, full_image=False) == Path("data/processed/wildfirespreadts")
    assert resolve_processed(None, full_image=True) == Path("data/processed/wildfirespreadts_full")
    assert resolve_processed(Path("elsewhere"), full_image=True) == Path("elsewhere")


def test_resolve_processed_refuses_to_mix_cropped_and_full_images():
    with pytest.raises(ValueError):
        resolve_processed(Path("data/processed/wildfirespreadts"), full_image=True)
    with pytest.raises(ValueError):
        resolve_processed(Path("data/processed/wildfirespreadts_full"), full_image=False)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--no-crop"],
        ["--to-hdf5", "--no-crop", "--processed", "data/processed/wildfirespreadts"],
    ],
)
def test_main_rejects_invalid_no_crop_options(arguments, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["download_wildfirespreadts.py", *arguments])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
