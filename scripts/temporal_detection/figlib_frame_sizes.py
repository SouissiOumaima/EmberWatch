"""Record the original frame size of FIgLib sequences, from one frame header per sequence.

Our frames are stored resized (1040 x 1856), so the original size (3072 x 2048 or the older
2048 x 1536) is lost. The replay worker needs it to put alert boxes in the pixels of
cameras.json before calling locate(). For each sequence this reads only the first bytes of
one original frame on HPWREN: a byte range of the first frame of a folder, or the start of the
.tgz stream up to its first frame. Sequences already in the CSV are skipped, so the script can
be run again to complete it.

Examples:
    python scripts/temporal_detection/figlib_frame_sizes.py --split test
    python scripts/temporal_detection/figlib_frame_sizes.py \
        --sequences 20200905_ValleyFire_pi-w-mobo-c
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from download_figlib import (  # noqa: E402
    ARCHIVE_SUFFIXES,
    FIGLIB_URL,
    USER_AGENT,
    _entry_name,
    find_sequences,
    list_links,
)

from emberwatch.temporal_detection.data.figlib import load_splits, parse_frame_name  # noqa: E402
from emberwatch.temporal_detection.frame_sizes import (  # noqa: E402
    FRAME_SIZES_CSV,
    HEADER_BYTES,
    jpeg_size,
    load_frame_sizes,
    size_from_archive,
    write_frame_sizes,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def size_of_sequence(url: str, timeout: float = 60) -> tuple[int, int]:
    """(width, height) of the first frame of one sequence (archive or folder URL)."""
    if url.endswith(ARCHIVE_SUFFIXES):
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout) as stream:
            size = size_from_archive(stream)
        if size is None:
            raise RuntimeError(f"no frame found in {url}")
        return size
    frames = sorted(u for u in list_links(url) if parse_frame_name(_entry_name(u)))
    if not frames:
        raise RuntimeError(f"no frame found in {url}")
    request = Request(
        frames[0], headers={"User-Agent": USER_AGENT, "Range": f"bytes=0-{HEADER_BYTES - 1}"}
    )
    with urlopen(request, timeout=timeout) as response:
        return jpeg_size(response.read(HEADER_BYTES))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--index-url", default=FIGLIB_URL)
    parser.add_argument("--splits", type=Path, default=REPO_ROOT / "contracts/figlib_splits.csv")
    parser.add_argument("--split", help="Only this split (train, val or test); default: all.")
    parser.add_argument("--sequences", nargs="+", help="Only these sequence ids.")
    parser.add_argument("--out", type=Path, default=FRAME_SIZES_CSV)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)

    if args.sequences:
        wanted = set(args.sequences)
    else:
        table = load_splits(args.splits)
        if args.split:
            table = table[table["split"] == args.split]
        wanted = set(table["sequence_id"])
    sizes = load_frame_sizes(args.out)
    todo = sorted(wanted - set(sizes))
    print(f"{len(wanted)} sequences wanted, {len(wanted) - len(todo)} already in {args.out}")
    if not todo:
        return 0

    urls = find_sequences(args.index_url)
    missing = [s for s in todo if s not in urls]
    for sequence_id in missing:
        print(f"  not on HPWREN: {sequence_id}", file=sys.stderr)
    failed = len(missing)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(size_of_sequence, urls[s]): s for s in todo if s in urls}
        for done, future in enumerate(as_completed(futures), start=1):
            sequence_id = futures[future]
            try:
                sizes[sequence_id] = future.result()
            except Exception as error:  # one bad sequence must not lose the others
                failed += 1
                print(f"  failed {sequence_id}: {error}", file=sys.stderr)
                continue
            width, height = sizes[sequence_id]
            print(f"  [{done}/{len(futures)}] {sequence_id}: {width} x {height}", flush=True)
            if done % 25 == 0:
                write_frame_sizes(sizes, args.out)  # keep progress if interrupted
    write_frame_sizes(sizes, args.out)

    counts: dict[tuple[int, int], int] = {}
    for sequence_id in wanted & set(sizes):
        counts[sizes[sequence_id]] = counts.get(sizes[sequence_id], 0) + 1
    summary = ", ".join(f"{w} x {h}: {n}" for (w, h), n in sorted(counts.items()))
    print(f"Sizes of the wanted sequences: {summary}")
    print(f"Written to {args.out} ({failed} failed)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
