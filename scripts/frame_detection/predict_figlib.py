"""Run YOLO + SAHI on the frames of FIgLib splits (val / test, or train for mining).

One CSV per split (`figlib_detections_<split>.csv`, one row per frame: best confidence and
boxes in pixels of the 1040 x 1856 preprocessed frame) and a JSON with the run settings and
the SHA-256 of the weights. Interrupted runs resume; a resumed run with other settings fails.

With --before-offset, only the frames with offset_s below that value are run (hard-negative
mining on train: frames well before ignition). Train is used for mining only, never for the
choice of the threshold (val) or the evaluation (test).

Examples:
    python scripts/frame_detection/predict_figlib.py --split val test
    python scripts/frame_detection/predict_figlib.py --split train --allow-missing \
        --before-offset -600
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_WEIGHTS = Path("runs/frame_detection/yolov8s_smoke-2/weights/best.pt")
DEFAULT_ROOT = Path("data/interim/figlib_1040x1856")
DEFAULT_SPLITS = Path("contracts/figlib_splits.csv")
DEFAULT_OUT = Path("data/interim/frame_detection")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--split", nargs="+", choices=["train", "val", "test"], default=["val", "test"]
    )
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Preprocessed FIgLib.")
    parser.add_argument("--splits", type=Path, default=DEFAULT_SPLITS, help="I1 split file.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--slice-size", type=int, default=640)
    parser.add_argument("--overlap", type=float, default=0.2)
    parser.add_argument(
        "--conf",
        type=float,
        default=0.05,
        help="Low on purpose: the decision threshold is chosen later, on val.",
    )
    parser.add_argument("--device", default=None, help="Default: cuda:0 if available.")
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="Run even if sequences of the split are not on disk (partial cache).",
    )
    parser.add_argument(
        "--before-offset",
        type=int,
        default=None,
        help="Only frames with offset_s below this value, in seconds (e.g. -600).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    from emberwatch.frame_detection.figlib_predictions import (
        check_run_metadata,
        detect_frames,
        file_sha256,
        split_frames,
    )
    from emberwatch.frame_detection.sahi_inference import detect_sliced
    from emberwatch.temporal_detection.data.figlib import load_frame

    args = parse_args(argv)
    if not args.weights.is_file():
        print(f"Weights not found: {args.weights}", file=sys.stderr)
        return 1
    meta = {
        "weights": args.weights.as_posix(),
        "weights_sha256": file_sha256(args.weights),
        "slice_size": args.slice_size,
        "overlap": args.overlap,
        "conf": args.conf,
        "postprocess": "NMS/IOU 0.5, full-frame pass",
    }
    if args.before_offset is not None:
        meta["before_offset_s"] = args.before_offset

    def detect(path: Path):
        return detect_sliced(
            load_frame(path), args.weights, args.slice_size, args.overlap, args.conf, args.device
        )

    for split in args.split:
        frames, missing = split_frames(args.root, args.splits, split)
        if args.before_offset is not None:
            frames = frames[frames["offset_s"] < args.before_offset].reset_index(drop=True)
        if missing:
            print(f"{split}: {len(missing)} sequence(s) not on disk", file=sys.stderr)
            if not args.allow_missing:
                print("  download them first, or pass --allow-missing", file=sys.stderr)
                return 1
        out_csv = args.out / f"figlib_detections_{split}.csv"
        check_run_metadata(args.out / f"figlib_detections_{split}.json", meta)

        def progress(done: int, total: int, split: str = split) -> None:
            print(f"\r{split}: {done}/{total} frames", end="", flush=True)

        n = detect_frames(frames, detect, out_csv, progress)
        n_seq = frames["sequence_id"].nunique()
        print(
            f"\r{split}: {n} new frame(s), {len(frames)} frames in {n_seq} sequences -> {out_csv}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
