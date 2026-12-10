"""Hard-negative mining on FIgLib train (work package 2.8, machine part only).

Hard negatives are 640 x 640 tiles around boxes the detector finds, at or above the retained
threshold, on train frames well before ignition. Train is the only split used: val chooses the
threshold and test evaluates, so neither may feed the mining. Boxes are grouped per sequence as
in the gallery (same cloud or glare over several frames); a few frames are kept per group and
the tiles per sequence are capped, so one camera cannot dominate. Every tile must then be
reviewed by a human (keep / remove): a frame before the labelled ignition can still show real
smoke, which must not become a negative.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from emberwatch.frame_detection.error_gallery import false_positive_boxes

TILE_COLUMNS = (
    "tile_id",
    "group_id",
    "sequence_id",
    "camera_id",
    "frame",
    "heure_locale",
    "offset_s",
    "score",
    "x1",
    "y1",
    "x2",
    "y2",
    "tile_x0",
    "tile_y0",
    "tile_size",
    "tile",
    "decision",
)
DECISIONS = ("garder", "retirer")


def tile_origin(box: tuple[float, float, float, float], width: int, height: int, size: int):
    """Top-left corner of a size x size tile centred on the box, kept inside the frame."""
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    x0 = int(round(min(max(cx - size / 2, 0), max(width - size, 0))))
    y0 = int(round(min(max(cy - size / 2, 0), max(height - size, 0))))
    return x0, y0


def select_tiles(
    frames: pd.DataFrame,
    threshold: float,
    width: int,
    height: int,
    before_offset: int = -600,
    per_group: int = 3,
    per_sequence: int = 30,
    size: int = 640,
) -> pd.DataFrame:
    """Tiles to cut: boxes >= threshold on frames with offset_s < before_offset.

    Per group, the best boxes of distinct frames (at most `per_group`); per sequence, at most
    `per_sequence` tiles, taken group by group in turn (best groups first).
    """
    early = frames[frames["offset_s"] < before_offset].assign(persistence_score=0.0)
    boxes = false_positive_boxes(early, threshold, "train", width, height)
    if boxes.empty:
        return pd.DataFrame(columns=list(TILE_COLUMNS))
    picked = []
    for _, seq in boxes.groupby("sequence_id", sort=True):
        per_g = []
        for _, grp in seq.groupby("groupe_id", sort=True):
            best = grp.sort_values(["score", "frame"], ascending=[False, True])
            per_g.append(best.drop_duplicates("frame").head(per_group).reset_index(drop=True))
        per_g.sort(key=lambda g: (-g["score"].iloc[0], g["groupe_id"].iloc[0]))
        chosen = []
        for rank in range(per_group):
            for grp in per_g:
                if rank < len(grp) and len(chosen) < per_sequence:
                    chosen.append(grp.iloc[rank])
        picked.extend(chosen)
    out = pd.DataFrame(picked).reset_index(drop=True)
    origins = [tile_origin((r.x1, r.y1, r.x2, r.y2), width, height, size) for r in out.itertuples()]
    out["tile_x0"] = [o[0] for o in origins]
    out["tile_y0"] = [o[1] for o in origins]
    out["tile_size"] = size
    out["group_id"] = out["groupe_id"]
    out["tile_id"] = out["box_id"]
    out["tile"] = [
        f"tiles/{r.sequence_id}/{Path(r.frame).stem}_{r.box_id.rsplit('/', 1)[1]}.jpg"
        for r in out.itertuples()
    ]
    out["decision"] = ""
    out = out.sort_values(["sequence_id", "group_id", "frame"], ignore_index=True)
    return out[list(TILE_COLUMNS)]


def keep_decisions(tiles: pd.DataFrame, previous: pd.DataFrame | None) -> pd.DataFrame:
    """Carry decisions over by tile_id, so a rerun never erases the review."""
    if previous is None or "decision" not in previous:
        return tiles
    kept = previous.set_index("tile_id")["decision"].fillna("").astype(str)
    out = tiles.copy()
    out["decision"] = out["tile_id"].map(kept).fillna("")
    return out


def cut_tile(image, x0: int, y0: int, size: int):
    """The tile, unchanged pixels (it is a training image: no drawing on it)."""
    return image[y0 : y0 + size, x0 : x0 + size]
