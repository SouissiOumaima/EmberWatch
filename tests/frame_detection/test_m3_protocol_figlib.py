"""M2 under member 1's protocol: threshold chosen on val, frozen, applied to test."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

# Stand-in for member 1's evaluate.py with the same interface (his code is on his branch).
FAKE_PROTOCOL = """
def sequence_metrics(predictions, k=2, n=3, threshold=0.5):
    hit = predictions[predictions["score"] >= threshold]
    detected = hit[hit["offset_s"] >= 0]["sequence_id"].nunique()
    false = hit[hit["offset_s"] < 0]["sequence_id"].nunique()
    total = predictions["sequence_id"].nunique()
    recall = detected / total
    precision = detected / (detected + false) if detected + false else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1,
            "false_alarm_sequences": float(false), "false_alarms_per_camera_day": float(false),
            "mean_time_to_detection_min": 1.0, "median_time_to_detection_min": 1.0}
"""


def detections(seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(6):
        for i, offset in enumerate(range(-300, 300, 60)):
            score = rng.uniform(0.0, 0.3) if offset < 0 else rng.uniform(0.4, 0.9)
            rows.append(
                {
                    "sequence_id": f"seq{s}",
                    "fire_id": f"f{s}",
                    "camera_id": "cam",
                    "frame": f"{1000 + i}_{offset:+06d}.jpg",
                    "timestamp": pd.Timestamp(1000 + 60 * i, unit="s", tz="UTC").strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                    "offset_s": offset,
                    "label": int(offset >= 0),
                    "n_boxes": 1,
                    "score": round(score, 4),
                    "boxes": "[]",
                }
            )
    return pd.DataFrame(rows)


def test_threshold_from_val_then_test_report(tmp_path):
    for split, seed in (("val", 0), ("test", 1)):
        detections(seed).to_csv(tmp_path / f"figlib_detections_{split}.csv", index=False)
    (tmp_path / "sel.json").write_text(json.dumps({"k": 2, "n": 5, "threshold": 0.3}))
    (tmp_path / "proto.py").write_text(FAKE_PROTOCOL)
    spec = importlib.util.spec_from_file_location(
        "m3_protocol_figlib", ROOT / "scripts" / "frame_detection" / "m3_protocol_figlib.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    out = tmp_path / "out"
    args = ["--protocol-file", str(tmp_path / "proto.py"), "--detections", str(tmp_path)]
    assert script.main([*args, "--selection", str(tmp_path / "sel.json"), "--out", str(out)]) == 0
    report = json.loads((out / "m3_protocol_report.json").read_text())
    single = [r for r in report["results"] if r["scores"] == "single frame"]
    chosen = next(r for r in single if r["threshold_source"] == "val")
    # every val negative is below 0.3 and every positive above 0.4: val F1 = 1 at the highest
    # threshold that still detects all sequences, which is then applied unchanged to test
    assert chosen["val"]["f1"] == 1.0 and 0.3 < chosen["threshold"] <= 0.9
    assert {r["threshold_source"] for r in report["results"]} == {"val", "M3 default"}
    assert "M2 on FIgLib test" in (out / "m3_protocol_report.md").read_text()
