import json
from pathlib import Path

import pandas as pd
import pytest

from emberwatch.common.contracts import Box
from emberwatch.frame_detection.figlib_predictions import (
    DETECTION_COLUMNS,
    check_run_metadata,
    detect_frames,
    load_detections,
    split_frames,
)

VAL_SEQ = "20200608_FIRE_rm-w-mobo-c"
TEST_SEQ = "20180717_otay_om-s-mobo-c"
OTHER_TEST_SEQ = "20180718_FIRE_syp-w-mobo-c"
T0 = 1_529_250_000


def _make_figlib(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "figlib"
    for seq in (VAL_SEQ, TEST_SEQ):
        (root / seq).mkdir(parents=True)
        for offset in (-120, -60, 0, 60):
            (root / seq / f"{T0 + offset}_{offset:+06d}.jpg").write_bytes(b"")
    splits = tmp_path / "splits.csv"
    pd.DataFrame(
        [
            (VAL_SEQ, "20200608_FIRE", "rm-w-mobo-c", "val"),
            (TEST_SEQ, "20180717_otay", "om-s-mobo-c", "test"),
            (OTHER_TEST_SEQ, "20180718_FIRE", "syp-w-mobo-c", "test"),
        ],
        columns=["sequence_id", "fire_id", "camera_id", "split"],
    ).to_csv(splits, index=False)
    return root, splits


def test_split_frames_keeps_the_split_and_lists_missing(tmp_path):
    root, splits = _make_figlib(tmp_path)
    frames, missing = split_frames(root, splits, "test")
    assert set(frames["sequence_id"]) == {TEST_SEQ}
    assert missing == [OTHER_TEST_SEQ]
    assert frames["label"].tolist() == [0, 0, 1, 1]


def test_detect_frames_writes_one_row_per_frame_and_resumes(tmp_path):
    root, splits = _make_figlib(tmp_path)
    frames, _ = split_frames(root, splits, "test")
    out = tmp_path / "out" / "detections.csv"
    seen = []

    def detect(path):
        seen.append(path.name)
        offset = int(path.stem.split("_")[1])
        return [(Box(x1=1, y1=2, x2=30, y2=40), 0.8)] if offset >= 0 else []

    assert detect_frames(frames, detect, out) == 4
    assert detect_frames(frames, detect, out) == 0  # cached: nothing recomputed
    assert len(seen) == 4

    rows = load_detections(out)
    assert list(rows.columns) == list(DETECTION_COLUMNS)
    assert rows["score"].tolist() == [0.0, 0.0, 0.8, 0.8]
    assert rows["offset_s"].tolist() == [-120, -60, 0, 60]
    assert rows["timestamp"].iloc[2].endswith("Z")
    assert json.loads(rows["boxes"].iloc[2]) == [[1.0, 2.0, 30.0, 40.0, 0.8]]


def test_check_run_metadata_refuses_other_settings(tmp_path):
    meta_path = tmp_path / "run.json"
    check_run_metadata(meta_path, {"conf": 0.05, "weights_sha256": "abc"})
    check_run_metadata(meta_path, {"conf": 0.05, "weights_sha256": "abc"})  # same: fine
    with pytest.raises(ValueError, match="weights_sha256"):
        check_run_metadata(meta_path, {"conf": 0.05, "weights_sha256": "def"})
