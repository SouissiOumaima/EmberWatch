"""Single-frame I4 export: the score is the frame's own score, no persistence."""

import importlib.util
from pathlib import Path

import pandas as pd

from emberwatch.frame_detection.persistence_baseline import I4_COLUMNS

ROOT = Path(__file__).resolve().parents[2]


def test_single_frame_scores_are_exported_unchanged(tmp_path):
    rows = [
        ("s1", -60, 0.3),
        ("s1", 0, 0.0),
        ("s1", 60, 0.9),
        ("s2", -60, 0.2),
    ]
    frames = pd.DataFrame(
        {
            "sequence_id": [r[0] for r in rows],
            "fire_id": "f",
            "camera_id": "cam",
            "frame": [f"{1000 + r[1]}_{r[1]:+06d}.jpg" for r in rows],
            "timestamp": pd.to_datetime([1000 + r[1] for r in rows], unit="s", utc=True).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "offset_s": [r[1] for r in rows],
            "label": [int(r[1] >= 0) for r in rows],
            "n_boxes": [int(r[2] > 0) for r in rows],
            "score": [r[2] for r in rows],
            "boxes": "[]",
        }
    )
    for split in ("val", "test"):
        frames.to_csv(tmp_path / f"figlib_detections_{split}.csv", index=False)
    spec = importlib.util.spec_from_file_location(
        "export_frame_i4", ROOT / "scripts" / "frame_detection" / "export_frame_i4.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    out = tmp_path / "out"
    assert script.main(["--detections", str(tmp_path), "--out", str(out)]) == 0
    i4 = pd.read_csv(out / "frame_predictions_frame_test.csv")
    assert list(i4.columns) == list(I4_COLUMNS)
    assert set(i4["model_version"]) == {"yolo-smoke-sahi-frame@0.1"}
    assert i4.sort_values(["sequence_id", "offset_s"])["score"].tolist() == [0.3, 0.0, 0.9, 0.2]
    assert (
        (out / "frame_predictions_frame_val.csv.sha256")
        .read_text()
        .endswith("frame_predictions_frame_val.csv\n")
    )
