"""Export one next-day spread forecast (I6): probability GeoTIFF + JSON record.

Reads one WildfireSpreadTS fire (HDF5, UTM grid at 375 m), predicts the fire mask of the day
`--issued-for` from the `--input-days` days before it with a trained checkpoint, reprojects the
probabilities to EPSG:4326 and writes, under `--out`:

    forecasts/<fire_event_id>_<YYYY-MM-DD>_prob.tif    1 band float32, values 0-1, NaN nodata
    forecasts/<fire_event_id>_<YYYY-MM-DD>_forecast.json   record of contracts/forecast.schema.json

The GeoTIFF is north-up, uncompressed and striped, with the NaN nodata value tagged GDAL_NODATA,
the layout read by backend/app/forecasts/raster.py. The input encoding, statistics and padding
are those of the training run, read from the checkpoint. `issued_for` must be a day of the file:
the inputs are the days before it. If the checkpoint holds a `temperature` and a `bias` (see
calibrate_wildfirespreadts.py), the probability is sigmoid(logit / temperature + bias) and the
record says `calibrated: true`; otherwise the probabilities are the raw sigmoid outputs and
the record says `calibrated: false`.

Usage:
    python scripts/forecasting/export_forecast.py \
        --checkpoint models/forecasting/wildfirespreadts_quick.pt \
        --fire data/processed/wildfirespreadts_full/2021/fire_25410483.h5 \
        --issued-for 2021-08-15 --input-days 5 --out reports/forecasting/sample
"""

from __future__ import annotations

import argparse
import json
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import rasterio
import torch
from rasterio.crs import CRS
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject

from emberwatch.common.contracts import Forecast
from emberwatch.forecasting.calibration import apply_affine
from emberwatch.forecasting.data.datacube import (
    WildfireSpreadTSDataset,
    WstsStats,
    wsts_layout,
)
from emberwatch.forecasting.inference import resolve_device
from emberwatch.forecasting.train_wildfirespreadts import build_model, model_predict

OUTPUT_CRS = "EPSG:4326"
RASTER_DIR = "forecasts"


@dataclass(frozen=True)
class FireGrid:
    """Identity, dates and georeference of the array stored in a fire file."""

    fire_event_id: str
    dates: list[date]
    transform: Affine
    crs: CRS

    @property
    def resolution_m(self) -> float:
        return abs(self.transform.a)


def read_fire_grid(path: str | Path) -> FireGrid:
    with h5py.File(path, "r") as f:
        attrs = f.attrs
        dates = [
            date.fromisoformat(d.decode() if isinstance(d, bytes) else str(d))
            for d in attrs["dates"]
        ]
        gdal_transform = attrs["crop_geotransform"] if "crop_geotransform" in attrs else None
        if gdal_transform is None:
            gdal_transform = attrs["geotransform"]
        crs = attrs["crs"]
        fire = attrs["fire"] if "fire" in attrs else Path(path).stem
    return FireGrid(
        fire_event_id=fire.decode() if isinstance(fire, bytes) else str(fire),
        dates=dates,
        transform=Affine.from_gdal(*[float(v) for v in gdal_transform]),
        crs=CRS.from_wkt(crs.decode() if isinstance(crs, bytes) else str(crs)),
    )


def load_checkpoint(path: str | Path, device: torch.device):
    """Model in eval mode, configuration, channel statistics, (temperature, bias) or None."""
    checkpoint = torch.load(path, map_location=device, weights_only=True)
    config = checkpoint["config"]
    stats = WstsStats(**checkpoint["stats"])
    data_cfg = config["data"]["wildfirespreadts"]
    layout = wsts_layout(data_cfg["feature_set"], data_cfg.get("drop_channels", [17]))
    model = build_model(config, len(layout.names)).to(device)
    model.load_state_dict(checkpoint["model_state"])
    model.eval()
    temperature = checkpoint.get("temperature")
    calibration = None
    if temperature is not None:
        calibration = (float(temperature), float(checkpoint.get("bias", 0.0)))
    return model, config, stats, calibration


def predict_probability(
    model: torch.nn.Module,
    config: dict[str, Any],
    stats: WstsStats,
    fire_path: str | Path,
    grid: FireGrid,
    issued_for: date,
    input_days: int,
    device: torch.device,
    calibration: tuple[float, float] | None = None,
) -> np.ndarray:
    """Fire probability (H x W, float32) of `issued_for` on the grid of the fire file.

    `calibration` = (temperature, bias) gives calibrated probabilities.
    """
    if issued_for not in grid.dates:
        raise ValueError(
            f"{issued_for} is not a day of {fire_path} ({grid.dates[0]} to {grid.dates[-1]})"
        )
    target = grid.dates.index(issued_for)
    if target < input_days:
        raise ValueError(
            f"{issued_for} has only {target} day(s) before it, {input_days} are needed"
        )
    window = grid.dates[target - input_days : target + 1]
    if any((b - a).days != 1 for a, b in zip(window, window[1:], strict=False)):
        raise ValueError(f"the days before {issued_for} are not consecutive: {window}")

    data_cfg = config["data"]["wildfirespreadts"]
    layout = wsts_layout(data_cfg["feature_set"], data_cfg.get("drop_channels", [17]))
    dataset = WildfireSpreadTSDataset(
        [Path(fire_path)],
        layout,
        stats,
        input_days,
        pad_multiple=int(data_cfg.get("pad_multiple", 8)),
    )
    x, _, valid = dataset[dataset.windows.index((0, target))]
    architecture = config["model"]["architecture"]
    predict = model_predict(model, architecture, device)
    logits = predict(torch.from_numpy(x)[None])[0]
    probability = apply_affine(logits, *(calibration or (1.0, 0.0)))
    rows, cols = np.where(valid.any(axis=1))[0], np.where(valid.any(axis=0))[0]
    cropped = probability[rows[0] : rows[-1] + 1, cols[0] : cols[-1] + 1]
    return np.clip(cropped, 0.0, 1.0).astype(np.float32)


def reproject_to_wgs84(
    probability: np.ndarray, transform: Affine, crs: CRS
) -> tuple[np.ndarray, Affine]:
    """Bilinear resampling to a north-up EPSG:4326 grid; cells outside the source are NaN."""
    height, width = probability.shape
    left, top = transform.c, transform.f
    right, bottom = left + width * transform.a, top + height * transform.e
    dst_transform, dst_width, dst_height = calculate_default_transform(
        crs, OUTPUT_CRS, width, height, left, bottom, right, top
    )
    out = np.full((dst_height, dst_width), np.nan, dtype=np.float32)
    reproject(
        source=probability,
        destination=out,
        src_transform=transform,
        src_crs=crs,
        dst_transform=dst_transform,
        dst_crs=OUTPUT_CRS,
        resampling=Resampling.bilinear,
        dst_nodata=np.nan,
    )
    return np.clip(out, 0.0, 1.0), dst_transform


def write_probability_geotiff(
    path: str | Path, values: np.ndarray, transform: Affine, tags: dict[str, str]
) -> Path:
    """One float32 band, EPSG:4326, NaN nodata, uncompressed, striped."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=values.shape[0],
        width=values.shape[1],
        count=1,
        dtype="float32",
        crs=OUTPUT_CRS,
        transform=transform,
        nodata=np.nan,
        compress="none",
        tiled=False,
    ) as dst:
        dst.write(values.astype(np.float32), 1)
        dst.update_tags(**tags)
    return path


def build_record(
    grid: FireGrid,
    issued_for: date,
    input_days: int,
    raster: str,
    model_name: str,
    model_version: str,
    calibrated: bool = False,
) -> dict[str, Any]:
    """Forecast record of contracts/forecast.schema.json (checked by the `Forecast` model)."""
    model = f"{model_name}@{model_version}"
    forecast = Forecast(
        # Same inputs, same id: exporting twice does not create a second forecast.
        forecast_id=uuid.uuid5(uuid.NAMESPACE_URL, f"{grid.fire_event_id}/{issued_for}/{model}"),
        fire_event_id=grid.fire_event_id,
        issued_for=issued_for,
        input_days=input_days,
        raster=raster,
        crs=OUTPUT_CRS,
        resolution_m=grid.resolution_m,
        calibrated=calibrated,
        model=model,
    )
    return forecast.model_dump(mode="json")


def export_forecast(
    checkpoint: str | Path,
    fire_path: str | Path,
    issued_for: date,
    out_dir: str | Path,
    input_days: int | None = None,
    model_version: str | None = None,
    device: str = "cpu",
) -> tuple[Path, Path]:
    """Write the GeoTIFF and the JSON record; returns their paths."""
    torch_device = resolve_device(device)
    model, config, stats, calibration = load_checkpoint(checkpoint, torch_device)
    trained_days = int(config["data"]["wildfirespreadts"]["input_days"])
    input_days = trained_days if input_days is None else input_days
    if input_days != trained_days:
        raise ValueError(f"the checkpoint was trained with {trained_days} input days")

    grid = read_fire_grid(fire_path)
    probability = predict_probability(
        model, config, stats, fire_path, grid, issued_for, input_days, torch_device, calibration
    )
    values, transform = reproject_to_wgs84(probability, grid.transform, grid.crs)

    model_name = config["model"].get("name") or f"{config['model']['architecture']}-spread"
    model_version = model_version or Path(checkpoint).stem
    stem = f"{grid.fire_event_id}_{issued_for.isoformat()}"
    raster = f"{RASTER_DIR}/{stem}_prob.tif"
    tif = write_probability_geotiff(
        Path(out_dir) / raster,
        values,
        transform,
        {
            "fire_event_id": grid.fire_event_id,
            "issued_for": issued_for.isoformat(),
            "value": "probability_of_fire_next_day",
            "model": f"{model_name}@{model_version}",
        },
    )
    record = build_record(
        grid, issued_for, input_days, raster, model_name, model_version, calibration is not None
    )
    json_path = Path(out_dir) / RASTER_DIR / f"{stem}_forecast.json"
    json_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return tif, json_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--checkpoint", required=True, help="checkpoint of train_wildfirespreadts")
    parser.add_argument("--fire", required=True, help="WildfireSpreadTS HDF5 file of one fire")
    parser.add_argument("--issued-for", required=True, type=date.fromisoformat, help="YYYY-MM-DD")
    parser.add_argument(
        "--input-days", type=int, default=None, help="default: the value of the checkpoint"
    )
    parser.add_argument("--out", default=".", help="directory that receives forecasts/")
    parser.add_argument("--model-version", default=None, help="default: checkpoint file name")
    parser.add_argument("--device", default="cpu", help="cpu | cuda | auto")
    args = parser.parse_args()

    tif, json_path = export_forecast(
        args.checkpoint,
        args.fire,
        args.issued_for,
        args.out,
        args.input_days,
        args.model_version,
        args.device,
    )
    with rasterio.open(tif) as src:
        values = src.read(1)
        finite = values[np.isfinite(values)]
        print(f"{tif}: {src.width} x {src.height} cells, {src.crs}, {src.res[0]:.5f} deg")
        print(f"probability min {finite.min():.4f} mean {finite.mean():.4f} max {finite.max():.4f}")
    print(json_path)


if __name__ == "__main__":
    main()
