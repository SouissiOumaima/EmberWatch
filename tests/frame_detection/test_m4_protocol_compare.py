"""M4 comparison under member 1's protocol: grid threshold on val, check against metrics.json."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

# Stand-in for member 1's evaluate.py with the same interface (his code is on his branch).
FAKE_PROTOCOL = """
import numpy as np

def frame_metrics(labels, scores, threshold=0.5):
    labels, scores = np.asarray(labels), np.asarray(scores)
    hit = scores >= threshold
    tp = float((hit & (labels == 1)).sum())
    precision = tp / hit.sum() if hit.sum() else 0.0
    recall = tp / (labels == 1).sum()
    pos, neg = scores[labels == 1], scores[labels == 0]
    auc = float((pos[:, None] > neg[None, :]).mean())
    return {"precision": precision, "recall": recall, "auc": auc}

def sequence_metrics(predictions, k=2, n=3, threshold=0.5):
    hit = predictions[predictions["score"] >= threshold]
    detected = hit[hit["offset_s"] >= 0]["sequence_id"].nunique()
    false = hit[hit["offset_s"] < 0]["sequence_id"].nunique()
    total = predictions["sequence_id"].nunique()
    recall = detected / total
    precision = detected / (detected + false) if detected + false else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"sequences": float(total), "precision": precision, "recall": recall, "f1": f1,
            "false_alarm_sequences": float(false), "false_alarms_per_camera_day": float(false),
            "mean_time_to_detection_min": 1.0, "median_time_to_detection_min": 1.0}
"""


def load_script():
    spec = importlib.util.spec_from_file_location(
        "m4_protocol_compare", ROOT / "scripts" / "frame_detection" / "m4_protocol_compare.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def i4(version: str, seed: int, shift: float) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(6):
        for i, offset in enumerate(range(-300, 300, 60)):
            base = 0.15 if offset < 0 else 0.6
            rows.append(
                {
                    "schema_version": "1.0",
                    "model_version": version,
                    "sequence_id": f"seq{s}",
                    "fire_id": f"f{s}",
                    "camera_id": "cam",
                    "timestamp": pd.Timestamp(1000 + 60 * i, unit="s", tz="UTC").strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                    "offset_s": offset,
                    "label": int(offset >= 0),
                    "score": round(float(np.clip(base + shift + rng.normal(0, 0.15), 0, 1)), 4),
                }
            )
    return pd.DataFrame(rows)


def write_inputs(tmp_path: Path) -> tuple[Path, Path]:
    hadil, m2 = tmp_path / "hadil", tmp_path / "m2"
    hadil.mkdir()
    m2.mkdir()
    for split, seed in (("val", 0), ("test", 1)):
        i4("baseline@0", seed, 0.0).to_csv(hadil / f"baseline_predictions_{split}.csv", index=False)
        i4("m3@0", seed + 10, 0.1).to_csv(hadil / f"m3_t5_predictions_{split}.csv", index=False)
        i4("m2@0", seed + 20, -0.05).to_csv(
            m2 / f"frame_predictions_frame_{split}.csv", index=False
        )
    (m2 / "sel.json").write_text(json.dumps({"k": 2, "n": 5, "threshold": 0.3}))
    (tmp_path / "proto.py").write_text(FAKE_PROTOCOL)
    return hadil, m2


def run(script, tmp_path, hadil, m2, *extra):
    return script.main(
        [
            "--hadil-dir",
            str(hadil),
            "--m2-dir",
            str(m2),
            "--selection",
            str(m2 / "sel.json"),
            "--protocol-file",
            str(tmp_path / "proto.py"),
            "--out",
            str(tmp_path / "out"),
            *extra,
        ]
    )


def test_four_models_on_the_grid_then_check_passes(tmp_path):
    script = load_script()
    hadil, m2 = write_inputs(tmp_path)
    assert run(script, tmp_path, hadil, m2) == 0
    report = json.loads((tmp_path / "out" / "m4_protocol_comparison.json").read_text())
    assert list(report["models"]) == [
        "baseline ResNet-34",
        "M3",
        "M2 single frame",
        "M2 2 of 5 (double)",
    ]
    for row in report["models"].values():
        assert row["threshold"] in report["grid"]
        assert row["test"]["sequences"] == 6

    # a metrics.json built from this run passes the check; a changed threshold fails it
    def as_metrics(name):
        row = report["models"][name]
        test = row["test"]
        return {
            "tuned_threshold": row["threshold"],
            "test": {
                "tuned": {
                    "sequence": {m: test[m] for m in script.SEQUENCE_METRICS},
                    "frame": {"auc": test["frame_auc"]},
                }
            },
        }

    metrics = {"baseline": as_metrics("baseline ResNet-34"), "m3": as_metrics("M3")}
    (tmp_path / "metrics.json").write_text(json.dumps(metrics))
    assert run(script, tmp_path, hadil, m2, "--check-metrics", str(tmp_path / "metrics.json")) == 0
    metrics["m3"]["tuned_threshold"] += 0.05
    (tmp_path / "metrics.json").write_text(json.dumps(metrics))
    assert run(script, tmp_path, hadil, m2, "--check-metrics", str(tmp_path / "metrics.json")) == 2


def test_tie_on_val_f1_keeps_the_highest_threshold():
    script = load_script()

    class Flat:
        @staticmethod
        def sequence_metrics(frames, k, n, threshold):
            return {"f1": 0.5}

    assert script.choose_threshold(Flat, pd.DataFrame(), 2, 3) == 0.99


def test_different_frames_are_refused(tmp_path):
    script = load_script()
    hadil, m2 = write_inputs(tmp_path)
    test = pd.read_csv(hadil / "m3_t5_predictions_test.csv")
    test.iloc[1:].to_csv(hadil / "m3_t5_predictions_test.csv", index=False)
    assert run(script, tmp_path, hadil, m2) == 1
