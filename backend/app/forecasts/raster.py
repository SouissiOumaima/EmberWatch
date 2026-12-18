"""Read the probability GeoTIFF of a forecast (I6) and turn it into map-ready products.

The I6 contract fixes the JSON record (`Forecast`: `raster`, `crs`, `resolution_m`); the
GeoTIFF layout is the one written by member 3's export (`scripts/forecasting/export_forecast.py`,
M6 chapter of the report, section 7): one float32 band of probabilities in [0, 1], north-up,
uncompressed, in EPSG:4326, NaN where there is no value. The reader uses the GeoTIFF tags
ModelPixelScale (33550) and ModelTiepoint (33922), and also accepts a GDAL_NODATA tag (42113).
Only Pillow is needed (no GDAL / rasterio in the backend image).

Two products: a coarse grid (`{"bounds", "probabilities"}`, the format the frontend map layer
already draws) and a colour PNG with transparent cells below the first legend bin.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

MODEL_PIXEL_SCALE = 33550
MODEL_TIEPOINT = 33922
GEO_KEY_DIRECTORY = 34735
GDAL_NODATA = 42113
GEOGRAPHIC_TYPE_KEY = 2048
PROJECTED_CS_TYPE_KEY = 3072
SUPPORTED_EPSG = 4326

# Same bins as frontend/src/utils/probability.js (legend of the map layer).
PROBABILITY_BINS = (
    (0.05, (0xFE, 0xE0, 0x8B)),
    (0.2, (0xFD, 0xAE, 0x61)),
    (0.4, (0xF4, 0x6D, 0x43)),
    (0.6, (0xD7, 0x30, 0x27)),
    (0.8, (0xA5, 0x00, 0x26)),
)


class RasterError(ValueError):
    """The file is not a probability GeoTIFF this reader supports."""


@dataclass(frozen=True)
class ProbabilityRaster:
    values: np.ndarray  # float32, rows from north to south, NaN where there is no value
    south: float
    west: float
    north: float
    east: float
    epsg: int

    @property
    def bounds(self) -> list[list[float]]:
        """Leaflet order: [[south, west], [north, east]]."""
        return [[self.south, self.west], [self.north, self.east]]


def _epsg(geokeys) -> int | None:
    if not geokeys or len(geokeys) < 4:
        return None
    keys = list(geokeys)
    for i in range(4, 4 + 4 * int(keys[3]), 4):
        key, location, _count, value = keys[i : i + 4]
        if key in (GEOGRAPHIC_TYPE_KEY, PROJECTED_CS_TYPE_KEY) and location == 0:
            return int(value)
    return None


def read_probability_geotiff(path: str | Path) -> ProbabilityRaster:
    """Values and WGS84 bounds of a one-band, north-up, EPSG:4326 GeoTIFF."""
    from PIL import Image

    try:
        with Image.open(path) as image:
            tags = image.tag_v2
            scale = tags.get(MODEL_PIXEL_SCALE)
            tiepoint = tags.get(MODEL_TIEPOINT)
            epsg = _epsg(tags.get(GEO_KEY_DIRECTORY))
            nodata = tags.get(GDAL_NODATA)
            if getattr(image, "n_frames", 1) > 1 or image.mode not in ("F", "L", "I", "I;16"):
                raise RasterError(f"expected one band of probabilities, got mode {image.mode}")
            values = np.asarray(image, dtype=np.float32).copy()
    except (OSError, SyntaxError) as error:
        raise RasterError(f"cannot read {path} as a TIFF") from error
    if scale is None or tiepoint is None:
        raise RasterError("missing ModelPixelScale / ModelTiepoint tags (not a GeoTIFF)")
    if epsg != SUPPORTED_EPSG:
        raise RasterError(f"only EPSG:{SUPPORTED_EPSG} rasters are supported, got EPSG:{epsg}")
    sx, sy = float(scale[0]), float(scale[1])
    i, j, _k, x, y, _z = (float(v) for v in tiepoint[:6])
    if sx <= 0 or sy <= 0:
        raise RasterError("pixel scale must be positive (north-up raster)")
    if nodata is not None:
        try:
            nodata_value = float(str(nodata).strip().strip("\x00"))
        except ValueError:
            nodata_value = None
        if nodata_value is not None and not math.isnan(nodata_value):
            values[values == nodata_value] = np.nan
    height, width = values.shape
    west = x - i * sx
    north = y + j * sy
    return ProbabilityRaster(
        values=values,
        south=north - height * sy,
        west=west,
        north=north,
        east=west + width * sx,
        epsg=epsg,
    )


def coarse_grid(raster: ProbabilityRaster, max_cells: int = 64) -> dict:
    """Block means (NaN ignored) on at most max_cells x max_cells cells, same bounds.

    Cells without any value are 0 (the map layer draws nothing below the first bin).
    """
    values = raster.values
    height, width = values.shape
    rows, cols = min(height, max_cells), min(width, max_cells)
    r_edges = np.linspace(0, height, rows + 1).round().astype(int)
    c_edges = np.linspace(0, width, cols + 1).round().astype(int)
    grid = []
    for r in range(rows):
        line = []
        for c in range(cols):
            block = values[r_edges[r] : r_edges[r + 1], c_edges[c] : c_edges[c + 1]]
            finite = block[np.isfinite(block)]
            line.append(round(float(finite.mean()), 3) if finite.size else 0.0)
        grid.append(line)
    return {"bounds": raster.bounds, "probabilities": grid}


def colour_png(raster: ProbabilityRaster) -> bytes:
    """RGBA PNG, one pixel per raster cell, colours of the legend bins, transparent below."""
    from PIL import Image

    values = np.nan_to_num(raster.values, nan=-1.0)
    rgba = np.zeros((*values.shape, 4), dtype=np.uint8)
    for low, colour in PROBABILITY_BINS:
        mask = values >= low
        rgba[mask, :3] = colour
        rgba[mask, 3] = 200
    buffer = io.BytesIO()
    Image.fromarray(rgba).save(buffer, format="PNG")
    return buffer.getvalue()


def summary(raster: ProbabilityRaster) -> dict:
    finite = raster.values[np.isfinite(raster.values)]
    height, width = raster.values.shape
    return {
        "bounds": raster.bounds,
        "crs": f"EPSG:{raster.epsg}",
        "width": width,
        "height": height,
        "min": round(float(finite.min()), 4) if finite.size else None,
        "max": round(float(finite.max()), 4) if finite.size else None,
        "valid_cells": int(finite.size),
    }
