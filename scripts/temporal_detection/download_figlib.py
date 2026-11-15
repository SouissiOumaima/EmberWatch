"""Download FIgLib (HPWREN Fire Ignition images Library) sequences.

Source: https://www.hpwren.ucsd.edu/FIgLib/ . The script reads an HPWREN directory index
(an HTML page of links) given with --index-url, and works with both layouts:

- an index of archives (one .tgz per sequence, the "Tar" link of the FIgLib page);
- an index of sequence folders containing the .jpg frames.

Each sequence ends up in <out>/<sequence_id>/. Sequences already downloaded are skipped, so
the script can be stopped and run again. At the end it writes <out>/index.csv with one row
per sequence (sequence_id, fire_id, camera_id, n_frames, n_smoke_frames, date, monochrome,
night).

Examples:
    python scripts/temporal_detection/download_figlib.py --index-url <URL> --dry-run
    python scripts/temporal_detection/download_figlib.py --index-url <URL> --limit 10
    python scripts/temporal_detection/download_figlib.py --index-url <URL> \
        --only 20160604_FIRE_rm-n-mobo-c
    python scripts/temporal_detection/download_figlib.py --index-url <URL> \
        --splits contracts/figlib_splits.csv --preprocess --workers 8

With --preprocess, every frame is resized and cropped on arrival (1040 x 1856, as the model
uses it) and the original is not kept: about 3 times less disk space.
"""

from __future__ import annotations

import argparse
import functools
import shutil
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import Request, urlopen

from emberwatch.temporal_detection.data.figlib import (
    CROP_TOP,
    RESIZE,
    index_sequences,
    load_splits,
    parse_frame_name,
    parse_sequence_name,
    preprocess_jpeg,
    sequence_date,
    sequence_flags,
)

FIGLIB_URL = "https://cdn.hpwren.ucsd.edu/HPWREN-FIgLib-Data/index.html"
ARCHIVE_SUFFIXES = (".tgz", ".tar.gz", ".tar")
INDEX_PAGES = ("index.html", "index.htm")
USER_AGENT = "EmberWatch-FIgLib-downloader/0.1"
CHUNK = 1 << 20


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def _open(url: str, timeout: float = 60):
    return urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout)


def _read_index(url: str) -> str:
    """HTML of an index page. The HPWREN CDN refuses bare folder URLs ("403 Forbidden"),
    so a folder is read through its index.html page."""
    candidates = [url]
    if url.endswith("/"):
        candidates = [url + page for page in INDEX_PAGES] + [url]
    error: HTTPError | None = None
    for candidate in candidates:
        try:
            with _open(candidate) as response:
                return response.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            if exc.code not in (403, 404):
                raise
            error = exc
    assert error is not None
    raise error


def _directory_url(url: str) -> str:
    """Folder of an index page: ".../data/index.html" and ".../data/" both give ".../data/"."""
    for page in INDEX_PAGES:
        if url.endswith("/" + page):
            return url[: -len(page)]
    return url if url.endswith("/") else url + "/"


def list_links(index_url: str) -> list[str]:
    """Absolute URLs of the entries of a directory index (no parent, no sort links).

    Links to a sub-folder's index page ("seq/index.html") are returned as the folder ("seq/").
    """
    parser = _LinkParser()
    parser.feed(_read_index(index_url))
    base = _directory_url(index_url)
    links = []
    for href in parser.links:
        if href.startswith(("?", "#", "mailto:")):
            continue
        url = urljoin(base, href)
        if any(url.endswith("/" + page) for page in INDEX_PAGES):
            url = _directory_url(url)
        if url.startswith(base) and url != base:
            links.append(url)
    return sorted(set(links))


def _entry_name(url: str) -> str:
    return unquote(PurePosixPath(urlparse(url).path.rstrip("/")).name)


def _sequence_name(url: str) -> str | None:
    """Sequence id of an archive or folder URL, None if it is not a FIgLib sequence."""
    name = _entry_name(url)
    for suffix in ARCHIVE_SUFFIXES:
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    else:
        if not url.endswith("/"):
            return None
    try:
        parse_sequence_name(name)
    except ValueError:
        return None
    return name


def find_sequences(index_url: str) -> dict[str, str]:
    """Map sequence_id -> URL of its archive or folder, as listed in the index."""
    found: dict[str, str] = {}
    for url in list_links(index_url):
        name = _sequence_name(url)
        if name is None:
            continue
        # Prefer an archive (one request) over a folder (one request per frame).
        if name not in found or url.endswith(ARCHIVE_SUFFIXES):
            found[name] = url
    return dict(sorted(found.items()))


def _has_frames(folder: Path) -> bool:
    return folder.is_dir() and any(parse_frame_name(p.name) for p in folder.iterdir())


def _download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")
    with _open(url) as response, partial.open("wb") as f:
        shutil.copyfileobj(response, f, CHUNK)
    partial.replace(dest)


def _fetch(url: str, attempts: int = 3) -> bytes:
    """Download a small file in memory, retrying on network errors and server errors."""
    for attempt in range(1, attempts + 1):
        try:
            with _open(url) as response:
                return response.read()
        except HTTPError as error:
            if error.code < 500 or attempt == attempts:
                raise
        except (URLError, TimeoutError, ConnectionError):
            if attempt == attempts:
                raise
        time.sleep(2 ** (attempt - 1))
    raise AssertionError("unreachable")


def _write_atomic(data: bytes, dest: Path) -> None:
    """Write through a .part file, so an interrupted run never leaves a truncated frame."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")
    partial.write_bytes(data)
    partial.replace(dest)


def _safe_extract(archive: Path, dest: Path) -> None:
    """Extract regular files and folders only, refusing paths that leave `dest`."""
    dest = dest.resolve()
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            target = (dest / member.name).resolve()
            if not target.is_relative_to(dest):
                raise ValueError(f"unsafe path in {archive.name}: {member.name}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is not None:
                    with source, target.open("wb") as f:
                        shutil.copyfileobj(source, f, CHUNK)
            # links and special files are skipped on purpose


def _frames_folder(root: Path) -> Path | None:
    """The folder that holds the frames inside an extracted archive."""
    for folder in [root, *sorted(p for p in root.rglob("*") if p.is_dir())]:
        if _has_frames(folder):
            return folder
    return None


Transform = Callable[[bytes], bytes] | None


def download_archive(url: str, sequence_id: str, out: Path, transform: Transform = None) -> int:
    """Download and extract one archive; return the number of frames stored."""
    with tempfile.TemporaryDirectory(dir=out, prefix=".tmp-") as tmp:
        tmp_dir = Path(tmp)
        archive = tmp_dir / _entry_name(url)
        _download_file(url, archive)
        extracted = tmp_dir / "extracted"
        _safe_extract(archive, extracted)
        frames = _frames_folder(extracted)
        if frames is None:
            raise RuntimeError(f"no FIgLib frames found in {url}")
        frame_files = [p for p in frames.iterdir() if parse_frame_name(p.name)]
        if transform is not None:
            for path in frame_files:
                _write_atomic(transform(path.read_bytes()), path)
        target = out / sequence_id
        if target.exists():  # leftover of an interrupted run, without frames
            shutil.rmtree(target)
        shutil.move(str(frames), target)
    return len(frame_files)


def download_folder(
    url: str,
    sequence_id: str,
    out: Path,
    transform: Transform = None,
    workers: int = 8,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Download the frames of one sequence folder in parallel; return the number of frames.

    Frames already on disk are skipped, so an interrupted sequence resumes where it stopped.
    Frames that HPWREN serves empty (0 bytes) are left out with a warning, instead of failing
    the whole sequence (e.g. one frame of 20231110.112257-Border36Fire-om-w-mobo-c).
    """
    target = out / sequence_id
    names = sorted({_entry_name(u): u for u in list_links(url)}.items())
    frames = [(name, frame_url) for name, frame_url in names if parse_frame_name(name)]
    todo = [(name, frame_url) for name, frame_url in frames if not (target / name).exists()]

    empty: list[str] = []

    def fetch_one(item: tuple[str, str]) -> None:
        name, frame_url = item
        data = _fetch(frame_url)
        if not data:
            empty.append(name)
            return
        _write_atomic(transform(data) if transform else data, target / name)

    done = len(frames) - len(todo)
    if progress:
        progress(done, len(frames))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(fetch_one, item) for item in todo]
        for future in as_completed(futures):
            future.result()  # re-raise the first error
            done += 1
            if progress:
                progress(done, len(frames))
    if empty:
        print(f"\n  {len(empty)} empty frame(s) on HPWREN, left out: {', '.join(sorted(empty))}")
    return len(frames) - len(empty)


def write_sequence_index(out: Path) -> Path:
    frames = index_sequences(out)
    summary = (
        frames.groupby(["sequence_id", "fire_id", "camera_id"], as_index=False)
        .agg(n_frames=("label", "size"), n_smoke_frames=("label", "sum"))
        .sort_values("sequence_id", ignore_index=True)
    )
    summary["date"] = summary["sequence_id"].map(sequence_date)
    flags = summary["sequence_id"].map(sequence_flags)
    summary["monochrome"] = flags.map(lambda f: f["monochrome"])
    summary["night"] = flags.map(lambda f: f["night"])
    path = out / "index.csv"
    summary.to_csv(path, index=False)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--index-url", default=FIGLIB_URL, help="HPWREN directory index URL.")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output folder (default: data/raw/figlib, or data/interim/figlib_1040x1856 "
        "with --preprocess).",
    )
    parser.add_argument("--limit", type=int, default=None, help="Only the first N sequences.")
    parser.add_argument("--only", nargs="+", default=None, help="Sequence ids to download.")
    parser.add_argument("--splits", type=Path, help="Only the sequences of this I1 splits file.")
    parser.add_argument(
        "--preprocess",
        action="store_true",
        help=f"Resize to {RESIZE[0]}x{RESIZE[1]} and remove {CROP_TOP} sky rows on arrival; "
        "the original frames are not kept.",
    )
    parser.add_argument("--jpeg-quality", type=int, default=90)
    parser.add_argument("--workers", type=int, default=8, help="Parallel downloads.")
    parser.add_argument("--dry-run", action="store_true", help="List sequences only.")
    args = parser.parse_args(argv)
    if args.out is None:
        args.out = Path("data/interim/figlib_1040x1856" if args.preprocess else "data/raw/figlib")

    sequences = find_sequences(args.index_url)
    if not sequences:
        print(f"No FIgLib sequence found at {args.index_url}", file=sys.stderr)
        links = list_links(args.index_url)
        print(f"{len(links)} link(s) on the page, for example:", file=sys.stderr)
        for url in links[:15]:
            print(f"  {url}", file=sys.stderr)
        return 1
    if args.only:
        missing = sorted(set(args.only) - set(sequences))
        if missing:
            print(f"Not in the index: {', '.join(missing)}", file=sys.stderr)
        sequences = {k: v for k, v in sequences.items() if k in set(args.only)}
    if args.splits:
        wanted = set(load_splits(args.splits)["sequence_id"])
        missing = sorted(wanted - set(sequences))
        if missing:
            print(f"{len(missing)} sequence(s) of the splits not in the index", file=sys.stderr)
        sequences = {k: v for k, v in sequences.items() if k in wanted}
    if args.limit is not None:
        sequences = dict(list(sequences.items())[: args.limit])

    if args.dry_run:
        for sequence_id, url in sequences.items():
            print(f"{sequence_id}\t{url}")
        print(f"{len(sequences)} sequence(s)")
        return 0

    transform = None
    if args.preprocess:
        try:  # fail now rather than after the first download
            import cv2  # noqa: F401
        except ModuleNotFoundError:
            print(
                "--preprocess needs OpenCV: pip install -r requirements/temporal_detection.txt",
                file=sys.stderr,
            )
            return 1
        transform = functools.partial(preprocess_jpeg, quality=args.jpeg_quality)

    args.out.mkdir(parents=True, exist_ok=True)
    failed = []
    start = time.monotonic()
    for i, (sequence_id, url) in enumerate(sequences.items(), start=1):
        prefix = f"[{i}/{len(sequences)}] {sequence_id}"
        if _has_frames(args.out / sequence_id) and url.endswith(ARCHIVE_SUFFIXES):
            print(f"{prefix}: already downloaded")
            continue

        def progress(done: int, total: int, prefix: str = prefix) -> None:
            print(f"\r{prefix}: {done}/{total} images", end="", flush=True)

        try:
            if url.endswith(ARCHIVE_SUFFIXES):
                print(f"{prefix}: downloading archive", end="", flush=True)
                n_frames = download_archive(url, sequence_id, args.out, transform)
            else:
                n_frames = download_folder(
                    url, sequence_id, args.out, transform, args.workers, progress
                )
            elapsed = time.monotonic() - start
            if n_frames == 0:
                print(f"\r{prefix}: no labelled frame (names without smoke offset), skipped")
                continue
            print(f"\r{prefix}: {n_frames} images ok ({elapsed / 60:.1f} min in total)")
        except Exception as error:  # keep going: one broken sequence must not stop the rest
            print(f"\n{prefix}: FAILED ({error})", file=sys.stderr)
            failed.append(sequence_id)

    index_path = write_sequence_index(args.out)
    print(f"Index written to {index_path}")
    if failed:
        print(f"{len(failed)} failed: {', '.join(failed)} (run again to retry)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
