"""Forecast raster routes (I6 GeoTIFF -> grid / PNG), forecasts router of member 2.

The GeoTIFF is synthetic: one float band in EPSG:4326 with the GeoTIFF tags, as assumed in
backend/app/forecasts/raster.py until member 3 fixes the layout.
"""

import io
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, TiffImagePlugin

from backend.app.config import get_settings
from backend.app.forecasts import service as forecast_service
from backend.app.forecasts.raster import RasterError, coarse_grid, read_probability_geotiff
from backend.app.main import app

EXAMPLE_ID = "f91a3c7e-52d4-4b8f-a0e1-6c9d2b4f7e30"
EXAMPLE_RASTER = "forecasts/evt-0457_2024-07-19_prob.tif"
WEST, NORTH, STEP = 10.09477, 36.76905, 0.0035


def write_geotiff(path, values, epsg=4326, nodata=None, west=WEST, north=NORTH, step=STEP):
    ifd = TiffImagePlugin.ImageFileDirectory_v2()
    ifd[33550] = (step, step, 0.0)
    ifd.tagtype[33550] = 12  # DOUBLE
    ifd[33922] = (0.0, 0.0, 0.0, west, north, 0.0)
    ifd.tagtype[33922] = 12
    # GeoKeyDirectory: version 1.1.0, 3 keys: model type geographic, raster pixel-is-area, EPSG
    ifd[34735] = (1, 1, 0, 3, 1024, 0, 1, 2, 1025, 0, 1, 1, 2048, 0, 1, epsg)
    ifd.tagtype[34735] = 3  # SHORT
    if nodata is not None:
        ifd[42113] = str(nodata)
        ifd.tagtype[42113] = 2  # ASCII
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.asarray(values, dtype=np.float32)).save(path, tiffinfo=ifd)
    return path


def probabilities(rows=20, cols=16):
    r, c = np.mgrid[0:rows, 0:cols]
    return np.exp(-((r - rows / 2) ** 2 + (c - cols / 2) ** 2) / 20.0).astype(np.float32)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FORECASTS_DIR", str(tmp_path / "forecasts"))
    get_settings.cache_clear()
    forecast_service._service = None
    yield TestClient(app)
    forecast_service._service = None
    get_settings.cache_clear()


def test_reader_gives_values_and_wgs84_bounds(tmp_path):
    values = probabilities()
    raster = read_probability_geotiff(write_geotiff(tmp_path / "p.tif", values))
    assert raster.values.shape == (20, 16)
    assert np.allclose(raster.values, values)
    assert raster.west == pytest.approx(WEST) and raster.north == pytest.approx(NORTH)
    assert raster.south == pytest.approx(NORTH - 20 * STEP)
    assert raster.east == pytest.approx(WEST + 16 * STEP)


def test_nodata_cells_become_nan_and_are_ignored_by_the_grid(tmp_path):
    values = np.full((4, 4), 0.5, dtype=np.float32)
    values[0, :] = -9999
    raster = read_probability_geotiff(write_geotiff(tmp_path / "p.tif", values, nodata=-9999))
    assert np.isnan(raster.values[0]).all()
    grid = coarse_grid(raster, max_cells=2)["probabilities"]
    assert grid == [[0.5, 0.5], [0.5, 0.5]]


def test_other_crs_or_plain_tiff_is_refused(tmp_path):
    with pytest.raises(RasterError, match="EPSG:4326"):
        read_probability_geotiff(write_geotiff(tmp_path / "utm.tif", probabilities(), epsg=32611))
    plain = tmp_path / "plain.tif"
    Image.fromarray(probabilities()).save(plain)
    with pytest.raises(RasterError, match="GeoTIFF"):
        read_probability_geotiff(plain)


def test_example_forecast_without_raster_file_is_404(client):
    response = client.get(f"/forecasts/{EXAMPLE_ID}/grid")
    assert response.status_code == 404
    assert response.json() == {"detail": "forecast raster not available"}
    assert client.get("/forecasts/00000000-0000-0000-0000-000000000000/grid").status_code == 404


def test_grid_info_and_png_from_the_example_raster(client, tmp_path):
    write_geotiff(tmp_path / EXAMPLE_RASTER, probabilities())
    grid = client.get(f"/forecasts/{EXAMPLE_ID}/grid?max_cells=8").json()
    assert grid["bounds"] == [
        [pytest.approx(NORTH - 20 * STEP), pytest.approx(WEST)],
        [pytest.approx(NORTH), pytest.approx(WEST + 16 * STEP)],
    ]
    assert len(grid["probabilities"]) == 8 and len(grid["probabilities"][0]) == 8
    assert max(max(row) for row in grid["probabilities"]) <= 1.0

    info = client.get(f"/forecasts/{EXAMPLE_ID}/raster").json()
    assert info["crs"] == "EPSG:4326"
    assert (info["width"], info["height"], info["valid_cells"]) == (16, 20, 320)
    assert info["max"] == pytest.approx(1.0)

    png = client.get(f"/forecasts/{EXAMPLE_ID}/raster.png")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert len(png.headers["x-bounds"].split(",")) == 4
    image = Image.open(io.BytesIO(png.content))
    assert image.mode == "RGBA" and image.size == (16, 20)
    alpha = np.asarray(image)[..., 3]
    assert alpha[0, 0] == 0 and alpha[10, 8] > 0  # transparent below the first legend bin


def test_unsupported_raster_is_422(client, tmp_path):
    write_geotiff(tmp_path / EXAMPLE_RASTER, probabilities(), epsg=32611)
    response = client.get(f"/forecasts/{EXAMPLE_ID}/grid")
    assert response.status_code == 422
    assert "EPSG" in response.json()["detail"]


def test_forecast_records_are_loaded_from_the_forecasts_directory(client, tmp_path):
    record = json.loads((get_settings().contracts_dir / "examples" / "forecast.json").read_text())
    record.update(
        forecast_id="2b1f7c9e-0d3a-4e5b-8c6d-7f8091a2b3c4",
        fire_event_id="evt-test",
        raster="forecasts/evt-test.tif",
    )
    (tmp_path / "forecasts").mkdir()
    (tmp_path / "forecasts" / "evt-test.json").write_text(json.dumps(record), encoding="utf-8")
    write_geotiff(tmp_path / "forecasts" / "evt-test.tif", probabilities(6, 6))
    ids = {f["forecast_id"] for f in client.get("/forecasts").json()}
    assert ids == {EXAMPLE_ID, record["forecast_id"]}
    grid = client.get(f"/forecasts/{record['forecast_id']}/grid").json()
    assert len(grid["probabilities"]) == 6
