"""Digital elevation models: bilinear sampling of GeoTIFF tiles (Copernicus GLO-30)."""

from __future__ import annotations

import math
import os
from collections import OrderedDict
from pathlib import Path
from typing import Protocol

import numpy as np

DEM_DIR_ENV = "EMBERWATCH_DEM_DIR"
DEFAULT_DEM_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "dem"
OCEAN_TILES_FILE = "ocean_tiles.txt"
MAX_CACHED_TILES = 6


class Dem(Protocol):
    def elevation(self, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        """Elevation above sea level (m) at WGS84 points, NaN where the DEM has no data."""
        ...


def tile_name(lat: int, lon: int) -> str:
    """Copernicus GLO-30 tile id of the 1-degree tile whose south-west corner is (lat, lon)."""
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"


class GridDem:
    """Regular lat/lon grid, row 0 on the north edge, with bilinear interpolation.

    `west` and `north` are the outer edges of the grid and `res_x`, `res_y` the pixel sizes
    in degrees. Values are pixel-centre samples; between the outer edge and the first centre
    the nearest row or column is used.
    """

    def __init__(
        self, values: np.ndarray, west: float, north: float, res_x: float, res_y: float
    ) -> None:
        if values.ndim != 2 or min(values.shape) < 2:
            raise ValueError("values must be a 2D array of at least 2 x 2")
        self.values = values.astype(np.float64, copy=False)
        self.west, self.north = west, north
        self.res_x, self.res_y = res_x, res_y
        self.east = west + res_x * values.shape[1]
        self.south = north - res_y * values.shape[0]

    def elevation(self, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        lat = np.asarray(lat, dtype=np.float64)
        lon = np.asarray(lon, dtype=np.float64)
        rows_n, cols_n = self.values.shape
        inside = (lat >= self.south) & (lat <= self.north) & (lon >= self.west) & (lon <= self.east)
        row = np.clip((self.north - lat) / self.res_y - 0.5, 0, rows_n - 1)
        col = np.clip((lon - self.west) / self.res_x - 0.5, 0, cols_n - 1)
        r0 = np.minimum(np.floor(row).astype(int), rows_n - 2)
        c0 = np.minimum(np.floor(col).astype(int), cols_n - 2)
        fr, fc = row - r0, col - c0
        v = self.values
        top = v[r0, c0] * (1 - fc) + v[r0, c0 + 1] * fc
        bottom = v[r0 + 1, c0] * (1 - fc) + v[r0 + 1, c0 + 1] * fc
        return np.where(inside, top * (1 - fr) + bottom * fr, np.nan)


class TileDem:
    """DEM made of 1-degree GLO-30 GeoTIFF tiles in one folder (see download_dem.py).

    Tiles listed in `ocean_tiles.txt` do not exist upstream (open sea) and read as 0 m. Any
    other missing tile reads as NaN.
    """

    def __init__(self, directory: str | os.PathLike[str]) -> None:
        self.directory = Path(directory)
        ocean_file = self.directory / OCEAN_TILES_FILE
        self._ocean = set(ocean_file.read_text().split()) if ocean_file.is_file() else set()
        self._cache: OrderedDict[tuple[int, int], GridDem | None] = OrderedDict()

    def _tile(self, lat: int, lon: int) -> GridDem | None:
        key = (lat, lon)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        name = tile_name(lat, lon)
        path = self.directory / f"{name}.tif"
        tile: GridDem | None = None
        if path.is_file():
            import rasterio

            with rasterio.open(path) as src:
                values = src.read(1).astype(np.float32)
                if src.nodata is not None:
                    values[values == src.nodata] = np.nan
                t = src.transform
                tile = GridDem(values, t.c, t.f, t.a, -t.e)
        elif name in self._ocean:
            zeros = np.zeros((2, 2))
            tile = GridDem(zeros, lon, lat + 1, 0.5, 0.5)
        self._cache[key] = tile
        while len(self._cache) > MAX_CACHED_TILES:
            self._cache.popitem(last=False)
        return tile

    def elevation(self, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        lat = np.asarray(lat, dtype=np.float64)
        lon = np.asarray(lon, dtype=np.float64)
        out = np.full(lat.shape, np.nan)
        lat_i = np.floor(lat).astype(int)
        lon_i = np.floor(lon).astype(int)
        for la, lo in {(int(a), int(b)) for a, b in zip(lat_i.ravel(), lon_i.ravel(), strict=True)}:
            tile = self._tile(la, lo)
            if tile is None:
                continue
            mask = (lat_i == la) & (lon_i == lo)
            out[mask] = tile.elevation(lat[mask], lon[mask])
        return out

    def has_data(self, lat: float, lon: float) -> bool:
        """True when the tile around (lat, lon) is on disk or known to be open sea."""
        return self._tile(math.floor(lat), math.floor(lon)) is not None


_default_dems: dict[Path, TileDem] = {}


def default_dem() -> TileDem:
    """DEM folder from $EMBERWATCH_DEM_DIR, else `data/raw/dem` of the repository."""
    path = Path(os.environ.get(DEM_DIR_ENV, DEFAULT_DEM_DIR))
    if path not in _default_dems:
        _default_dems[path] = TileDem(path)
    return _default_dems[path]
