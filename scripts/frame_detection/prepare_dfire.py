"""Convert the extracted D-Fire dataset into the YOLO smoke dataset used to train M2.

Only the smoke class (D-Fire class 0) is kept; images without smoke stay as negatives.
The existing D-Fire `val` split is kept as is. A split is only carved out of `train`
(deterministically, from --seed) when the archive has no `val` folder.

A report.json is written next to the dataset: images and smoke boxes per split, the
file-name overlap check, the seed, and a summary of the cross-split near-duplicates found by
perceptual hashing (documented only: D-Fire ships its own splits, so they do not fail the run).
The near-duplicate pairs themselves (over 100,000 on D-Fire) go to near_duplicates.csv, next
to report.json, which keeps the report small.

Needs the `emberwatch` package importable (`pip install -e .`, or PYTHONPATH=src).

Example:
    python scripts/frame_detection/prepare_dfire.py --src data/raw/dfire \
        --dst data/processed/smoke_boxes
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
from pathlib import Path

from emberwatch.frame_detection.data.boxes import (
    box_counts,
    convert_dfire,
    split_counts,
    split_overlap,
    write_dataset_yaml,
)
from emberwatch.frame_detection.data.near_duplicates import near_duplicate_report

DFIRE_CLASSES = ("smoke", "fire")
NEAR_DUPLICATES_CSV = "near_duplicates.csv"


def write_near_duplicate_pairs(dup: dict, path: Path) -> dict:
    """Write the pairs of `dup` to a CSV (a, b, distance); return the summary pointing to it."""
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=["a", "b", "distance"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {"a": p["a"], "b": p["b"], "distance": p["distance"]} for p in dup["pairs"]
        )
    summary = {k: v for k, v in dup.items() if k != "pairs"}
    summary["pairs_file"] = path.name
    return summary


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
        "--phash-distance",
        type=int,
        default=4,
        help="Max Hamming distance (out of 64 bits) for two images to count as near-duplicates.",
    )
    parser.add_argument("--no-phash", action="store_true", help="Skip the near-duplicate search.")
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
    names = tuple(DFIRE_CLASSES[c] for c in keep)
    yaml_path = write_dataset_yaml(args.dst, names=names)

    overlap = split_overlap(args.dst)
    if overlap:
        sample = ", ".join(f"{k} {v}" for k, v in list(overlap.items())[:5])
        print(f"error: {len(overlap)} files in several splits: {sample}", file=sys.stderr)
        return 1

    images = split_counts(args.dst)
    boxes = box_counts(args.dst, names=names)
    report = {
        "source": args.src.as_posix(),
        "seed": args.seed,
        "classes": list(names),
        "images_written": written,
        "images": images,
        "boxes": boxes,
        "split_overlap": {"count": len(overlap), "files": overlap},
    }
    if not args.no_phash:
        dup = near_duplicate_report(args.dst, max_distance=args.phash_distance, progress=True)
        report["near_duplicates"] = write_near_duplicate_pairs(dup, args.dst / NEAR_DUPLICATES_CSV)
    report_path = args.dst / "report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    for split, count in images.items():
        smoke = boxes.get(split, {}).get(names[0], 0)
        print(f"{split:>6}: {count} images, {smoke} {names[0]} boxes")
    print("split overlap (file names): 0")
    if "near_duplicates" in report:
        dup = report["near_duplicates"]
        detail = ", ".join(f"{k}: {v}" for k, v in dup["by_split_pair"].items()) or "none"
        print(
            f"near-duplicates across splits (pHash <= {args.phash_distance}): "
            f"{dup['count']} pairs ({detail})"
        )
        matched = ", ".join(f"{k}: {v}" for k, v in dup["images_with_match"].items())
        by_distance = ", ".join(f"d={k}: {v}" for k, v in dup["by_distance"].items())
        print(f"  images with a match in another split: {matched}")
        print(f"  pairs by distance: {by_distance or 'none'}")
    print(f"{written} images written, dataset file: {yaml_path}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
