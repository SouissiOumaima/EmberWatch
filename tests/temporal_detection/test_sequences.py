"""Tests for the FIgLib frame table, summary and frame-stack dataset (no images decoded)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from emberwatch.temporal_detection.data.sequences import (
    FRAME_COLUMNS,
    FrameStackDataset,
    find_sequence_folders,
    frame_table,
    sequence_summary,
)

T0 = 1_600_000_000


def _sequence(folder: Path, offsets: list[int]) -> Path:
    """Write empty frame files named <timestamp>_<offset>.jpg."""
    folder.mkdir(parents=True)
    for offset in offsets:
        (folder / f"{T0 + offset + 2400}_{offset:+06d}.jpg").write_bytes(b"")
    return folder


def _offsets(first: int, last: int, step: int = 60) -> list[int]:
    return list(range(first, last + 1, step))


@pytest.fixture
def local_root(tmp_path):
    """Local layout: <root>/<sequence>/<frames>."""
    root = tmp_path / "local"
    _sequence(root / "20160604_FIRE_rm-n-mobo-c", _offsets(-120, 120))  # 5 frames, 1 min
    _sequence(root / "20250823_Clubfire_starr-n-mobo-c", _offsets(-60, 60, 30))
    (root / "labels").mkdir()  # not a sequence
    (root / "20200831_FIRE_wc-n-mobo-c").mkdir()  # sequence name, but no labelled frame
    (root / "20200831_FIRE_wc-n-mobo-c" / "1598900418.jpg").write_bytes(b"")
    return root


@pytest.fixture
def kaggle_roots(tmp_path):
    """Kaggle layout: two datasets, <dataset>/<partN folder>/<sequence>/<sequence>/<frames>."""
    part1 = tmp_path / "input" / "figlib-1040x1856-part1"
    part2 = tmp_path / "input" / "figlib-1040x1856-part2"
    seq1, seq2 = "20160604_FIRE_rm-n-mobo-c", "20230709-FIRE-lp-n-mobo-c"
    _sequence(part1 / "figlib_1040x1856_part1" / seq1 / seq1, _offsets(-120, 120))
    _sequence(part2 / "figlib_1040x1856_part2" / seq2 / seq2, _offsets(-60, 60))
    (part1 / "figlib_1040x1856_part1" / "index.csv").write_text("sequence_id\n")
    return [part1, part2]


def _splits(*rows: tuple[str, str]) -> pd.DataFrame:
    return pd.DataFrame(
        [(s, s.rsplit("_", 1)[0], s.rsplit("_", 1)[-1], split) for s, split in rows],
        columns=["sequence_id", "fire_id", "camera_id", "split"],
    )


def test_find_local_layout(local_root):
    folders = find_sequence_folders(local_root)
    assert list(folders) == ["20160604_FIRE_rm-n-mobo-c", "20250823_Clubfire_starr-n-mobo-c"]
    assert folders["20160604_FIRE_rm-n-mobo-c"] == local_root / "20160604_FIRE_rm-n-mobo-c"


def test_find_kaggle_layout_over_two_roots(kaggle_roots):
    folders = find_sequence_folders(kaggle_roots)
    seq = "20160604_FIRE_rm-n-mobo-c"
    assert folders[seq] == kaggle_roots[0] / "figlib_1040x1856_part1" / seq / seq
    assert len(folders) == 2


def test_same_sequence_in_two_roots_is_an_error(tmp_path):
    seq = "20160604_FIRE_rm-n-mobo-c"
    _sequence(tmp_path / "a" / seq, [0])
    _sequence(tmp_path / "b" / seq, [0])
    with pytest.raises(ValueError, match="found twice"):
        find_sequence_folders([tmp_path / "a", tmp_path / "b"])


def test_missing_root(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_sequence_folders(tmp_path / "missing")


def test_frame_table_columns_order_and_labels(local_root):
    frames = frame_table(local_root)
    assert tuple(frames.columns) == FRAME_COLUMNS
    seq = frames[frames["sequence_id"] == "20160604_FIRE_rm-n-mobo-c"]
    assert seq["offset_s"].tolist() == [-120, -60, 0, 60, 120]
    assert seq["frame_index"].tolist() == [0, 1, 2, 3, 4]
    assert seq["label"].tolist() == [0, 0, 1, 1, 1]
    assert seq["timestamp"].is_monotonic_increasing
    assert (frames["split"] == "").all()


def test_frame_table_with_splits(kaggle_roots):
    splits = _splits(
        ("20160604_FIRE_rm-n-mobo-c", "train"),
        ("20230709-FIRE-lp-n-mobo-c", "test"),
    )
    frames = frame_table(kaggle_roots, splits=splits, require_all=True)
    assert frames.groupby("sequence_id")["split"].first().to_dict() == {
        "20160604_FIRE_rm-n-mobo-c": "train",
        "20230709-FIRE-lp-n-mobo-c": "test",
    }


def test_frame_table_keeps_only_split_sequences(local_root):
    splits = _splits(("20160604_FIRE_rm-n-mobo-c", "val"))
    frames = frame_table(local_root, splits=splits)
    assert set(frames["sequence_id"]) == {"20160604_FIRE_rm-n-mobo-c"}


def test_missing_split_sequence_warns_or_raises(local_root):
    splits = _splits(("20160604_FIRE_rm-n-mobo-c", "train"), ("20991231_FIRE_xx-n-mobo-c", "test"))
    with pytest.warns(UserWarning, match="1 sequences of the split not found"):
        frame_table(local_root, splits=splits)
    with pytest.raises(FileNotFoundError):
        frame_table(local_root, splits=splits, require_all=True)


def test_summary_intervals_and_gaps(tmp_path):
    root = tmp_path / "figlib"
    _sequence(root / "20160604_FIRE_rm-n-mobo-c", [-180, -120, -60, 60, 120])  # 0 missing
    _sequence(root / "20250823_Clubfire_starr-n-mobo-c", _offsets(-60, 60, 30))
    summary = sequence_summary(frame_table(root)).set_index("sequence_id")
    gap = summary.loc["20160604_FIRE_rm-n-mobo-c"]
    assert (gap["n_frames"], gap["n_before"], gap["n_smoke"]) == (5, 3, 2)
    assert (gap["interval_s"], gap["n_gaps"], gap["max_step_s"]) == (60, 1, 120)
    assert gap["first_smoke_offset_s"] == 60
    fast = summary.loc["20250823_Clubfire_starr-n-mobo-c"]
    assert (fast["interval_s"], fast["n_gaps"]) == (30, 0)


def _fake_loader(path: Path) -> np.ndarray:
    """A 1040 x 1856 frame filled with the frame's offset, to check which frame was read."""
    offset = int(path.stem.split("_")[1])
    return np.full((1040, 1856, 3), (offset + 1000) % 256, dtype=np.uint8)


def test_stacks_repeat_the_first_frame(local_root):
    frames = frame_table(local_root)
    seq = frames[frames["sequence_id"] == "20160604_FIRE_rm-n-mobo-c"]
    data = FrameStackDataset(seq, n_frames=3, tiles=False, loader=_fake_loader)
    assert len(data) == 5  # one stack per frame
    first = data[0]
    assert first["frames"].shape == (3, 1040, 1856, 3)
    assert first["dt_s"].tolist() == [0, 0]  # first frame repeated
    last = data[4]
    assert (last["offset_s"], last["label"], last["frame_index"]) == (120, 1, 4)
    assert last["dt_s"].tolist() == [60, 60]
    assert [int(f[0, 0, 0]) for f in last["frames"]] == [(o + 1000) % 256 for o in (0, 60, 120)]


def test_stacks_skip_and_follow_existing_frames(tmp_path):
    root = tmp_path / "figlib"
    _sequence(root / "20160604_FIRE_rm-n-mobo-c", [-180, -120, -60, 60, 120])
    data = FrameStackDataset(
        frame_table(root), n_frames=2, tiles=False, pad="skip", loader=_fake_loader
    )
    assert len(data) == 4
    assert data[2]["dt_s"].tolist() == [120]  # the frame at offset 0 is missing
    assert data[2]["label"] == 1


def test_stacks_never_mix_sequences(local_root):
    data = FrameStackDataset(frame_table(local_root), n_frames=2, tiles=False, loader=_fake_loader)
    first_of_second = data[5]  # Clubfire comes after the 5 rm-n frames
    assert first_of_second["sequence_id"] == "20250823_Clubfire_starr-n-mobo-c"
    assert first_of_second["dt_s"].tolist() == [0]


def test_tiles_shape(local_root):
    frames = frame_table(local_root)
    data = FrameStackDataset(frames, n_frames=2, loader=_fake_loader)
    assert data[0]["tiles"].shape == (2, 45, 224, 224, 3)


def test_invalid_arguments(local_root):
    frames = frame_table(local_root)
    with pytest.raises(ValueError):
        FrameStackDataset(frames, n_frames=0)
    with pytest.raises(ValueError):
        FrameStackDataset(frames, pad="zeros")


def test_summary_script(local_root, tmp_path, capsys):
    from scripts.temporal_detection import summarize_figlib

    out = tmp_path / "summary.csv"
    args = [str(local_root), "--splits", str(tmp_path / "none.csv"), "--out", str(out)]
    assert summarize_figlib.main(args) == 0
    printed = capsys.readouterr().out
    assert "sequences" in printed and "30.0" in printed and "60.0" in printed
    assert len(pd.read_csv(out)) == 2
