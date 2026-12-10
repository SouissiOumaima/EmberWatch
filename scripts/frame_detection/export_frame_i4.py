"""Export the single-frame M2 scores (YOLO + SAHI, no persistence) of FIgLib val and test as I4.

For member 1's protocol, which applies its own alert rule to the I4 scores: exporting the 2-of-5
persistence score instead would apply persistence twice. One file per split, one row per frame,
`score` = best box confidence of the frame (0 without a box). The SHA-256 of each file is
printed and written next to it (`<file>.sha256`).

Example:
    python scripts/frame_detection/export_frame_i4.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

MODEL_VERSION = "yolo-smoke-sahi-frame@0.1"
DEFAULT_DETECTIONS = Path("data/interim/frame_detection")
DEFAULT_OUT = Path("data/processed/frame_detection")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--detections", type=Path, default=DEFAULT_DETECTIONS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--split", nargs="+", default=["val", "test"], choices=["val", "test"])
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    from emberwatch.frame_detection.figlib_predictions import file_sha256, load_detections
    from emberwatch.frame_detection.persistence_baseline import add_persistence, to_i4

    args = parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for split in args.split:
        frames = load_detections(args.detections / f"figlib_detections_{split}.csv")
        frames = add_persistence(frames, 1, 1)  # 1 of 1: the score of the frame itself
        path = args.out / f"frame_predictions_frame_{split}.csv"
        to_i4(frames, MODEL_VERSION).to_csv(path, index=False, lineterminator="\n")
        digest = file_sha256(path)
        Path(f"{path}.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
        print(f"{split}: {len(frames)} rows, {frames['sequence_id'].nunique()} sequences")
        print(f"  {path.as_posix()}\n  SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
