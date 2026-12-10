import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from emberwatch.frame_detection.model_comparison import (
    common_frames,
    evaluate_scores,
    false_alarms_at_recall,
    read_i4,
    recall_false_alarm_curve,
    threshold_on_val,
)

ROOT = Path(__file__).resolve().parents[2]


def synthetic_i4(version: str, seed: int, noise: float, n_seq: int = 6, drop_first: int = 0):
    """Synthetic I4 rows: 40 frames before ignition and 20 after, one per minute."""
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(n_seq):
        seq = f"2019060{s}_FIRE_cam{s}"
        for t, offset in enumerate(range(-2400, 1200, 60)):
            if t < drop_first:
                continue
            label = int(offset >= 0)
            base = 0.15 + 0.6 * label * min(1.0, (offset + 60) / 600)
            score = float(np.clip(base + rng.normal(0, noise), 0, 1))
            rows.append(
                {
                    "schema_version": "1.0",
                    "model_version": version,
                    "sequence_id": seq,
                    "fire_id": seq[:14],
                    "camera_id": f"cam{s}",
                    "timestamp": pd.Timestamp("2019-06-01T20:00:00Z")
                    + pd.Timedelta(seconds=offset + 2400 + 86400 * s),
                    "offset_s": offset,
                    "label": label,
                    "score": round(score, 4),
                }
            )
    frames = pd.DataFrame(rows)
    frames["timestamp"] = frames["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return frames


def test_read_i4_checks_the_format(tmp_path):
    good = synthetic_i4("m2@0.1", 0, 0.05)
    good.to_csv(tmp_path / "ok.csv", index=False)
    assert len(read_i4(tmp_path / "ok.csv")) == len(good)
    good.drop(columns="score").to_csv(tmp_path / "no_score.csv", index=False)
    with pytest.raises(ValueError, match="missing"):
        read_i4(tmp_path / "no_score.csv")
    pd.concat([good, good.head(1)]).to_csv(tmp_path / "dup.csv", index=False)
    with pytest.raises(ValueError, match="same sequence_id"):
        read_i4(tmp_path / "dup.csv")
    good.assign(score=good["score"] + 2).to_csv(tmp_path / "range.csv", index=False)
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        read_i4(tmp_path / "range.csv")


def test_common_frames_keeps_only_shared_frames():
    m2 = synthetic_i4("m2@0.1", 0, 0.05)
    m3 = synthetic_i4("m3@0.1", 1, 0.05, drop_first=2)  # a frame stack needs past frames
    a, b = common_frames(m2, m3)
    assert len(a) == len(b) == len(m3)
    assert (
        a[["sequence_id", "offset_s"]].to_numpy() == b[["sequence_id", "offset_s"]].to_numpy()
    ).all()


def test_threshold_from_val_and_metrics_on_test():
    val, test = synthetic_i4("m3@0.1", 2, 0.05), synthetic_i4("m3@0.1", 3, 0.05)
    tau = threshold_on_val(val)
    metrics = evaluate_scores(test, tau)
    assert 0 < tau < 1
    assert metrics["detection_rate"] == 1.0
    assert metrics["recall"] > 0.5 and metrics["precision"] > 0.5
    # a k-of-n rule on top can only make alerts later and rarer
    strict = evaluate_scores(test, tau, k=2, n=3)
    assert strict["false_alarms_per_camera_day"] <= metrics["false_alarms_per_camera_day"]
    assert strict["median_delay_min"] >= metrics["median_delay_min"]


def test_noisier_model_has_more_false_alarms_at_equal_recall():
    clean = recall_false_alarm_curve(synthetic_i4("a", 4, 0.03))
    noisy = recall_false_alarm_curve(synthetic_i4("b", 4, 0.2))
    assert false_alarms_at_recall(clean, 0.6) < false_alarms_at_recall(noisy, 0.6)
    assert np.isnan(false_alarms_at_recall(clean, 1.01))


def test_script_end_to_end_on_synthetic_files(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "compare_m2_m3", ROOT / "scripts" / "frame_detection" / "compare_m2_m3.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    synthetic_i4("yolo-smoke-sahi-k2of5@0.1", 5, 0.05).to_csv(tmp_path / "m2.csv", index=False)
    synthetic_i4("m3-test@0.1", 6, 0.05, drop_first=2).to_csv(tmp_path / "m3.csv", index=False)
    synthetic_i4("m3-test@0.1", 7, 0.05, drop_first=2).to_csv(tmp_path / "m3_val.csv", index=False)
    (tmp_path / "sel.json").write_text(json.dumps({"k": 2, "n": 5, "threshold": 0.3}))
    out = tmp_path / "out"
    code = script.main(
        [
            "--m2", str(tmp_path / "m2.csv"),
            "--m2-selection", str(tmp_path / "sel.json"),
            "--m3", str(tmp_path / "m3.csv"),
            "--m3-val", str(tmp_path / "m3_val.csv"),
            "--m3-k", "2", "--m3-n", "3",
            "--out", str(out),
        ]
    )  # fmt: skip
    assert code == 0
    report = json.loads((out / "comparison.json").read_text())
    assert report["common"]["n_sequences"] == 6
    assert report["models"]["m2"]["common"]["threshold"] == 0.3
    assert report["models"]["m3"]["common"]["k"] == 2
    assert "Fausses alertes / caméra-jour" in (out / "comparison.md").read_text(encoding="utf-8")
    assert (out / "curve_m3.csv").exists()
