"""False-positive gallery of the frame detector on FIgLib val and test (work package 2.7).

Takes the frames before ignition (offset_s < 0) with a box at or above the threshold of the
retained persistence rule (`persistence_selection.json`), writes one crop per box, an HTML page
and `false_positives.csv` under data/interim/frame_detection/gallery/ (not in Git).

`categorie_proposee` is filled per group from `propositions_ia.csv` (columns groupe_id,
categorie_proposee) when that file exists, and marked "proposée par IA, à valider".
`categorie_validee` is left empty for a human; a rerun keeps what was already filled in
(the CSV may be saved back by Excel, with "," or ";").
No breakdown by category is computed here.

Example:
    python scripts/frame_detection/error_gallery_figlib.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

DEFAULT_DETECTIONS = Path("data/interim/frame_detection")
DEFAULT_SELECTION = Path("data/processed/frame_detection/persistence_selection.json")
DEFAULT_FRAMES = Path("data/interim/figlib_1040x1856")
DEFAULT_OUT = Path("data/interim/frame_detection/gallery")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--detections", type=Path, default=DEFAULT_DETECTIONS)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--frames", type=Path, default=DEFAULT_FRAMES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--split", nargs="+", default=["val", "test"], choices=["val", "test"])
    parser.add_argument("--no-crops", action="store_true", help="Only rewrite the CSV and HTML.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    import numpy as np
    import pandas as pd
    from PIL import Image

    from emberwatch.frame_detection.error_gallery import (
        apply_proposals,
        crop_box,
        false_positive_boxes,
        gallery_html,
        keep_validations,
    )
    from emberwatch.frame_detection.figlib_predictions import load_detections
    from emberwatch.frame_detection.persistence_baseline import add_persistence

    args = parse_args(argv)
    selection = json.loads(args.selection.read_text("utf-8"))
    k, n, threshold = int(selection["k"]), int(selection["n"]), float(selection["threshold"])
    rule = f"{k} sur {n}"

    tables = []
    for split in args.split:
        frames = load_detections(args.detections / f"figlib_detections_{split}.csv")
        frames = add_persistence(frames, k, n)
        first = frames.iloc[0]
        with Image.open(args.frames / first["sequence_id"] / first["frame"]) as im:
            width, height = im.size
        tables.append(false_positive_boxes(frames, threshold, split, width, height))
    boxes = pd.concat(tables, ignore_index=True)

    args.out.mkdir(parents=True, exist_ok=True)
    proposals_path = args.out / "propositions_ia.csv"
    proposals = pd.read_csv(proposals_path, dtype=str) if proposals_path.exists() else None
    if proposals is not None:
        unknown = set(proposals["groupe_id"]) - set(boxes["groupe_id"])
        if unknown:
            print(f"{len(unknown)} proposal(s) for unknown groups ignored", file=sys.stderr)
    csv_path = args.out / "false_positives.csv"
    previous = (
        # sep=None sniffs "," or ";" (Excel in French saves with ";"), utf-8-sig drops a BOM
        pd.read_csv(
            csv_path,
            dtype=str,
            keep_default_na=False,
            sep=None,
            engine="python",
            encoding="utf-8-sig",
        )
        if csv_path.exists()
        else None
    )
    table = keep_validations(apply_proposals(boxes, proposals), previous)

    if not args.no_crops:
        for (seq, frame), rows in table.groupby(["sequence_id", "frame"], sort=False):
            image = np.asarray(Image.open(args.frames / seq / frame).convert("RGB"))
            for row in rows.itertuples(index=False):
                out = args.out / row.crop
                out.parent.mkdir(parents=True, exist_ok=True)
                crop = crop_box(image, (row.x1, row.y1, row.x2, row.y2))
                Image.fromarray(crop).save(out, quality=90)

    # BOM so that Excel reads the accents correctly
    table.to_csv(csv_path, index=False, lineterminator="\n", encoding="utf-8-sig")
    frames_href = Path(os.path.relpath(args.frames.resolve(), args.out.resolve())).as_posix()
    (args.out / "index.html").write_text(
        gallery_html(table, frames_href, threshold, rule), encoding="utf-8"
    )
    print(
        f"{len(table)} boxes, {table['groupe_id'].nunique()} groups, "
        f"{table['sequence_id'].nunique()} sequences -> {args.out / 'index.html'}"
    )
    print(f"proposals: {int((table['categorie_proposee'] != '').sum())} boxes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
