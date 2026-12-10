"""Build the fine-tuning set of lot 2.8: D-Fire train + mined FIgLib train tiles without boxes.

By default only the reviewed tiles marked "garder" (revue.html) are used. --unreviewed takes
every tile without review: a provisional technical run, never a result to report.
The images are hard links (no disk space); a manifest lists the settings and the tiles used.

Examples:
    python scripts/frame_detection/build_hn_dataset.py
    python scripts/frame_detection/build_hn_dataset.py --unreviewed --max-offset -1800 \\
        --out data/processed/smoke_boxes_hn_provisoire
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_REVIEW = Path("data/interim/frame_detection/hard_negatives/revue_tuiles.csv")
DEFAULT_DFIRE = Path("data/processed/smoke_boxes")
DEFAULT_OUT = Path("data/processed/smoke_boxes_hn")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--review", type=Path, default=DEFAULT_REVIEW)
    parser.add_argument("--dfire", type=Path, default=DEFAULT_DFIRE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--max-offset",
        type=int,
        default=-600,
        help="Only tiles taken before this offset from ignition, in seconds.",
    )
    parser.add_argument(
        "--unreviewed",
        action="store_true",
        help="Use every tile without the human review (provisional run only).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    from emberwatch.frame_detection.figlib_predictions import file_sha256
    from emberwatch.frame_detection.hn_dataset import build_dataset, select_tiles

    try:
        tiles = select_tiles(args.review, args.max_offset, args.unreviewed)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    counts = build_dataset(args.dfire, tiles, args.review.parent, args.out)
    manifest = {
        "provisional_unreviewed": args.unreviewed,
        "max_offset_s": args.max_offset,
        "review_csv": args.review.as_posix(),
        "review_csv_sha256": file_sha256(args.review),
        "counts": counts,
        "sequences": int(tiles["sequence_id"].nunique()),
        "tiles": tiles["tile_id"].tolist(),
    }
    (args.out / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8", newline="\n"
    )
    print(
        f"{counts['dfire_train']} D-Fire train images + {counts['hard_negatives']} tiles "
        f"({manifest['sequences']} sequences) -> {args.out / 'dataset.yaml'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
