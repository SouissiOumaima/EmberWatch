"""Analysis curves of the frame detector on FIgLib (M4): trade-offs and where false positives occur.

- Frame-level precision-recall curve of a score (single frame or k-of-n persistence score).
- False alarms per camera-day against the median detection delay, over a range of thresholds,
  in the protocol of `persistence_baseline.sequence_metrics` (same as M3's evaluation).
- Where false positives occur on frames before ignition: by local hour, by camera, by box size.
  No category is used: the M4 categories of the gallery wait for the human validation.

The curves are analyses on test; thresholds are still chosen on val only.
"""

from __future__ import annotations

import json
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from emberwatch.frame_detection.persistence_baseline import add_persistence, sequence_metrics

LOCAL_TZ = ZoneInfo("America/Los_Angeles")  # HPWREN cameras, Southern California
SIZE_BINS = (0, 16, 32, 64, 128, 256, np.inf)  # side of the box, sqrt(w * h), in pixels
SIZE_LABELS = ("< 16", "16-32", "32-64", "64-128", "128-256", ">= 256")


def pr_curve(labels, scores) -> pd.DataFrame:
    """Precision and recall for every distinct positive score taken as threshold (score >= t)."""
    y = np.asarray(labels, dtype=bool)
    s = np.asarray(scores, dtype=float)
    order = np.argsort(-s, kind="mergesort")
    s_sorted, y_sorted = s[order], y[order]
    tp = np.cumsum(y_sorted)
    fp = np.cumsum(~y_sorted)
    last = np.r_[np.flatnonzero(np.diff(s_sorted)), len(s_sorted) - 1]  # last index per value
    keep = last[s_sorted[last] > 0]
    total = max(int(y.sum()), 1)
    return pd.DataFrame(
        {
            "threshold": s_sorted[keep],
            "precision": tp[keep] / (tp[keep] + fp[keep]),
            "recall": tp[keep] / total,
        }
    )


def delay_false_alarm_curve(
    frames: pd.DataFrame, k: int, n: int, thresholds: np.ndarray | None = None, points: int = 60
) -> pd.DataFrame:
    """False alarms per camera-day, detected share and median delay for a range of thresholds."""
    if thresholds is None:
        scored = add_persistence(frames, k, n)
        values = np.unique(scored["persistence_score"].to_numpy())
        values = values[values > 0]
        thresholds = np.unique(np.quantile(values, np.linspace(0, 1, points)))
    rows = []
    for tau in thresholds:
        m = sequence_metrics(frames, k, n, float(tau))
        rows.append(
            {
                "threshold": float(tau),
                "false_alarms_per_camera_day": m["false_alarms_per_camera_day"],
                "median_delay_min": m["median_delay_min"],
                "detection_rate": m["detection_rate"],
                "false_alarm_rate": m["false_alarm_rate"],
            }
        )
    return pd.DataFrame(rows)


def false_positive_frames(frames: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Frames before ignition, with local hour and the boxes >= threshold (one row per frame)."""
    before = frames[frames["offset_s"] < 0].copy()
    local = pd.to_datetime(before["timestamp"], utc=True).dt.tz_convert(LOCAL_TZ)
    before["hour"] = local.dt.hour
    before["fp_boxes"] = [
        [b for b in json.loads(boxes) if b[4] >= threshold] for boxes in before["boxes"]
    ]
    before["false_positive"] = before["fp_boxes"].map(bool)
    return before


def by_hour(fp_frames: pd.DataFrame) -> pd.DataFrame:
    """Per local hour: frames observed before ignition, frames with a false positive, rate."""
    out = fp_frames.groupby("hour").agg(
        frames=("false_positive", "size"), fp_frames=("false_positive", "sum")
    )
    out["rate"] = out["fp_frames"] / out["frames"]
    return out.reset_index()


def by_camera(fp_frames: pd.DataFrame) -> pd.DataFrame:
    """Per camera: frames before ignition, frames with a false positive, rate (highest first)."""
    out = fp_frames.groupby("camera_id").agg(
        sequences=("sequence_id", "nunique"),
        frames=("false_positive", "size"),
        fp_frames=("false_positive", "sum"),
    )
    out["rate"] = out["fp_frames"] / out["frames"]
    return out.sort_values(["rate", "fp_frames"], ascending=False).reset_index()


def by_box_size(fp_frames: pd.DataFrame) -> pd.DataFrame:
    """False-positive boxes per size class (side = sqrt(width * height), pixels of 1040 x 1856)."""
    sides = [
        float(np.sqrt(max(b[2] - b[0], 0) * max(b[3] - b[1], 0)))
        for boxes in fp_frames["fp_boxes"]
        for b in boxes
    ]
    classes = pd.cut(pd.Series(sides, dtype=float), SIZE_BINS, labels=SIZE_LABELS, right=False)
    counts = classes.value_counts().reindex(SIZE_LABELS, fill_value=0)
    total = int(counts.sum())
    return pd.DataFrame(
        {
            "size_px": list(SIZE_LABELS),
            "boxes": counts.to_numpy(),
            "share": counts.to_numpy() / total if total else 0.0,
        }
    )
