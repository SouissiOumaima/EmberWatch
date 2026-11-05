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
    python scripts/download_figlib.py --index-url <URL> --dry-run
    python scripts/download_figlib.py --index-url <URL> --limit 10
    python scripts/download_figlib.py --index-url <URL> --only 20160604_FIRE_rm-n-mobo-c
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tarfile
import tempfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import Request, urlopen

from emberwatch.temporal_detection.data.figlib import (
    index_sequences,
    parse_frame_name,
    parse_sequence_name,
    sequence_date,
    sequence_flags,
)

FIGLIB_URL = "https://www.hpwren.ucsd.edu/FIgLib/HPWREN-FIgLib-Data/"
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


def download_archive(url: str, sequence_id: str, out: Path) -> None:
    with tempfile.TemporaryDirectory(dir=out, prefix=".tmp-") as tmp:
        tmp_dir = Path(tmp)
        archive = tmp_dir / _entry_name(url)
        _download_file(url, archive)
        extracted = tmp_dir / "extracted"
        _safe_extract(archive, extracted)
        frames = _frames_folder(extracted)
        if frames is None:
            raise RuntimeError(f"no FIgLib frames found in {url}")
        target = out / sequence_id
        if target.exists():  # leftover of an interrupted run, without frames
            shutil.rmtree(target)
        shutil.move(str(frames), target)


def download_folder(url: str, sequence_id: str, out: Path) -> None:
    target = out / sequence_id
    for frame_url in list_links(url):
        name = _entry_name(frame_url)
        if parse_frame_name(name) and not (target / name).exists():
            _download_file(frame_url, target / name)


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
    parser.add_argument("--out", type=Path, default=Path("data/raw/figlib"))
    parser.add_argument("--limit", type=int, default=None, help="Only the first N sequences.")
    parser.add_argument("--only", nargs="+", default=None, help="Sequence ids to download.")
    parser.add_argument("--dry-run", action="store_true", help="List sequences only.")
    args = parser.parse_args(argv)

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
    if args.limit is not None:
        sequences = dict(list(sequences.items())[: args.limit])

    if args.dry_run:
        for sequence_id, url in sequences.items():
            print(f"{sequence_id}\t{url}")
        print(f"{len(sequences)} sequence(s)")
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    failed = []
    for i, (sequence_id, url) in enumerate(sequences.items(), start=1):
        prefix = f"[{i}/{len(sequences)}] {sequence_id}"
        if _has_frames(args.out / sequence_id) and url.endswith(ARCHIVE_SUFFIXES):
            print(f"{prefix}: already downloaded")
            continue
        print(f"{prefix}: downloading", flush=True)
        try:
            if url.endswith(ARCHIVE_SUFFIXES):
                download_archive(url, sequence_id, args.out)
            else:
                download_folder(url, sequence_id, args.out)
        except Exception as error:  # keep going: one broken sequence must not stop the rest
            print(f"{prefix}: FAILED ({error})", file=sys.stderr)
            failed.append(sequence_id)

    index_path = write_sequence_index(args.out)
    print(f"Index written to {index_path}")
    if failed:
        print(f"{len(failed)} failed: {', '.join(failed)} (run again to retry)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
