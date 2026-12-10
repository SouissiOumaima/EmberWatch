"""Training set for the hard-negative fine-tuning (lot 2.8): D-Fire train + mined tiles.

The mined FIgLib train tiles (`mine_hard_negatives.py`) are added to the D-Fire train split as
images without any box (an empty YOLO label file), so the detector learns that they hold no
smoke. Validation and test stay the D-Fire ones, unchanged. Every image is a hard link: the
new set costs no disk space.

Only reviewed tiles marked "garder" are used, unless `unreviewed=True` is asked explicitly
(provisional technical run before the human review; never a result to report).
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

KEEP = "garder"


def select_tiles(review_csv: str | Path, max_offset_s: int, unreviewed: bool) -> pd.DataFrame:
    """Tiles of the review file taken more than -max_offset_s seconds before ignition.

    Reviewed run: the tiles marked "garder", and every tile must have been reviewed.
    Unreviewed run: every tile, whatever its (empty) decision.
    """
    tiles = pd.read_csv(review_csv, encoding="utf-8-sig", dtype={"decision": str})
    tiles = tiles[tiles["offset_s"] < max_offset_s]
    if unreviewed:
        return tiles.reset_index(drop=True)
    pending = tiles["decision"].isna() | (tiles["decision"].str.strip() == "")
    if pending.any():
        raise ValueError(
            f"{int(pending.sum())} tile(s) not reviewed yet: review them, or ask for an "
            "unreviewed (provisional) run explicitly"
        )
    return tiles[tiles["decision"].str.strip() == KEEP].reset_index(drop=True)


def _link(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError as error:  # other volume, or a file system without hard links
        raise OSError(f"cannot hard-link {src} -> {dst}: {error}") from error


def build_dataset(
    dfire_root: str | Path, tiles: pd.DataFrame, tiles_root: str | Path, out_root: str | Path
) -> dict[str, int]:
    """Write `out_root` (images/train, labels/train, dataset.yaml); return the counts.

    `tiles["tile"]` is relative to `tiles_root`. The output folder must not exist yet.
    """
    dfire_root, tiles_root, out_root = Path(dfire_root), Path(tiles_root), Path(out_root)
    if out_root.exists():
        raise FileExistsError(f"{out_root} already exists: choose another folder")
    images, labels = out_root / "images" / "train", out_root / "labels" / "train"
    images.mkdir(parents=True)
    labels.mkdir(parents=True)

    n_dfire = 0
    for image in sorted((dfire_root / "images" / "train").iterdir()):
        label = dfire_root / "labels" / "train" / f"{image.stem}.txt"
        if not label.is_file():
            raise FileNotFoundError(f"no label for {image}")
        _link(image, images / image.name)
        _link(label, labels / label.name)
        n_dfire += 1

    for i, tile in enumerate(tiles["tile"]):
        name = f"figlib_hn_{i:05d}"
        _link(tiles_root / tile, images / f"{name}.jpg")
        (labels / f"{name}.txt").write_text("", encoding="utf-8")

    val = (dfire_root / "images" / "val").resolve().as_posix()
    test = (dfire_root / "images" / "test").resolve().as_posix()
    (out_root / "dataset.yaml").write_text(
        f"path: {out_root.resolve().as_posix()}\n"
        "train: images/train\n"
        f"val: {val}\n"
        f"test: {test}\n"
        "names:\n  0: smoke\n",
        encoding="utf-8",
    )
    return {"dfire_train": n_dfire, "hard_negatives": len(tiles)}
