from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from emberwatch.temporal_detection.data.figlib import (
    SPLIT_COLUMNS,
    index_sequences,
    leakage_report,
    make_splits,
    parse_frame_name,
    parse_sequence_name,
    tile_frame,
)

# Fire 20190610_Pauma is seen by two cameras: both sequences must stay in the same split.
SEQUENCES = {
    "20160604_FIRE_rm-n-mobo-c": 1465065308,
    "20170520_FIRE_lp-s-mobo-c": 1495300000,
    "20190610_Pauma_bh-w-mobo-c": 1560180000,
    "20190610_Pauma_ml-n-mobo-c": 1560180010,
    "20200822_BrattonFire_lp-e-iqeye": 1598100000,
}
OFFSETS = [-120, -60, 0, 60, 120]


@pytest.fixture
def figlib_root(tmp_path):
    for name, start in SEQUENCES.items():
        seq = tmp_path / name
        seq.mkdir()
        for offset in OFFSETS:
            (seq / f"{start + offset}_{offset:+06d}.jpg").write_bytes(b"")
        (seq / "timelapse.mp4").write_bytes(b"")  # not a frame: ignored
    (tmp_path / "labels").mkdir()  # not a sequence: ignored
    return tmp_path


def test_parse_sequence_name():
    assert parse_sequence_name("20160604_FIRE_rm-n-mobo-c") == ("20160604_FIRE", "rm-n-mobo-c")
    with pytest.raises(ValueError):
        parse_sequence_name("labels")


def test_parse_frame_name():
    timestamp, offset = parse_frame_name("1465065308_-02400.jpg")
    assert timestamp == datetime(2016, 6, 4, 18, 35, 8, tzinfo=UTC)
    assert offset == -2400
    assert parse_frame_name("1465065308_+00000.jpg")[1] == 0
    assert parse_frame_name("timelapse.mp4") is None


def test_index_lists_every_frame_in_time_order(figlib_root):
    index = index_sequences(figlib_root)
    assert len(index) == len(SEQUENCES) * len(OFFSETS)
    assert set(index["sequence_id"]) == set(SEQUENCES)
    for _, frames in index.groupby("sequence_id"):
        assert frames["timestamp"].is_monotonic_increasing


def test_frame_at_offset_zero_is_smoke(figlib_root):
    index = index_sequences(figlib_root)
    labels = dict(zip(index["offset_s"], index["label"], strict=False))
    assert labels == {-120: 0, -60: 0, 0: 1, 60: 1, 120: 1}


def test_index_can_exclude_sequences(figlib_root):
    index = index_sequences(figlib_root, exclude={"20160604_FIRE_rm-n-mobo-c"})
    assert "20160604_FIRE_rm-n-mobo-c" not in set(index["sequence_id"])


def test_index_missing_root(tmp_path):
    with pytest.raises(FileNotFoundError):
        index_sequences(tmp_path / "missing")


def test_splits_have_i1_columns_and_one_row_per_sequence(figlib_root):
    splits = make_splits(index_sequences(figlib_root), val_frac=0.25, test_frac=0.25)
    assert tuple(splits.columns) == SPLIT_COLUMNS
    assert len(splits) == len(SEQUENCES)
    assert set(splits["split"]) <= {"train", "val", "test"}


def test_splits_keep_each_fire_in_one_split(figlib_root):
    index = index_sequences(figlib_root)
    for seed in range(20):
        splits = make_splits(index, val_frac=0.25, test_frac=0.25, seed=seed)
        report = leakage_report(splits)
        assert report["ok"], report["leaking_fires"]


def test_splits_are_reproducible(figlib_root):
    index = index_sequences(figlib_root)
    first = make_splits(index, seed=3)
    second = make_splits(index, seed=3)
    assert first.equals(second)


def test_leakage_report_detects_a_leak():
    splits = pd.DataFrame(
        {
            "sequence_id": ["a_cam1", "a_cam2"],
            "fire_id": ["fire_a", "fire_a"],
            "camera_id": ["cam1", "cam2"],
            "split": ["train", "test"],
        }
    )
    report = leakage_report(splits)
    assert not report["ok"]
    assert report["leaking_fires"] == ["fire_a"]


def test_invalid_fractions(figlib_root):
    with pytest.raises(ValueError):
        make_splits(index_sequences(figlib_root), val_frac=0.6, test_frac=0.5)


def test_tiling_matches_smokeynet_layout():
    frame = np.zeros((1040, 1856, 3), dtype=np.uint8)
    tiles, corners = tile_frame(frame, tile_size=224, overlap=20)
    assert tiles.shape == (45, 224, 224, 3)
    assert corners[0] == (0, 0)
    assert corners[-1] == (1040 - 224, 1856 - 224)


def test_tiles_cover_the_whole_frame():
    frame = np.zeros((500, 700, 3), dtype=np.uint8)
    _, corners = tile_frame(frame, tile_size=224, overlap=20)
    covered = np.zeros(frame.shape[:2], dtype=bool)
    for y, x in corners:
        covered[y : y + 224, x : x + 224] = True
    assert covered.all()


def test_tile_content_is_copied_from_the_frame():
    frame = np.arange(300 * 300 * 1, dtype=np.int32).reshape(300, 300, 1)
    tiles, corners = tile_frame(frame, tile_size=224, overlap=20)
    for tile, (y, x) in zip(tiles, corners, strict=True):
        assert np.array_equal(tile, frame[y : y + 224, x : x + 224])


@pytest.mark.parametrize(
    ("shape", "overlap"),
    [((100, 100, 3), 20), ((300, 300), 20), ((300, 300, 3), 224)],
)
def test_tiling_rejects_bad_inputs(shape, overlap):
    with pytest.raises(ValueError):
        tile_frame(np.zeros(shape), tile_size=224, overlap=overlap)
