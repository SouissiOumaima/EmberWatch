"""Convert the extracted D-Fire dataset into the YOLO smoke dataset used to train M2.

Only the smoke class (D-Fire class 0) is kept; images without smoke stay as negatives.
The existing D-Fire `val` split is kept as is. A split is only carved out of `train`
(deterministically, from --seed) when the archive has no `val` folder.

Needs the `emberwatch` package importable (`pip install -e .`, or PYTHONPATH=src).

Example:
    python scripts/frame_detection/prepare_dfire.py --src data/raw/dfire \
        --dst data/processed/smoke_boxes
"""

from __future__ import annotations

import argparse
import random
import shutil
import sys
from pathlib import Path

from emberwatch.frame_detection.data.boxes import (
    convert_dfire,
    split_counts,
    split_overlap,
    write_dataset_yaml,
)

DFIRE_CLASSES = ("smoke", "fire")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--src", type=Path, default=Path("data/raw/dfire"))
    parser.add_argument("--dst", type=Path, default=Path("data/processed/smoke_boxes"))
    parser.add_argument(
        "--classes",
        type=int,
        nargs="+",
        choices=range(len(DFIRE_CLASSES)),
        default=[0],
        help="D-Fire class ids to keep (0 = smoke, 1 = fire), renumbered from 0.",
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--overwrite", action="store_true", help="Delete --dst first if it is not empty."
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    random.seed(args.seed)
    if not args.src.is_dir():
        print(f"error: source folder {args.src} not found", file=sys.stderr)
        return 1
    if args.dst.exists() and any(args.dst.iterdir()):
        if not args.overwrite:
            print(f"error: {args.dst} is not empty, use --overwrite", file=sys.stderr)
            return 1
        shutil.rmtree(args.dst)

    keep = tuple(args.classes)
    written = convert_dfire(args.src, args.dst, keep_classes=keep, seed=args.seed)
    if written == 0:
        print(f"error: no image found under {args.src}", file=sys.stderr)
        return 1
    yaml_path = write_dataset_yaml(args.dst, names=tuple(DFIRE_CLASSES[c] for c in keep))

    overlap = split_overlap(args.dst)
    if overlap:
        sample = ", ".join(f"{k} {v}" for k, v in list(overlap.items())[:5])
        print(f"error: {len(overlap)} files in several splits: {sample}", file=sys.stderr)
        return 1

    for split, count in split_counts(args.dst).items():
        print(f"{split:>6}: {count} images")
    print(f"{written} images written, dataset file: {yaml_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
