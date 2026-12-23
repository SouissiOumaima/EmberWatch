"""Compare two per-frame prediction files in the I4 format (M2 baseline vs M3), same protocol.

Both files hold one online score per frame of the FIgLib test split (`score`: the 2-of-5
persistence score for M2, the model output for M3). Each model alerts when its score reaches
its own threshold, chosen beforehand on val (never on test); an optional k-of-n rule can be
applied on top (member 1 uses k = 2, n = 3 for M3). The metrics are those of
`persistence_baseline`: frame precision / recall / F1, AP, and the sequence metrics of the M3
protocol (false alarms before ignition per camera-day, detected share, median delay).

The models are compared on the frames both files cover (same sequence and offset), and each
on all of its own frames. The curve "false alarms per camera-day vs recall" on test is an
analysis of the trade-off (M4: false alarms at equal recall), not a choice of threshold.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from emberwatch.frame_detection.persistence_baseline import (
    add_persistence,
    average_precision,
    best_f1_threshold,
    frame_metrics,
    sequence_metrics,
)

I4_COLUMNS = (
    "schema_version",
    "model_version",
    "sequence_id",
    "fire_id",
    "camera_id",
    "timestamp",
    "offset_s",
    "label",
    "score",
)
KEY = ["sequence_id", "offset_s"]


def read_i4(path) -> pd.DataFrame:
    """An I4 file, checked: columns, one model_version, scores in [0, 1], unique frames."""
    frames = pd.read_csv(path, dtype={"sequence_id": str, "camera_id": str, "fire_id": str})
    missing = [c for c in I4_COLUMNS if c not in frames.columns]
    if missing:
        raise ValueError(f"{path}: missing I4 columns {missing}")
    versions = frames["model_version"].unique()
    if len(versions) != 1:
        raise ValueError(f"{path}: expected one model_version, got {list(versions)}")
    if not frames["score"].between(0, 1).all():
        raise ValueError(f"{path}: scores outside [0, 1]")
    if frames.duplicated(KEY).any():
        raise ValueError(f"{path}: several rows for the same sequence_id and offset_s")
    frames["offset_s"] = frames["offset_s"].astype(int)
    frames["label"] = frames["label"].astype(int)
    return frames.sort_values(["sequence_id", "timestamp"], ignore_index=True)


def threshold_on_val(val: pd.DataFrame, k: int = 1, n: int = 1) -> float:
    """Threshold with the best frame F1 on val (decision on the k-of-n persistence score)."""
    scored = add_persistence(val, k, n)
    tau, _ = best_f1_threshold(scored["label"].to_numpy(), scored["persistence_score"].to_numpy())
    return float(tau)


def evaluate_scores(frames: pd.DataFrame, threshold: float, k: int = 1, n: int = 1) -> dict:
    """Frame and sequence metrics of `score >= threshold` after an optional k-of-n rule."""
    scored = add_persistence(frames, k, n)
    labels = scored["label"].to_numpy()
    scores = scored["persistence_score"].to_numpy()
    return {
        **frame_metrics(labels, scores >= threshold),
        "average_precision": average_precision(labels, scores),
        **sequence_metrics(frames, k, n, threshold),
        "threshold": float(threshold),
        "k": k,
        "n": n,
    }


def common_frames(a: pd.DataFrame, b: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rows of a and b for the frames both cover (same sequence_id and offset_s)."""
    keys = a[KEY].merge(b[KEY], on=KEY)
    return (
        a.merge(keys, on=KEY).sort_values(["sequence_id", "timestamp"], ignore_index=True),
        b.merge(keys, on=KEY).sort_values(["sequence_id", "timestamp"], ignore_index=True),
    )


def recall_false_alarm_curve(frames: pd.DataFrame, k: int = 1, n: int = 1, points: int = 50):
    """Frame recall and false alarms per camera-day over a range of thresholds (test analysis)."""
    scored = add_persistence(frames, k, n)
    values = np.unique(scored["persistence_score"].to_numpy())
    values = values[values > 0]
    if len(values) > points:
        values = np.quantile(values, np.linspace(0, 1, points))
    rows = []
    labels = scored["label"].to_numpy()
    scores = scored["persistence_score"].to_numpy()
    for tau in np.unique(values):
        fm = frame_metrics(labels, scores >= tau)
        sm = sequence_metrics(frames, k, n, float(tau))
        rows.append(
            {
                "threshold": float(tau),
                "recall": fm["recall"],
                "precision": fm["precision"],
                "false_alarms_per_camera_day": sm["false_alarms_per_camera_day"],
                "median_delay_min": sm["median_delay_min"],
            }
        )
    return pd.DataFrame(rows)


def false_alarms_at_recall(curve: pd.DataFrame, recall: float) -> float:
    """Fewest false alarms per camera-day among thresholds whose frame recall >= `recall`."""
    ok = curve[curve["recall"] >= recall]
    return float(ok["false_alarms_per_camera_day"].min()) if len(ok) else float("nan")
