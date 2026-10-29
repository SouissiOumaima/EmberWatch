"""Download selected years of the WildfireSpreadTS dataset from Zenodo.

Source: https://doi.org/10.5281/zenodo.8006177 (CC BY 4.0)
The record is a single 48.4 GB zip with one GeoTIFF per fire and day:
`<year>/fire_<id>/<YYYY-MM-DD>.tif`. Compressed size per year: 2018 13.6 GB, 2019 5.2 GB,
2020 15.5 GB, 2021 14.0 GB.

Instead of downloading the whole archive, the script reads the zip central directory with
HTTP range requests and fetches only the files of the selected years (default: 2019, the
smallest). Each file is checked against its CRC-32. Files already present with the right size
are skipped, so an interrupted run can be restarted.

Usage:
    python scripts/forecasting/download_wildfirespreadts.py --dry-run --all-years
    python scripts/forecasting/download_wildfirespreadts.py --years 2019 2020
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

from tqdm import tqdm

ZENODO_RECORD = "8006177"
ARCHIVE_URL = f"https://zenodo.org/api/records/{ZENODO_RECORD}/files/WildfireSpreadTS.zip/content"
YEARS = (2018, 2019, 2020, 2021)
DEFAULT_YEARS = (2019,)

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
        "--years", type=int, nargs="+", choices=YEARS, default=list(DEFAULT_YEARS),
        help="Years to download (default: %(default)s).",
    )
    years.add_argument("--all-years", action="store_true", help="Download all years (48 GB).")
    parser.add_argument(
        "--dry-run", action="store_true", help="Show sizes and what would be downloaded."
    )
    args = parser.parse_args()
    selected_years = list(YEARS) if args.all_years else sorted(set(args.years))

    print(f"Reading the archive index from Zenodo record {ZENODO_RECORD}...")
    entries, archive_size = read_remote_entries(ARCHIVE_URL)
    selected = select_year_entries(entries, selected_years)
    pending = [e for e in selected if needs_download(e, args.out)]
    pending_bytes = sum(e.compressed_size for e in pending)

    remote_stats = summarize_years(entries)
    print(format_year_table(remote_stats, local_summary(args.out, YEARS), selected_years))
    print(
        f"{len(selected)} files selected, {len(selected) - len(pending)} already in {args.out}, "
        f"{len(pending)} to download ({_gb(pending_bytes)})"
    )
    if args.dry_run or not pending:
        return

    with tqdm(total=pending_bytes, unit="B", unit_scale=True, desc="WildfireSpreadTS") as progress:
        for entry in pending:
            download_entry(ARCHIVE_URL, entry, args.out, archive_size, progress)

    print("On disk:")
    for year, stats in local_summary(args.out, selected_years).items():
        print(f"  {year}: {stats.fires} fires, {stats.files} files, {_gb(stats.bytes)}")


if __name__ == "__main__":
    main()
