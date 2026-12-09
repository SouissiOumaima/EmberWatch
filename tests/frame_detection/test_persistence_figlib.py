import json

import pandas as pd

from emberwatch.frame_detection.figlib_predictions import DETECTION_COLUMNS, file_sha256
from emberwatch.frame_detection.persistence_baseline import I4_COLUMNS
from scripts.frame_detection.persistence_figlib import main

META = {"weights_sha256": "abc", "conf": 0.05, "slice_size": 640, "overlap": 0.2}
SEQUENCES = {
    "val": [
        ("20200608_FIRE_rm-w-mobo-c", "20200608_FIRE", "rm-w-mobo-c"),
        ("20200705_FIRE_bm-w-mobo-c", "20200705_FIRE", "bm-w-mobo-c"),
    ],
    "test": [
        ("20180717_otay_om-s-mobo-c", "20180717_otay", "om-s-mobo-c"),
        ("20180726_FIRE_so-n-mobo-c", "20180726_FIRE", "so-n-mobo-c"),
    ],
}
SCORES = [0.0, 0.9, 0.0, 0.0, 0.9, 0.0, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6]


def _write_cache(path, sequences):
    rows = []
    for seq, fire, camera in sequences:
        for i, score in enumerate(SCORES):
            offset = (i - 6) * 60
            rows.append(
                {
                    "sequence_id": seq,
                    "fire_id": fire,
                    "camera_id": camera,
                    "frame": f"{1_500_000_000 + i * 60}_{offset:+06d}.jpg",
                    "timestamp": f"2018-07-17T10:{i:02d}:00Z",
                    "offset_s": offset,
                    "label": int(offset >= 0),
                    "n_boxes": int(score > 0),
                    "score": score,
                    "boxes": "[]",
                }
            )
    pd.DataFrame(rows, columns=list(DETECTION_COLUMNS)).to_csv(path, index=False)
    path.with_suffix(".json").write_text(json.dumps(META), encoding="utf-8")


def _setup(tmp_path, drop_test_sequence=False):
    det = tmp_path / "det"
    det.mkdir()
    _write_cache(det / "figlib_detections_val.csv", SEQUENCES["val"])
    test = SEQUENCES["test"][:1] if drop_test_sequence else SEQUENCES["test"]
    _write_cache(det / "figlib_detections_test.csv", test)
    splits = tmp_path / "splits.csv"
    pd.DataFrame(
        [(s, f, c, split) for split, seqs in SEQUENCES.items() for s, f, c in seqs],
        columns=["sequence_id", "fire_id", "camera_id", "split"],
    ).to_csv(splits, index=False)
    return [
        "--detections",
        str(det),
        "--splits",
        str(splits),
        "--out",
        str(tmp_path / "out"),
        "--max-n",
        "3",
    ]


def test_end_to_end_selection_i4_and_report(tmp_path):
    assert main(_setup(tmp_path)) == 0
    out = tmp_path / "out"

    selection = json.loads((out / "persistence_selection.json").read_text("utf-8"))
    assert selection["k"] >= 2 and selection["val_missing"] == []

    i4 = pd.read_csv(out / "frame_predictions.csv")
    assert tuple(i4.columns) == I4_COLUMNS
    assert len(i4) == 2 * len(SCORES)

    report = json.loads((out / "figlib_persistence_report.json").read_text("utf-8"))
    assert report["i4"]["sha256"] == file_sha256(out / "frame_predictions.csv")
    assert report["i4"]["model_version"] == i4["model_version"].iloc[0]
    assert report["incomplete"] is False
    assert report["best_k_ge_2"]["k"] >= 2
    assert set(report["test"]) == {"all", "unseen cameras"}
    assert "SHA-256" in (out / "figlib_persistence_report.md").read_text("utf-8")


def test_refuses_incomplete_test_unless_allowed(tmp_path):
    args = _setup(tmp_path, drop_test_sequence=True)
    assert main(args) == 1
    assert not (tmp_path / "out" / "frame_predictions.csv").exists()
    assert main([*args, "--allow-incomplete"]) == 0
    report = json.loads((tmp_path / "out" / "figlib_persistence_report.json").read_text("utf-8"))
    assert report["incomplete"] is True
