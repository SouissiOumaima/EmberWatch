"""Preprocess FIgLib frames already on disk (resize, remove the sky rows, re-encode).

Converts <src>/<sequence>/*.jpg into <dst>/<sequence>/*.jpg at 1040 x 1856, the size the
model uses, and prints how much disk space this saves. Frames already converted are
skipped. The source folder is left untouched.

Example:
    python scripts/temporal_detection/preprocess_figlib.py --src data/raw/figlib \
        --dst data/interim/figlib_1040x1856
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from emberwatch.temporal_detection.data.figlib import (
    parse_frame_name,
    parse_sequence_name,
    preprocess_jpeg,
)


def _sequences(src: Path) -> list[Path]:
    folders = []
    for folder in sorted(p for p in src.iterdir() if p.is_dir()):
        try:
            parse_sequence_name(folder.name)
        except ValueError:
            continue
        folders.append(folder)
    return folders


def convert(src: Path, dst: Path, quality: int = 90, workers: int = 4) -> tuple[int, int, int]:
    """Convert every frame; return (frames converted, bytes before, bytes after)."""
    jobs = []
    for folder in _sequences(src):
        for frame in sorted(folder.iterdir()):
            if parse_frame_name(frame.name):
                jobs.append((frame, dst / folder.name / frame.name))

    def one(job: tuple[Path, Path]) -> tuple[int, int]:
        source, target = job
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(".jpg.part")
            partial.write_bytes(preprocess_jpeg(source.read_bytes(), quality=quality))
            partial.replace(target)
        return source.stat().st_size, target.stat().st_size

    before = after = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, (size_in, size_out) in enumerate(pool.map(one, jobs), start=1):
            before, after = before + size_in, after + size_out
            if i % 50 == 0 or i == len(jobs):
                print(f"\r{i}/{len(jobs)} frames", end="", flush=True)
    print()
    return len(jobs), before, after


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--src", type=Path, default=Path("data/raw/figlib"))
    parser.add_argument("--dst", type=Path, default=Path("data/interim/figlib_1040x1856"))
    parser.add_argument("--jpeg-quality", type=int, default=90)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)

    if not args.src.is_dir():
        print(f"Source folder not found: {args.src}", file=sys.stderr)
        return 1
    n, before, after = convert(args.src, args.dst, args.jpeg_quality, args.workers)
    if n == 0:
        print(f"No FIgLib frame found in {args.src}", file=sys.stderr)
        return 1
    mb = 1024 * 1024
    print(
        f"{n} frames: {before / mb:.0f} MB -> {after / mb:.0f} MB ({before / after:.1f}x smaller)"
    )
    print(f"Average per frame: {before / n / mb:.2f} MB -> {after / n / mb:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
