"""Download selected years of the WildfireSpreadTS dataset from Zenodo.

Source: https://doi.org/10.5281/zenodo.8006177 (CC BY 4.0)
The record is a single 48.4 GB zip with one GeoTIFF per fire and day:
`<year>/fire_<id>/<YYYY-MM-DD>.tif`. Compressed size per year: 2018 13.6 GB, 2019 5.2 GB,
2020 15.5 GB, 2021 14.0 GB.

Instead of downloading the whole archive, the script reads the zip central directory with
HTTP range requests and fetches only the files of the selected years (default: 2019, the
smallest). Each file is checked against its CRC-32. Files already present with the right size
are skipped, so an interrupted run can be restarted.

With --to-hdf5 the fires are processed one at a time: the GeoTIFFs of a fire are downloaded,
then written to one gzip-compressed float16 HDF5 file (days x 23 channels x H x W, cropped
around the active-fire detections of the event), which is read back and compared with the
GeoTIFFs. With --delete-raw the GeoTIFFs of that fire are removed once the check has passed,
so the disk never holds more than one fire in raw format. Fires whose HDF5 file already exists
are skipped.

With --no-crop each fire is stored as full images in data/processed/wildfirespreadts_full/, in
the same format and with the same attributes (crop_offset (0, 0)). The crop depends on the
detections of the whole event, future days included, so test metrics use these files. Cropped
and full-image files never share a folder.

Usage:
    python scripts/forecasting/download_wildfirespreadts.py --dry-run --all-years
    python scripts/forecasting/download_wildfirespreadts.py --years 2019 2020
    python scripts/forecasting/download_wildfirespreadts.py --years 2020 --to-hdf5 --delete-raw
    python scripts/forecasting/download_wildfirespreadts.py --years 2021 --to-hdf5 --no-crop
"""

from __future__ import annotations

import argparse
import http.client
import os
import re
import struct
import sys
import time
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
from tqdm import tqdm

ZENODO_RECORD = "8006177"
ARCHIVE_URL = f"https://zenodo.org/api/records/{ZENODO_RECORD}/files/WildfireSpreadTS.zip/content"
YEARS = (2018, 2019, 2020, 2021)
DEFAULT_YEARS = (2019,)
CROPPED_DIR = Path("data/processed/wildfirespreadts")
FULL_IMAGE_DIR = Path("data/processed/wildfirespreadts_full")

_EOCD = struct.Struct("<4sHHHHIIH")
_ZIP64_LOCATOR = struct.Struct("<4sIQI")
_ZIP64_EOCD = struct.Struct("<4sQHHIIQQQQ")
_CENTRAL_HEADER = struct.Struct("<4sHHHHHHIIIHHHHHII")
_LOCAL_HEADER_SIZE = 30
_EOCD_SIG = b"PK\x05\x06"
_ZIP64_LOCATOR_SIG = b"PK\x06\x07"
_ZIP64_EOCD_SIG = b"PK\x06\x06"
_CENTRAL_SIG = b"PK\x01\x02"
_LOCAL_SIG = b"PK\x03\x04"
_ZIP64_EXTRA_ID = 0x0001
_STORED, _DEFLATED = 0, 8

# Enough for the end record, a maximal comment and the zip64 records.
_TAIL_SIZE = 1 << 17
# Upper bound on the local header extra field, read together with the file data.
_LOCAL_EXTRA_MAX = 1024
_CHUNK_SIZE = 1 << 20
_RETRIES = 4
_TIMEOUT_S = 60
_USER_AGENT = "EmberWatch-data-download"

# HDF5 conversion. The last GeoTIFF band is the active-fire detection time (hhmm), NaN without
# detection; the crop covers the union of detections plus a margin, with a minimum size.
CROP_MARGIN = 32
MIN_CROP = 64
_FLOAT16_MAX = float(np.finfo(np.float16).max)
_GZIP_LEVEL = 4
_CHECK_DAYS = 3

T = TypeVar("T")


@dataclass(frozen=True)
class ZipEntry:
    name: str
    method: int
    compressed_size: int
    size: int
    header_offset: int
    crc32: int

    @property
    def is_dir(self) -> bool:
        return self.name.endswith("/")

    @property
    def year(self) -> int | None:
        first = self.name.split("/", 1)[0]
        return int(first) if first.isdigit() else None


@dataclass
class YearStats:
    fires: int = 0
    files: int = 0
    bytes: int = 0


def find_central_directory(tail: bytes, archive_size: int) -> tuple[int, int, int]:
    """Return (offset, size, number of entries) of the central directory.

    `tail` holds the last bytes of the archive. Zip64 end records are followed when the
    classic end record contains the 0xFFFF / 0xFFFFFFFF placeholders.
    """
    base = archive_size - len(tail)
    i = tail.rfind(_EOCD_SIG)
    if i < 0:
        raise ValueError("end of central directory not found")
    *_, count, cd_size, cd_offset, _ = _EOCD.unpack_from(tail, i)
    if count == 0xFFFF or 0xFFFFFFFF in (cd_size, cd_offset):
        j = i - _ZIP64_LOCATOR.size
        if j < 0 or tail[j : j + 4] != _ZIP64_LOCATOR_SIG:
            raise ValueError("zip64 end of central directory locator not found")
        _, _, zip64_offset, _ = _ZIP64_LOCATOR.unpack_from(tail, j)
        k = zip64_offset - base
        if k < 0 or tail[k : k + 4] != _ZIP64_EOCD_SIG:
            raise ValueError("zip64 end of central directory record not found")
        *_, count, cd_size, cd_offset = _ZIP64_EOCD.unpack_from(tail, k)
    return cd_offset, cd_size, count


def _zip64_values(extra: bytes) -> list[int]:
    pos = 0
    while pos + 4 <= len(extra):
        header_id, length = struct.unpack_from("<HH", extra, pos)
        if header_id == _ZIP64_EXTRA_ID:
            return list(struct.unpack_from(f"<{length // 8}Q", extra, pos + 4))
        pos += 4 + length
    return []


def parse_central_directory(data: bytes) -> list[ZipEntry]:
    entries = []
    pos = 0
    while pos < len(data) and data[pos : pos + 4] == _CENTRAL_SIG:
        fields = _CENTRAL_HEADER.unpack_from(data, pos)
        method, crc, csize, usize = fields[4], fields[7], fields[8], fields[9]
        name_len, extra_len, comment_len, offset = fields[10], fields[11], fields[12], fields[16]
        start = pos + _CENTRAL_HEADER.size
        name = data[start : start + name_len].decode("utf-8")
        # Zip64 values appear in this order, only for the fields set to 0xFFFFFFFF.
        zip64 = _zip64_values(data[start + name_len : start + name_len + extra_len])
        if usize == 0xFFFFFFFF:
            usize = zip64.pop(0)
        if csize == 0xFFFFFFFF:
            csize = zip64.pop(0)
        if offset == 0xFFFFFFFF:
            offset = zip64.pop(0)
        entries.append(ZipEntry(name, method, csize, usize, offset, crc))
        pos = start + name_len + extra_len + comment_len
    return entries


def select_year_entries(entries: Iterable[ZipEntry], years: Iterable[int]) -> list[ZipEntry]:
    """Files (no directories) of the given years, in archive order."""
    wanted = set(years)
    selected = [e for e in entries if not e.is_dir and e.year in wanted]
    return sorted(selected, key=lambda e: e.header_offset)


def summarize_years(entries: Iterable[ZipEntry]) -> dict[int, YearStats]:
    """Fires, files and compressed bytes per year."""
    stats: dict[int, YearStats] = {}
    fires: dict[int, set[str]] = {}
    for entry in entries:
        if entry.is_dir or entry.year is None:
            continue
        year_stats = stats.setdefault(entry.year, YearStats())
        year_stats.files += 1
        year_stats.bytes += entry.compressed_size
        parts = entry.name.split("/")
        if len(parts) > 2:
            fires.setdefault(entry.year, set()).add(parts[1])
    for year, names in fires.items():
        stats[year].fires = len(names)
    return dict(sorted(stats.items()))


def local_summary(out: Path, years: Iterable[int]) -> dict[int, YearStats]:
    """Fires, GeoTIFF files and bytes on disk per year."""
    stats = {}
    for year in sorted(years):
        tifs = list((out / str(year)).glob("*/*.tif"))
        stats[year] = YearStats(
            fires=len({p.parent.name for p in tifs}),
            files=len(tifs),
            bytes=sum(p.stat().st_size for p in tifs),
        )
    return stats


def local_data_offset(header: bytes) -> int:
    """Offset of the file data from the start of a local file header."""
    if header[:4] != _LOCAL_SIG:
        raise ValueError("local file header not found")
    name_len, extra_len = struct.unpack_from("<HH", header, 26)
    return _LOCAL_HEADER_SIZE + name_len + extra_len


def target_path(out: Path, entry: ZipEntry) -> Path:
    """Destination of an entry under `out`; rejects names escaping the output folder."""
    root = out.resolve()
    path = (root / entry.name).resolve()
    if root not in path.parents:
        raise ValueError(f"unsafe path in archive: {entry.name}")
    return path


def needs_download(entry: ZipEntry, out: Path) -> bool:
    path = target_path(out, entry)
    return not path.is_file() or path.stat().st_size != entry.size


def write_entry(chunks: Iterable[bytes], entry: ZipEntry, dest: Path) -> None:
    """Decompress the raw entry data into `dest`, checking size and CRC-32."""
    if entry.method == _DEFLATED:
        decompressor = zlib.decompressobj(-zlib.MAX_WBITS)
        decode: Callable[[bytes], bytes] = decompressor.decompress
    elif entry.method == _STORED:
        decompressor = None
        decode = bytes
    else:
        raise ValueError(f"{entry.name}: unsupported compression method {entry.method}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")
    crc, size = 0, 0
    try:
        with open(partial, "wb") as f:
            for chunk in chunks:
                data = decode(chunk)
                crc = zlib.crc32(data, crc)
                size += len(data)
                f.write(data)
            if decompressor is not None:
                data = decompressor.flush()
                crc = zlib.crc32(data, crc)
                size += len(data)
                f.write(data)
        if size != entry.size or crc != entry.crc32:
            raise ValueError(f"{entry.name}: size or CRC-32 mismatch")
        os.replace(partial, dest)
    finally:
        partial.unlink(missing_ok=True)


def _open_range(url: str, start: int, end: int) -> http.client.HTTPResponse:
    request = Request(url, headers={"Range": f"bytes={start}-{end}", "User-Agent": _USER_AGENT})
    response = urlopen(request, timeout=_TIMEOUT_S)
    if response.status != 206:
        response.close()
        raise RuntimeError(f"{url} does not support range requests (HTTP {response.status})")
    return response


def _read_exact(response: http.client.HTTPResponse, n: int) -> bytes:
    data = response.read(n)
    if len(data) != n:
        raise http.client.IncompleteRead(data, n - len(data))
    return data


def _iter_chunks(response: http.client.HTTPResponse, n: int) -> Iterator[bytes]:
    remaining = n
    while remaining:
        chunk = _read_exact(response, min(_CHUNK_SIZE, remaining))
        remaining -= len(chunk)
        yield chunk


def _retry_delay(retry_after: str | None, attempt: int) -> float:
    try:
        return float(retry_after)
    except (TypeError, ValueError):
        return float(2**attempt)


def _with_retries(fn: Callable[[], T]) -> T:
    for attempt in range(1, _RETRIES + 1):
        try:
            return fn()
        except HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == _RETRIES:
                raise
            delay = _retry_delay(e.headers.get("Retry-After"), attempt)
        except (URLError, http.client.IncompleteRead, ConnectionError, TimeoutError):
            if attempt == _RETRIES:
                raise
            delay = _retry_delay(None, attempt)
        print(f"  network error, retry {attempt}/{_RETRIES - 1} in {delay:.0f} s", file=sys.stderr)
        time.sleep(delay)
    raise AssertionError("unreachable")


def fetch_range(url: str, start: int, end: int) -> bytes:
    def fetch() -> bytes:
        with _open_range(url, start, end) as response:
            return _read_exact(response, end - start + 1)

    return _with_retries(fetch)


def remote_size(url: str) -> int:
    def fetch() -> int:
        with _open_range(url, 0, 0) as response:
            content_range = response.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes 0-0/(\d+)", content_range)
        if not match:
            raise RuntimeError(f"unexpected Content-Range: {content_range!r}")
        return int(match.group(1))

    return _with_retries(fetch)


def read_remote_entries(url: str) -> tuple[list[ZipEntry], int]:
    """Read the central directory of a remote zip; returns (entries, archive size)."""
    size = remote_size(url)
    tail_start = max(0, size - _TAIL_SIZE)
    tail = fetch_range(url, tail_start, size - 1)
    cd_offset, cd_size, count = find_central_directory(tail, size)
    if cd_offset >= tail_start:
        cd = tail[cd_offset - tail_start : cd_offset - tail_start + cd_size]
    else:
        cd = fetch_range(url, cd_offset, cd_offset + cd_size - 1)
    entries = parse_central_directory(cd)
    if len(entries) != count:
        raise ValueError(f"central directory lists {count} entries, parsed {len(entries)}")
    return entries, size


def download_entry(url: str, entry: ZipEntry, out: Path, archive_size: int, progress: tqdm) -> None:
    # One request covers the local header, the name, the extra field and the data.
    end = entry.header_offset + _LOCAL_HEADER_SIZE + len(entry.name.encode("utf-8"))
    end = min(archive_size, end + _LOCAL_EXTRA_MAX + entry.compressed_size) - 1

    def fetch() -> None:
        with _open_range(url, entry.header_offset, end) as response:
            header = _read_exact(response, _LOCAL_HEADER_SIZE)
            skip = local_data_offset(header) - _LOCAL_HEADER_SIZE
            if _LOCAL_HEADER_SIZE + skip + entry.compressed_size > end - entry.header_offset + 1:
                raise ValueError(f"{entry.name}: local extra field larger than expected")
            _read_exact(response, skip)
            chunks = _iter_chunks(response, entry.compressed_size)
            write_entry(chunks, entry, target_path(out, entry))

    _with_retries(fetch)
    progress.update(entry.compressed_size)


# --- HDF5 conversion -------------------------------------------------------------------------


@dataclass(frozen=True)
class Crop:
    row_off: int
    col_off: int
    height: int
    width: int


@dataclass
class FireCheck:
    fire: str
    days: int
    errors: list[str]
    crop: Crop | None = None
    source_shape: tuple[int, int] = (0, 0)
    raw_bytes: int = 0
    hdf5_bytes: int = 0
    days_compared: int = 0
    max_rel_error: float = 0.0

    @property
    def passed(self) -> bool:
        return not self.errors


def _span(lo: int, hi: int, size: int, margin: int, minimum: int) -> tuple[int, int]:
    """(start, length) covering [lo, hi] plus `margin`, at least `minimum`, inside [0, size)."""
    length = min(max(hi - lo + 1 + 2 * margin, minimum), size)
    start = (lo + hi + 1 - length) // 2
    return min(max(start, 0), size - length), length


def fire_crop(fire_mask: np.ndarray, margin: int = CROP_MARGIN, minimum: int = MIN_CROP) -> Crop:
    """Crop window centred on the detections of an H x W mask; whole image if there are none.

    The window is shifted, not shrunk, when it reaches the image border.
    """
    height, width = fire_mask.shape
    if not fire_mask.any():
        return Crop(0, 0, height, width)
    rows = np.flatnonzero(fire_mask.any(axis=1))
    cols = np.flatnonzero(fire_mask.any(axis=0))
    row_off, crop_h = _span(int(rows[0]), int(rows[-1]), height, margin, minimum)
    col_off, crop_w = _span(int(cols[0]), int(cols[-1]), width, margin, minimum)
    return Crop(row_off, col_off, crop_h, crop_w)


def to_float16(values: np.ndarray, name: str = "") -> np.ndarray:
    """Cast to float16, refusing finite values outside the float16 range."""
    finite = np.isfinite(values)
    if np.any(np.abs(values[finite]) > _FLOAT16_MAX):
        raise ValueError(f"{name}: values outside the float16 range")
    return values.astype(np.float16)


def fire_key(entry: ZipEntry) -> str | None:
    """`<year>/<fire folder>` of a GeoTIFF entry, None for other entries."""
    parts = entry.name.split("/")
    return "/".join(parts[:2]) if len(parts) == 3 and parts[2].endswith(".tif") else None


def group_by_fire(entries: Iterable[ZipEntry]) -> dict[str, list[ZipEntry]]:
    """GeoTIFF entries per fire, fires in archive order, days sorted by date."""
    fires: dict[str, list[ZipEntry]] = {}
    for entry in entries:
        key = fire_key(entry)
        if key is not None:
            fires.setdefault(key, []).append(entry)
    return {key: sorted(days, key=lambda e: e.name) for key, days in fires.items()}


def hdf5_path(processed: Path, key: str) -> Path:
    year, fire = key.split("/")
    return processed / year / f"{fire}.h5"


def is_converted(path: Path, n_days: int) -> bool:
    """True if `path` is a readable HDF5 file holding `n_days` days."""
    import h5py

    if not path.is_file():
        return False
    try:
        with h5py.File(path, "r") as f:
            return f["data"].shape[0] == n_days
    except (OSError, KeyError):
        return False


def _read_reference(tifs: list[Path]) -> dict:
    """Grid, channel names and union of detections of a fire; all days must share one grid."""
    import rasterio

    ref: dict = {}
    for tif in tifs:
        with rasterio.open(tif) as src:
            grid = (src.count, src.height, src.width, tuple(src.transform), src.crs)
            if not ref:
                ref = {
                    "grid": grid,
                    "channels": list(src.descriptions),
                    "transform": src.transform,
                    "crs": src.crs,
                    "union": np.zeros((src.height, src.width), dtype=bool),
                }
            elif grid != ref["grid"]:
                raise ValueError(f"{tif.name}: grid differs from {tifs[0].name}")
            ref["union"] |= np.nan_to_num(src.read(src.count)) > 0
    return ref


def crop_geotransform(geotransform: Iterable[float], crop: Crop) -> list[float]:
    """GDAL geotransform of a crop: the origin moves to its upper-left pixel."""
    x0, dx, rx, y0, ry, dy = geotransform
    x = x0 + crop.col_off * dx + crop.row_off * rx
    y = y0 + crop.col_off * ry + crop.row_off * dy
    return [x, dx, rx, y, ry, dy]


def convert_fire(tifs: list[Path], dest: Path, key: str, full_image: bool = False) -> Crop:
    """Write the GeoTIFFs of one fire (sorted by date) to a float16 HDF5 file at `dest`.

    The images are cropped around the detections unless `full_image` is set.
    """
    import h5py
    import rasterio
    from rasterio.windows import Window

    ref = _read_reference(tifs)
    count, height, width, _, _ = ref["grid"]
    crop = Crop(0, 0, height, width) if full_image else fire_crop(ref["union"])
    window = Window(crop.col_off, crop.row_off, crop.width, crop.height)
    year, fire = key.split("/")

    dest.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(dest, "w") as f:
        data = f.create_dataset(
            "data",
            shape=(len(tifs), count, crop.height, crop.width),
            dtype=np.float16,
            chunks=(1, count, crop.height, crop.width),
            compression="gzip",
            compression_opts=_GZIP_LEVEL,
            shuffle=True,
        )
        for day, tif in enumerate(tifs):
            with rasterio.open(tif) as src:
                data[day] = to_float16(src.read(window=window), tif.name)
        f.attrs.update(
            {
                "source": f"WildfireSpreadTS, Zenodo record {ZENODO_RECORD}",
                "year": int(year),
                "fire": fire,
                "n_days": len(tifs),
                "dates": [t.stem for t in tifs],
                "channels": ref["channels"],
                "layout": "day, channel, row, col",
                "crop_offset": [crop.row_off, crop.col_off],
                "crop_shape": [crop.height, crop.width],
                "source_shape": [height, width],
                "geotransform": list(ref["transform"].to_gdal()),
                "crop_geotransform": crop_geotransform(ref["transform"].to_gdal(), crop),
                "crs": ref["crs"].to_wkt() if ref["crs"] else "",
            }
        )
    return crop


def check_days(n_days: int, n_check: int = _CHECK_DAYS) -> list[int]:
    """Indices of the days compared with the GeoTIFFs: first, last and evenly spaced ones."""
    return sorted({round(i * (n_days - 1) / max(n_check - 1, 1)) for i in range(n_check)})


def check_fire_hdf5(path: Path, tifs: list[Path], key: str) -> FireCheck:
    """Read the HDF5 file back and compare its metadata and a few days with the GeoTIFFs."""
    import h5py
    import rasterio
    from rasterio.windows import Window

    result = FireCheck(fire=key, days=len(tifs), errors=[])
    with h5py.File(path, "r") as f:
        data = f["data"]
        attrs = dict(f.attrs)
        row_off, col_off = (int(v) for v in attrs["crop_offset"])
        crop_h, crop_w = (int(v) for v in attrs["crop_shape"])
        result.crop = Crop(row_off, col_off, crop_h, crop_w)
        result.source_shape = tuple(int(v) for v in attrs["source_shape"])
        window = Window(col_off, row_off, crop_w, crop_h)

        with rasterio.open(tifs[0]) as src:
            if list(attrs["channels"]) != list(src.descriptions):
                result.errors.append("channel names differ")
            if list(attrs["geotransform"]) != list(src.transform.to_gdal()):
                result.errors.append("geotransform differs")
            if attrs["crs"] != (src.crs.to_wkt() if src.crs else ""):
                result.errors.append("CRS differs")
        if data.dtype != np.float16:
            result.errors.append(f"dtype {data.dtype}, expected float16")
        if list(attrs["dates"]) != [t.stem for t in tifs]:
            result.errors.append("dates differ from the GeoTIFF file names")
        if data.shape[0] != len(tifs):
            result.errors.append(f"{data.shape[0]} days, expected {len(tifs)}")

        for day in [] if result.errors else check_days(len(tifs)):
            with rasterio.open(tifs[day]) as src:
                original = src.read(window=window)
            stored = data[day]
            if stored.shape != original.shape:
                result.errors.append(f"day {day}: shape {stored.shape} != {original.shape}")
            elif not np.array_equal(stored, original.astype(np.float16), equal_nan=True):
                result.errors.append(f"day {day}: values differ from the GeoTIFF")
            else:
                finite = np.isfinite(original)
                ref = original[finite]
                error = np.abs(stored[finite].astype(np.float32) - ref)
                rel = error / np.maximum(np.abs(ref), np.finfo(np.float16).tiny)
                result.max_rel_error = max(result.max_rel_error, float(rel.max(initial=0)))
                result.days_compared += 1
    result.raw_bytes = sum(t.stat().st_size for t in tifs)
    result.hdf5_bytes = path.stat().st_size
    return result


def delete_raw_fire(tifs: list[Path]) -> None:
    """Delete the GeoTIFFs of one fire, then its folder if it is empty."""
    for tif in tifs:
        tif.unlink(missing_ok=True)
    folder = tifs[0].parent
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def process_fire(
    key: str,
    days: list[ZipEntry],
    out: Path,
    processed: Path,
    download: Callable[[ZipEntry], None],
    delete_raw: bool = False,
    full_image: bool = False,
) -> FireCheck | None:
    """Download, convert and check one fire; returns None if it was already converted.

    The HDF5 file is written under a temporary name and renamed only after the check passed,
    so an existing `<fire>.h5` is always a checked file. Raw files are deleted only after that.
    """
    dest = hdf5_path(processed, key)
    tifs = [target_path(out, e) for e in days]
    if is_converted(dest, len(days)):
        # An earlier run may have stopped between the rename and the deletion.
        if delete_raw and any(t.exists() for t in tifs):
            if any(needs_download(e, out) for e in days):
                delete_raw_fire(tifs)  # leftovers of an interrupted deletion
                return None
            result = check_fire_hdf5(dest, tifs, key)
            if result.passed:
                delete_raw_fire(tifs)
            return result
        return None

    for entry in days:
        if needs_download(entry, out):
            download(entry)
    partial = dest.with_name(dest.name + ".part")
    try:
        convert_fire(tifs, partial, key, full_image=full_image)
        result = check_fire_hdf5(partial, tifs, key)
    except (OSError, ValueError) as error:
        partial.unlink(missing_ok=True)
        return FireCheck(fire=key, days=len(days), errors=[str(error)])
    if not result.passed:
        partial.unlink(missing_ok=True)
        return result
    os.replace(partial, dest)
    if delete_raw:
        delete_raw_fire(tifs)
    return result


def resolve_processed(processed: Path | None, full_image: bool) -> Path:
    """Output folder of the HDF5 files.

    An existing file counts as converted whatever its crop, so sharing a folder would skip fires
    without converting them.
    """
    folder, other = (FULL_IMAGE_DIR, CROPPED_DIR) if full_image else (CROPPED_DIR, FULL_IMAGE_DIR)
    folder = processed or folder
    if folder.resolve() == other.resolve():
        kind = "full-image" if full_image else "cropped"
        raise ValueError(f"{other} is not the folder of {kind} files")
    return folder


def processed_summary(processed: Path, years: Iterable[int]) -> dict[int, YearStats]:
    """HDF5 fires and bytes on disk per year."""
    stats = {}
    for year in sorted(years):
        files = list((processed / str(year)).glob("*.h5"))
        size = sum(p.stat().st_size for p in files)
        stats[year] = YearStats(fires=len(files), files=len(files), bytes=size)
    return stats


def format_check(result: FireCheck) -> str:
    status = "ok" if result.passed else "FAILED: " + "; ".join(result.errors)
    if result.crop is None:
        return f"{result.fire}: {result.days} days, {status}"
    crop, (height, width) = result.crop, result.source_shape
    return (
        f"{result.fire}: {result.days} days, {height}x{width} -> {crop.height}x{crop.width} "
        f"at ({crop.row_off}, {crop.col_off}), {result.raw_bytes / 1e6:.1f} -> "
        f"{result.hdf5_bytes / 1e6:.1f} MB, {result.days_compared} days compared, "
        f"max rel. error {result.max_rel_error:.1e}, {status}"
    )


def _gb(n_bytes: int) -> str:
    return f"{n_bytes / 1e9:.2f} GB"


def format_year_table(
    remote: dict[int, YearStats], local: dict[int, YearStats], selected: Iterable[int]
) -> str:
    selected = set(selected)
    lines = [f"{'year':<6} {'fires':>5} {'files':>6} {'size':>10} {'on disk':>8}  selected"]
    for year, stats in remote.items():
        on_disk = local.get(year, YearStats()).files
        mark = "yes" if year in selected else ""
        size = _gb(stats.bytes)
        lines.append(f"{year:<6} {stats.fires:>5} {stats.files:>6} {size:>10} {on_disk:>8}  {mark}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=Path("data/raw/wildfirespreadts"))
    years = parser.add_mutually_exclusive_group()
    years.add_argument(
        "--years",
        type=int,
        nargs="+",
        choices=YEARS,
        default=list(DEFAULT_YEARS),
        help="Years to download (default: %(default)s).",
    )
    years.add_argument("--all-years", action="store_true", help="Download all years (48 GB).")
    parser.add_argument(
        "--dry-run", action="store_true", help="Show sizes and what would be downloaded."
    )
    parser.add_argument(
        "--to-hdf5",
        action="store_true",
        help="Convert each fire to one float16 HDF5 file after its download.",
    )
    parser.add_argument(
        "--processed",
        type=Path,
        help=f"Output folder of the HDF5 files (default: {CROPPED_DIR}, or {FULL_IMAGE_DIR} "
        "with --no-crop).",
    )
    parser.add_argument(
        "--no-crop",
        action="store_true",
        help="With --to-hdf5: keep the full images instead of cropping around the detections.",
    )
    parser.add_argument(
        "--delete-raw",
        action="store_true",
        help="With --to-hdf5: delete the GeoTIFFs of a fire once its HDF5 check passed.",
    )
    args = parser.parse_args()
    if args.delete_raw and not args.to_hdf5:
        parser.error("--delete-raw requires --to-hdf5")
    if args.no_crop and not args.to_hdf5:
        parser.error("--no-crop requires --to-hdf5")
    try:
        args.processed = resolve_processed(args.processed, args.no_crop)
    except ValueError as error:
        parser.error(str(error))
    selected_years = list(YEARS) if args.all_years else sorted(set(args.years))

    print(f"Reading the archive index from Zenodo record {ZENODO_RECORD}...")
    entries, archive_size = read_remote_entries(ARCHIVE_URL)
    selected = select_year_entries(entries, selected_years)
    fires = group_by_fire(selected)
    if args.to_hdf5:
        todo = {
            key: days
            for key, days in fires.items()
            if not is_converted(hdf5_path(args.processed, key), len(days))
        }
        candidates = [e for days in todo.values() for e in days]
    else:
        todo, candidates = {}, selected
    pending = [e for e in candidates if needs_download(e, args.out)]
    pending_bytes = sum(e.compressed_size for e in pending)

    remote_stats = summarize_years(entries)
    print(format_year_table(remote_stats, local_summary(args.out, YEARS), selected_years))
    print(
        f"{len(selected)} files selected, {len(selected) - len(pending)} already in {args.out}"
        f"{' or converted' if args.to_hdf5 else ''}, {len(pending)} to download "
        f"({_gb(pending_bytes)})"
    )
    if args.to_hdf5:
        print(
            f"{len(fires)} fires selected, {len(fires) - len(todo)} already in "
            f"{args.processed}, {len(todo)} to convert"
        )
    if args.dry_run:
        return

    failed = []
    with tqdm(total=pending_bytes, unit="B", unit_scale=True, desc="WildfireSpreadTS") as progress:
        if not args.to_hdf5:
            for entry in pending:
                download_entry(ARCHIVE_URL, entry, args.out, archive_size, progress)
        for key, days in fires.items() if args.to_hdf5 else ():
            result = process_fire(
                key,
                days,
                args.out,
                args.processed,
                lambda e: download_entry(ARCHIVE_URL, e, args.out, archive_size, progress),
                delete_raw=args.delete_raw,
                full_image=args.no_crop,
            )
            if result is not None:
                tqdm.write(format_check(result))
                if not result.passed:
                    failed.append(key)

    print("On disk:")
    for year, stats in local_summary(args.out, selected_years).items():
        print(f"  {year}: {stats.fires} fires, {stats.files} GeoTIFF files, {_gb(stats.bytes)}")
    if args.to_hdf5:
        for year, stats in processed_summary(args.processed, selected_years).items():
            print(f"  {year}: {stats.files} HDF5 files, {_gb(stats.bytes)}")
    if failed:
        sys.exit(f"{len(failed)} fires failed the HDF5 check, raw files kept: {', '.join(failed)}")


if __name__ == "__main__":
    main()
