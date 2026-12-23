"""Train the YOLO smoke detector (M2 baseline) on the prepared D-Fire dataset.

Defaults follow configs/frame_detection/default.yaml (yolov8s, 640 px, batch 16, seed 0).
Images are never cached on disk (`cache="disk"` writes one .npy per image, several GB):
use `--cache ram` if memory allows, otherwise leave the default (no cache).
Runs go to `<project>/<name>` (runs/ and *.pt are ignored by Git).

Example (one-epoch timing run):
    python scripts/frame_detection/train_yolo.py --epochs 1 --name timing_1ep

Fine-tuning from the M2 weights (lot 2.8) needs `--optimizer SGD`: with the Ultralytics default
`auto`, lr0 is ignored and the learning rate is chosen from the number of iterations.
    python scripts/frame_detection/train_yolo.py \\
        --model runs/frame_detection/yolov8s_smoke-2/weights/best.pt \\
        --optimizer SGD --lr0 0.001 --epochs 20 --batch 8 --workers 2 --save-period 1
"""

from __future__ import annotations

import argparse
import random
import time
from pathlib import Path

CACHE_CHOICES = ("false", "ram")  # "disk" is deliberately not offered


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--data", type=Path, default=Path("data/processed/smoke_boxes/dataset.yaml")
    )
    parser.add_argument("--model", default="yolov8s.pt", help="Starting weights.")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument(
        "--patience",
        type=int,
        default=100,
        help="Stop after this many epochs without val improvement (Ultralytics default: 100).",
    )
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="0", help="CUDA index such as 0, or cpu.")
    parser.add_argument("--workers", type=int, default=4, help="Data loader processes.")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--cache", choices=CACHE_CHOICES, default="false")
    parser.add_argument("--project", type=Path, default=Path("runs/frame_detection"))
    parser.add_argument("--name", default="yolov8s_smoke")
    parser.add_argument("--exist-ok", action="store_true", help="Reuse an existing run folder.")
    parser.add_argument(
        "--optimizer",
        default="auto",
        choices=["auto", "SGD", "AdamW"],
        help="auto (Ultralytics default) ignores --lr0.",
    )
    parser.add_argument("--lr0", type=float, default=None, help="Initial learning rate.")
    parser.add_argument(
        "--save-period",
        type=int,
        default=-1,
        help="Also save the weights every N epochs (-1: only last.pt and best.pt).",
    )
    args = parser.parse_args(argv)
    if args.lr0 is not None and args.optimizer == "auto":
        parser.error("--lr0 is ignored by --optimizer auto: choose SGD or AdamW")
    return args


def train_kwargs(args: argparse.Namespace) -> dict:
    """Arguments passed to `YOLO.train`, kept separate so they can be checked without a GPU."""
    return {
        "data": str(args.data),
        "epochs": args.epochs,
        "patience": args.patience,
        "imgsz": args.imgsz,
        "batch": args.batch,
        "device": args.device,
        "workers": args.workers,
        "seed": args.seed,
        "deterministic": True,
        "cache": "ram" if args.cache == "ram" else False,
        "project": str(args.project.resolve()),
        "name": args.name,
        "exist_ok": args.exist_ok,
        "optimizer": args.optimizer,
        "save_period": args.save_period,
        **({"lr0": args.lr0} if args.lr0 is not None else {}),
    }


def epochs_run(trainer, requested: int) -> int:
    """Epochs actually trained: fewer than requested after an early stop (`patience`)."""
    epoch = getattr(trainer, "epoch", None)
    return epoch + 1 if isinstance(epoch, int) and epoch >= 0 else requested


def timing_line(elapsed_s: float, epochs: int) -> str:
    """Total time and time per trained epoch (validation and final evaluation included)."""
    return (
        f"total time: {elapsed_s / 60:.1f} min, {epochs} epochs trained, "
        f"{elapsed_s / max(epochs, 1) / 60:.1f} min per epoch"
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.data.is_file():
        raise SystemExit(f"error: {args.data} not found, run prepare_dfire.py first")

    import numpy as np
    import torch
    from ultralytics import YOLO

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    model = YOLO(args.model)
    start = time.perf_counter()
    model.train(**train_kwargs(args))
    elapsed = time.perf_counter() - start

    save_dir = Path(model.trainer.save_dir)
    print(f"run folder: {save_dir}")
    print(f"best weights: {save_dir / 'weights' / 'best.pt'}")
    print(timing_line(elapsed, epochs_run(model.trainer, args.epochs)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
