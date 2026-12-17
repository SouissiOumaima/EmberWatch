"""Time YOLO + SAHI on FIgLib test frames: JPEG decode + preprocessing + sliced inference.

Frames are a fixed random sample (seed 0) of the test split; the first 3 are untimed warm-up.

Example:
    python scripts/frame_detection/time_sahi_figlib.py --device cuda:0 --frames 50
    python scripts/frame_detection/time_sahi_figlib.py --device cpu --frames 20
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

DEFAULT_WEIGHTS = Path("runs/frame_detection/yolov8s_smoke-2/weights/best.pt")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--root", type=Path, default=Path("data/interim/figlib_1040x1856"))
    parser.add_argument("--splits", type=Path, default=Path("contracts/figlib_splits.csv"))
    parser.add_argument("--device", default=None, help="cuda:0, cpu (default: auto).")
    parser.add_argument("--frames", type=int, default=50)
    args = parser.parse_args(argv)

    from emberwatch.frame_detection.figlib_predictions import split_frames
    from emberwatch.frame_detection.sahi_inference import detect_sliced
    from emberwatch.temporal_detection.data.figlib import load_frame

    frames, _ = split_frames(args.root, args.splits, "test")
    paths = frames.sample(args.frames + 3, random_state=0)["path"].tolist()

    def run(path) -> None:
        detect_sliced(load_frame(path), args.weights, conf=0.05, device=args.device)

    for path in paths[:3]:
        run(path)
    start = time.perf_counter()
    for path in paths[3:]:
        run(path)
    per_frame = (time.perf_counter() - start) / args.frames
    print(
        f"device={args.device or 'auto'} frames={args.frames} "
        f"s/frame={per_frame:.3f} frames/s={1 / per_frame:.2f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
