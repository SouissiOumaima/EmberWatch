"""Cut hard-negative tiles from the FIgLib train detections and write their review page.

Reads `figlib_detections_train.csv` (predict_figlib.py --split train --before-offset -600) and
the retained threshold (`persistence_selection.json`, chosen on val). Writes, under
data/interim/frame_detection/hard_negatives/ (not in Git): the 640 x 640 tiles (unchanged
pixels), `revue_tuiles.csv` (one row per tile, `decision` empty) and `revue.html` (keep / remove
per group, nothing pre-selected). A rerun keeps the decisions already in the CSV. No training
happens here: the fine-tuning waits for the human review.

Example:
    python scripts/frame_detection/predict_figlib.py --split train --allow-missing \\
        --before-offset -600
    python scripts/frame_detection/mine_hard_negatives.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_DETECTIONS = Path("data/interim/frame_detection/figlib_detections_train.csv")
DEFAULT_SELECTION = Path("data/processed/frame_detection/persistence_selection.json")
DEFAULT_FRAMES = Path("data/interim/figlib_1040x1856")
DEFAULT_OUT = Path("data/interim/frame_detection/hard_negatives")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--detections", type=Path, default=DEFAULT_DETECTIONS)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--frames", type=Path, default=DEFAULT_FRAMES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--before-offset",
        type=int,
        default=-600,
        help="Only frames with offset_s below this (default: leave out the last 10 minutes).",
    )
    parser.add_argument("--per-group", type=int, default=3)
    parser.add_argument("--per-sequence", type=int, default=30)
    parser.add_argument("--tile-size", type=int, default=640)
    return parser.parse_args(argv)


def _read(path: Path):
    import pandas as pd

    return pd.read_csv(
        path, dtype=str, keep_default_na=False, sep=None, engine="python", encoding="utf-8-sig"
    )


def main(argv: list[str] | None = None) -> int:
    import json

    import numpy as np
    from PIL import Image

    from emberwatch.frame_detection.figlib_predictions import load_detections
    from emberwatch.frame_detection.hard_negative_mining import (
        cut_tile,
        keep_decisions,
        select_tiles,
    )
    from emberwatch.frame_detection.tile_review_page import review_page

    args = parse_args(argv)
    threshold = float(json.loads(args.selection.read_text("utf-8"))["threshold"])
    frames = load_detections(args.detections)
    first = frames.iloc[0]
    with Image.open(args.frames / first["sequence_id"] / first["frame"]) as im:
        width, height = im.size
    tiles = select_tiles(
        frames,
        threshold,
        width,
        height,
        before_offset=args.before_offset,
        per_group=args.per_group,
        per_sequence=args.per_sequence,
        size=args.tile_size,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    csv_path = args.out / "revue_tuiles.csv"
    previous = _read(csv_path) if csv_path.exists() else None
    tiles = keep_decisions(tiles, previous)

    for (seq, frame), rows in tiles.groupby(["sequence_id", "frame"], sort=False):
        image = np.asarray(Image.open(args.frames / seq / frame).convert("RGB"))
        for row in rows.itertuples(index=False):
            out = args.out / row.tile
            out.parent.mkdir(parents=True, exist_ok=True)
            tile = cut_tile(image, int(row.tile_x0), int(row.tile_y0), int(row.tile_size))
            Image.fromarray(tile).save(out, quality=95)

    tiles.to_csv(csv_path, index=False, lineterminator="\n", encoding="utf-8-sig")
    tiles_str = _read(csv_path)  # the page embeds the rows exactly as the CSV stores them
    (args.out / "revue.html").write_text(review_page(tiles_str), encoding="utf-8", newline="\n")
    print(
        f"{len(tiles)} tiles, {tiles['group_id'].nunique()} groups, "
        f"{tiles['sequence_id'].nunique()} sequences (threshold {threshold:.4f}) -> "
        f"{args.out / 'revue.html'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
