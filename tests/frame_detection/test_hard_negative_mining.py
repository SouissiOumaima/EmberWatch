import json
import re

import numpy as np
import pandas as pd

from emberwatch.frame_detection.hard_negative_mining import (
    TILE_COLUMNS,
    cut_tile,
    keep_decisions,
    select_tiles,
    tile_origin,
)
from emberwatch.frame_detection.tile_review_page import review_groups, review_page, storage_key

W, H = 1856, 1040


def _frames(rows):
    """Detection cache rows: (sequence_id, offset_s, [boxes as [x1, y1, x2, y2, conf]])."""
    out = []
    for seq, offset, boxes in rows:
        out.append(
            {
                "sequence_id": seq,
                "fire_id": seq.split("_")[0],
                "camera_id": "cam-" + seq[-1],
                "frame": f"{1_600_000_000 + offset}_{offset:+06d}.jpg",
                "timestamp": "2020-09-01T20:00:00+00:00",
                "offset_s": offset,
                "label": int(offset >= 0),
                "score": max((b[4] for b in boxes), default=0.0),
                "boxes": json.dumps(boxes),
            }
        )
    return pd.DataFrame(out)


def test_tile_origin_centres_the_box_and_stays_inside_the_frame():
    assert tile_origin((900, 500, 960, 540), W, H, 640) == (610, 200)
    assert tile_origin((0, 0, 20, 20), W, H, 640) == (0, 0)
    assert tile_origin((1840, 1030, 1856, 1040), W, H, 640) == (W - 640, H - 640)


def test_select_tiles_keeps_only_early_frames_above_the_threshold():
    cloud = [100, 100, 200, 160, 0.4]
    frames = _frames(
        [
            ("s_a", -1200, [cloud]),
            ("s_a", -900, [[100, 100, 200, 160, 0.1]]),  # below the threshold
            ("s_a", -300, [cloud]),  # last 10 minutes before ignition: left out
            ("s_a", 60, [cloud]),  # after ignition: never a negative
        ]
    )
    tiles = select_tiles(frames, threshold=0.2, width=W, height=H)
    assert list(tiles.columns) == list(TILE_COLUMNS)
    assert tiles["offset_s"].tolist() == [-1200]
    assert (tiles["decision"] == "").all()
    assert tiles["tile"].iloc[0].startswith("tiles/s_a/")


def test_select_tiles_caps_frames_per_group_and_tiles_per_sequence():
    rows = []
    for t in range(10):
        offset = -3000 + 60 * t
        boxes = [[100 + 150 * g, 100, 200 + 150 * g, 160, 0.3 + 0.01 * g] for g in range(8)]
        rows.append(("s_b", offset, boxes))
    tiles = select_tiles(_frames(rows), 0.2, W, H, per_group=3, per_sequence=20)
    assert len(tiles) == 20
    assert tiles.groupby("group_id")["frame"].nunique().max() <= 3
    # groups are taken in turn: every group gets a tile before any gets a third one
    assert tiles["group_id"].nunique() == 8


def test_select_tiles_without_boxes_is_empty_with_the_columns():
    tiles = select_tiles(_frames([("s_c", -1200, [])]), 0.2, W, H)
    assert tiles.empty and list(tiles.columns) == list(TILE_COLUMNS)


def test_keep_decisions_carries_the_review_over_by_tile_id():
    frames = _frames([("s_a", -1200, [[100, 100, 200, 160, 0.4]])])
    tiles = select_tiles(frames, 0.2, W, H)
    previous = tiles.assign(decision="retirer")
    assert keep_decisions(tiles, previous)["decision"].tolist() == ["retirer"]
    assert keep_decisions(tiles, None)["decision"].tolist() == [""]


def test_cut_tile_returns_unchanged_pixels():
    image = np.arange(H * W * 3, dtype=np.uint32).reshape(H, W, 3)
    tile = cut_tile(image, 10, 20, 640)
    assert tile.shape == (640, 640, 3)
    assert np.array_equal(tile, image[20:660, 10:650])


def test_review_page_embeds_rows_and_preselects_nothing():
    frames = _frames(
        [
            ("s_a", -1200, [[100, 100, 200, 160, 0.4]]),
            ("s_a", -1140, [[1500, 600, 1600, 700, 0.5]]),
        ]
    )
    tiles = select_tiles(frames, 0.2, W, H).astype(str)
    groups = review_groups(tiles)
    assert len(groups) == 2
    for g in groups:
        x1, y1, x2, y2 = g["tiles"][0]["box"]
        assert 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1
    html = review_page(tiles)
    data = json.loads(re.search(r'id="data" type="application/json">(.*?)</script>', html).group(1))
    assert data["storageKey"] == storage_key(tiles)
    assert data["decisions"] == ["garder", "retirer"]
    rows = [t["row"] for g in data["groups"] for t in g["tiles"]]
    assert all(r["decision"] == "" for r in rows)
    assert "localStorage" in html and "try {" in html
