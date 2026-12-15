import json
import math
from dataclasses import asdict
from datetime import date
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
h5py = pytest.importorskip("h5py")
rasterio = pytest.importorskip("rasterio")
from PIL import Image  # noqa: E402
from pyproj import Transformer  # noqa: E402
from rasterio.crs import CRS  # noqa: E402

from emberwatch.common.contracts import Forecast  # noqa: E402
from emberwatch.forecasting.data.datacube import (  # noqa: E402
    WSTS_ACTIVE_FIRE,
    WSTS_CHANNELS,
    WSTS_LAND_COVER,
    WstsStats,
    wsts_layout,
)
from emberwatch.forecasting.inference import save_checkpoint  # noqa: E402
from emberwatch.forecasting.train_wildfirespreadts import build_model  # noqa: E402
from scripts.forecasting.export_forecast import (  # noqa: E402
    export_forecast,
    load_checkpoint,
    predict_probability,
    read_fire_grid,
)

N_BANDS = len(WSTS_CHANNELS)
HEIGHT, WIDTH = 13, 20  # not multiples of 8: the model input is padded and must be cropped back
ORIGIN_X, ORIGIN_Y, CELL = 500_000.0, 4_500_000.0, 375.0
DAYS = [f"2021-08-{d:02d}" for d in range(1, 9)]
SCHEMA = Path(__file__).parents[2] / "contracts" / "forecast.schema.json"


def _config(architecture: str, input_days: int) -> dict:
    return {
        "data": {
            "wildfirespreadts": {
                "input_days": input_days,
                "feature_set": "vegetation",
                "drop_channels": [17],
                "pad_multiple": 8,
            }
        },
        "model": {
            "name": f"{architecture}-spread",
            "architecture": architecture,
            "convlstm": {
                "base_channels": 4,
                "hidden_channels": 4,
                "num_layers": 1,
                "kernel_size": 3,
            },
            "unet": {"base_channels": 4, "depth": 2, "dropout": 0.0},
        },
    }


@pytest.fixture
def fire(tmp_path) -> Path:
    rng = np.random.default_rng(0)
    data = rng.normal(size=(len(DAYS), N_BANDS, HEIGHT, WIDTH)).astype(np.float16)
    data[:, WSTS_ACTIVE_FIRE] = np.nan
    data[2:, WSTS_ACTIVE_FIRE, 5:7, 8:10] = 1230.0
    data[:, WSTS_LAND_COVER] = 3
    path = tmp_path / "fires" / "fire_42.h5"
    path.parent.mkdir()
    with h5py.File(path, "w") as f:
        f.create_dataset("data", data=data)
        f.attrs["fire"] = "fire_42"
        f.attrs["dates"] = DAYS
        f.attrs["crs"] = CRS.from_epsg(32610).to_wkt()
        f.attrs["geotransform"] = [ORIGIN_X, CELL, 0.0, ORIGIN_Y, 0.0, -CELL]
        f.attrs["crop_geotransform"] = [ORIGIN_X, CELL, 0.0, ORIGIN_Y, 0.0, -CELL]
    return path


def _checkpoint(
    tmp_path: Path,
    architecture: str = "convlstm",
    input_days: int = 3,
    temperature: float | None = None,
    bias: float = 0.0,
) -> Path:
    torch.manual_seed(0)
    config = _config(architecture, input_days)
    layout = wsts_layout("vegetation", [17])
    model = build_model(config, len(layout.names))
    stats = WstsStats([0.0] * N_BANDS, [1.0] * N_BANDS, [2018], 0)
    extra = {} if temperature is None else {"temperature": temperature, "bias": bias}
    return save_checkpoint(
        tmp_path / f"{architecture}_test.pt",
        model,
        config,
        epoch=1,
        stats=asdict(stats),
        **extra,
    )


@pytest.fixture
def exported(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path)
    tif, record = export_forecast(checkpoint, fire, date(2021, 8, 6), tmp_path / "out")
    return tif, record, tmp_path / "out"


def test_json_is_valid_against_the_contract(exported):
    jsonschema = pytest.importorskip("jsonschema")
    _, record_path, _ = exported
    record = json.loads(record_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(
        json.loads(SCHEMA.read_text(encoding="utf-8")),
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    ).validate(record)
    Forecast.model_validate(record)
    assert record["crs"] == "EPSG:4326"
    assert record["resolution_m"] == 375
    assert record["calibrated"] is False
    assert record["model"] == "convlstm-spread@convlstm_test"
    assert record["fire_event_id"] == "fire_42"
    assert record["issued_for"] == "2021-08-06"
    assert record["input_days"] == 3


def test_file_names_follow_the_contract_and_the_json_points_at_the_raster(exported):
    tif, record_path, out = exported
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["raster"] == "forecasts/fire_42_2021-08-06_prob.tif"
    assert out / record["raster"] == tif
    assert tif.is_file()


def test_geotiff_layout(exported):
    tif, _, _ = exported
    with rasterio.open(tif) as src:
        assert src.count == 1
        assert src.dtypes == ("float32",)
        assert src.crs.to_epsg() == 4326
        assert np.isnan(src.nodata)
        assert src.profile.get("compress") is None
        assert src.profile["tiled"] is False
        # north-up: no rotation, rows go south
        assert src.transform.b == 0 and src.transform.d == 0 and src.transform.e < 0
        values = src.read(1)
    finite = values[np.isfinite(values)]
    assert finite.size > 0
    assert finite.min() >= 0.0 and finite.max() <= 1.0


def test_geotiff_tags_read_by_the_backend_reader(exported):
    """The tags backend/app/forecasts/raster.py needs: scale, tiepoint, EPSG key, nodata."""
    tif, _, _ = exported
    with Image.open(tif) as image:
        tags = image.tag_v2
        assert image.mode == "F"
        assert tags.get(259) == 1  # no compression
        assert 322 not in tags  # striped, not tiled
        assert 33550 in tags and 33922 in tags
        assert math.isnan(float(str(tags[42113]).strip("\x00")))  # GDAL_NODATA
        geokeys = list(tags[34735])
        epsg = [
            geokeys[i + 3]
            for i in range(4, 4 + 4 * geokeys[3], 4)
            if geokeys[i] == 2048 and geokeys[i + 1] == 0
        ]
        assert epsg == [4326]


def test_raster_opens_with_the_backend_reader(exported):
    raster = pytest.importorskip("backend.app.forecasts.raster")
    tif, _, _ = exported
    result = raster.read_probability_geotiff(tif)
    assert result.epsg == 4326
    assert np.nanmin(result.values) >= 0.0 and np.nanmax(result.values) <= 1.0
    assert raster.coarse_grid(result)["probabilities"]


def test_bounds_cover_the_source_footprint(exported):
    tif, _, _ = exported
    to_wgs84 = Transformer.from_crs(32610, 4326, always_xy=True)
    lon_a, lat_a = to_wgs84.transform(ORIGIN_X, ORIGIN_Y)
    lon_b, lat_b = to_wgs84.transform(ORIGIN_X + WIDTH * CELL, ORIGIN_Y - HEIGHT * CELL)
    with rasterio.open(tif) as src:
        left, bottom, right, top = src.bounds
    margin = 0.01  # one output cell is about 0.004 degrees
    assert left <= min(lon_a, lon_b) + margin and right >= max(lon_a, lon_b) - margin
    assert bottom <= min(lat_a, lat_b) + margin and top >= max(lat_a, lat_b) - margin
    assert right - left < 0.2 and top - bottom < 0.2  # a 7.5 km x 5 km fire, not a country


def test_export_is_reproducible(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path)
    tif_a, json_a = export_forecast(checkpoint, fire, date(2021, 8, 6), tmp_path / "a")
    tif_b, json_b = export_forecast(checkpoint, fire, date(2021, 8, 6), tmp_path / "b")
    assert json_a.read_text() == json_b.read_text()
    with rasterio.open(tif_a) as a, rasterio.open(tif_b) as b:
        np.testing.assert_array_equal(a.read(1), b.read(1))


def test_prediction_depends_on_the_day(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path)
    tif_a, _ = export_forecast(checkpoint, fire, date(2021, 8, 5), tmp_path / "out")
    tif_b, _ = export_forecast(checkpoint, fire, date(2021, 8, 7), tmp_path / "out")
    with rasterio.open(tif_a) as a, rasterio.open(tif_b) as b:
        assert not np.array_equal(a.read(1), b.read(1), equal_nan=True)


def test_unet_uses_the_last_day_only(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path, "unet", input_days=1)
    tif, record = export_forecast(checkpoint, fire, date(2021, 8, 6), tmp_path / "out")
    assert json.loads(record.read_text())["model"] == "unet-spread@unet_test"
    with rasterio.open(tif) as src:
        assert np.isfinite(src.read(1)).any()


def test_input_days_default_to_the_checkpoint(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path, input_days=2)
    _, record = export_forecast(checkpoint, fire, date(2021, 8, 6), tmp_path / "out")
    assert json.loads(record.read_text())["input_days"] == 2


def test_input_days_other_than_the_checkpoint_are_rejected(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path, input_days=3)
    with pytest.raises(ValueError, match="trained with 3"):
        export_forecast(checkpoint, fire, date(2021, 8, 6), tmp_path / "out", input_days=5)


def test_day_outside_the_file_is_rejected(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path)
    with pytest.raises(ValueError, match="not a day of"):
        export_forecast(checkpoint, fire, date(2021, 9, 1), tmp_path / "out")


def test_day_without_enough_input_days_is_rejected(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path, input_days=3)
    with pytest.raises(ValueError, match="3 are needed"):
        export_forecast(checkpoint, fire, date(2021, 8, 3), tmp_path / "out")


def test_fire_grid_reads_the_georeference(fire):
    grid = read_fire_grid(fire)
    assert grid.fire_event_id == "fire_42"
    assert grid.crs.to_epsg() == 32610
    assert grid.resolution_m == CELL
    assert grid.dates[0] == date(2021, 8, 1) and len(grid.dates) == len(DAYS)


def test_checkpoint_with_a_temperature_exports_a_calibrated_record(tmp_path, fire):
    jsonschema = pytest.importorskip("jsonschema")
    checkpoint = _checkpoint(tmp_path, temperature=2.5)
    _, record_path = export_forecast(checkpoint, fire, date(2021, 8, 6), tmp_path / "out")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["calibrated"] is True
    jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8"))).validate(record)
    Forecast.model_validate(record)


def test_temperature_and_bias_are_applied_to_the_logits(tmp_path, fire):
    checkpoint = _checkpoint(tmp_path, temperature=3.0, bias=-2.0)
    device = torch.device("cpu")
    model, config, stats, calibration = load_checkpoint(checkpoint, device)
    assert calibration == (3.0, -2.0)
    grid = read_fire_grid(fire)
    args = (model, config, stats, fire, grid, date(2021, 8, 6), 3, device)
    raw = predict_probability(*args).astype(np.float64)
    calibrated = predict_probability(*args, calibration=calibration).astype(np.float64)
    logits = np.log(raw / (1 - raw))
    np.testing.assert_allclose(calibrated, 1 / (1 + np.exp(-(logits / 3.0 - 2.0))), atol=1e-5)
    assert not np.allclose(calibrated, raw)


def test_checkpoint_without_temperature_stays_uncalibrated(tmp_path):
    _, _, _, calibration = load_checkpoint(_checkpoint(tmp_path), torch.device("cpu"))
    assert calibration is None
