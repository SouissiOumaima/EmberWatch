"""Fetch terrain and land cover windows for the Tunisia case study (no credentials needed).

- Copernicus DEM GLO-30 (30 m), open AWS bucket: https://registry.opendata.aws/copernicus-dem/
- ESA WorldCover 2021 v200 (10 m), open AWS bucket: https://registry.opendata.aws/esa-worldcover-vito/

Only the windows around the two fires are read (cloud-optimised GeoTIFF range requests).

Usage:
    python scripts/forecasting/download_tunisia_context.py --out data/raw/tunisia
"""

from __future__ import annotations

import argparse
from pathlib import Path

import rasterio
from rasterio.merge import merge

DEM_URL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{lat}_00_{lon}_00_DEM/"
    "Copernicus_DSM_COG_10_{lat}_00_{lon}_00_DEM.tif"
)
WORLDCOVER_URL = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
    "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
)

# name: (west, south, east, north)
AREAS = {
    "melloula_tabarka": (8.55, 36.65, 9.15, 37.10),
    "el_krib_siliana": (8.85, 36.15, 9.35, 36.55),
}
WORLDCOVER_TILES = {6: "N36E006", 9: "N36E009"}  # 3 x 3 degree tiles, keyed by west edge


def save_mosaic(urls: list[str], bounds: tuple[float, float, float, float], path: Path) -> None:
    sources = [rasterio.open(u) for u in urls]
    try:
        data, transform = merge(sources, bounds=bounds)
        profile = sources[0].profile | {
            "driver": "GTiff", "height": data.shape[1], "width": data.shape[2],
            "transform": transform, "compress": "deflate", "tiled": True,
        }  # fmt: skip
        profile.pop("blockxsize", None)
        profile.pop("blockysize", None)
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(data)
    finally:
        for s in sources:
            s.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/raw/tunisia"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    for name, (west, south, east, north) in AREAS.items():
        lons = [f"E{lon:03d}" for lon in range(int(west), int(east) + 1)]
        dem_urls = [DEM_URL.format(lat="N36", lon=lon) for lon in lons]
        save_mosaic(dem_urls, (west, south, east, north), args.out / f"copernicus_dem30_{name}.tif")
        wc_tiles = sorted({6 if west < 9 else 9, 6 if east <= 9 else 9})
        wc_urls = [WORLDCOVER_URL.format(tile=WORLDCOVER_TILES[t]) for t in wc_tiles]
        save_mosaic(wc_urls, (west, south, east, north), args.out / f"worldcover2021_{name}.tif")
        print(f"{name}: DEM and WorldCover saved")


if __name__ == "__main__":
    main()
