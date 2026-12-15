"""Download the Copernicus GLO-30 DEM tiles that cover every camera of cameras.json.

Source: Copernicus DEM GLO-30 (30 m), AWS Open Data bucket `copernicus-dem-30m`
(free licence, attribution required: "Copernicus DEM GLO-30, (c) DLR e.V. 2010-2014 and
(c) Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union
and ESA").

The tile list is the bounding box of the cameras extended by --margin-km. Tiles are written
to --out (default data/raw/dem). A finished file is checked against the size announced by the
server (and the MD5 ETag when the object was uploaded in one part); an interrupted download
is resumed from its `.part` file. Tiles that do not exist on the server (open sea) are
listed in <out>/ocean_tiles.txt and read as sea level by `emberwatch.geolocation.dem`.

Examples:
    python scripts/geolocation/download_dem.py --dry-run
    python scripts/geolocation/download_dem.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from emberwatch.geolocation.dem import tile_name

BASE_URL = "https://copernicus-dem-30m.s3.amazonaws.com"
CAMERAS = Path(__file__).resolve().parents[2] / "src/emberwatch/geolocation/cameras.json"
DEFAULT_OUT = Path(__file__).resolve().parents[2] / "data/raw/dem"
CHUNK = 1 << 20
KM_PER_DEG_LAT = 111.32


def required_tiles(cameras_path: Path, margin_km: float) -> list[tuple[int, int]]:
    """South-west corners (lat, lon) of the 1-degree tiles covering the cameras plus a margin."""
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))["cameras"].values()
    lats = [c["lat"] for c in cameras]
    lons = [c["lon"] for c in cameras]
    dlat = margin_km / KM_PER_DEG_LAT
    dlon = margin_km / (KM_PER_DEG_LAT * math.cos(math.radians(max(abs(v) for v in lats))))
    lat_range = range(math.floor(min(lats) - dlat), math.floor(max(lats) + dlat) + 1)
    lon_range = range(math.floor(min(lons) - dlon), math.floor(max(lons) + dlon) + 1)
    return [(lat, lon) for lat in lat_range for lon in lon_range]


def tile_url(lat: int, lon: int) -> str:
    name = tile_name(lat, lon)
    return f"{BASE_URL}/{name}/{name}.tif"


def _head(url: str) -> tuple[int, str] | None:
    """(size in bytes, ETag) of the object, or None when it does not exist."""
    try:
        with urlopen(Request(url, method="HEAD"), timeout=60) as response:
            return int(response.headers["Content-Length"]), response.headers["ETag"].strip('"')
    except HTTPError as error:
        if error.code in (403, 404):
            return None
        raise


def _md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        while block := handle.read(CHUNK):
            digest.update(block)
    return digest.hexdigest()


def _is_valid(path: Path, size: int, etag: str) -> bool:
    if not path.is_file() or path.stat().st_size != size:
        return False
    return "-" in etag or _md5(path) == etag  # multipart ETags are not an MD5


def download(url: str, target: Path, size: int, etag: str) -> None:
    """Download `url` to `target`, resuming `target.part` when it exists."""
    part = target.with_suffix(".tif.part")
    done = part.stat().st_size if part.exists() else 0
    if done > size:
        part.unlink()
        done = 0
    headers = {"Range": f"bytes={done}-"} if done else {}
    with urlopen(Request(url, headers=headers), timeout=60) as response:
        mode = "ab" if done and response.status == 206 else "wb"
        with part.open(mode) as handle:
            while block := response.read(CHUNK):
                handle.write(block)
    if not _is_valid(part, size, etag):
        part.unlink()
        raise OSError(f"{target.name}: size or checksum mismatch, download discarded")
    part.replace(target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cameras", type=Path, default=CAMERAS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--margin-km", type=float, default=60.0)
    parser.add_argument("--dry-run", action="store_true", help="list tiles and sizes only")
    args = parser.parse_args(argv)

    tiles = required_tiles(args.cameras, args.margin_km)
    args.out.mkdir(parents=True, exist_ok=True)
    ocean_file = args.out / "ocean_tiles.txt"
    ocean = set(ocean_file.read_text().split()) if ocean_file.exists() else set()
    print(f"{len(tiles)} tiles for margin {args.margin_km:g} km")

    failures = 0
    for lat, lon in tiles:
        name = tile_name(lat, lon)
        target = args.out / f"{name}.tif"
        try:
            info = _head(tile_url(lat, lon))
            if info is None:
                ocean.add(name)
                print(f"{name}: not on the server (open sea)")
                continue
            size, etag = info
            if _is_valid(target, size, etag):
                print(f"{name}: already complete ({size / 1e6:.1f} MB)")
            elif args.dry_run:
                print(f"{name}: to download ({size / 1e6:.1f} MB)")
            else:
                print(f"{name}: downloading {size / 1e6:.1f} MB")
                download(tile_url(lat, lon), target, size, etag)
        except (URLError, OSError) as error:
            failures += 1
            print(f"{name}: FAILED ({error})", file=sys.stderr)
    if not args.dry_run:
        ocean_file.write_text("\n".join(sorted(ocean)) + "\n" if ocean else "")
    print(f"done, {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
