"""YOLO + persistence baseline on FIgLib (work package 2.4, interface I4).

The single-frame score of a frame is the best YOLO + SAHI confidence. The persistence score
at time t is the k-th largest single-frame score among the last n frames up to t (frames
before the start of the sequence count as 0). By construction

    persistence_score[t] >= tau  <=>  at least k of the last n scores are >= tau,

which is the condition of `emberwatch.common.persistence.KOfNAlertRule`; the score therefore
carries the k-of-n rule for every threshold, and it only uses frames up to t (strictly online).
k, n and tau are chosen on FIgLib val only, by the frame-level F1.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from emberwatch.common.persistence import KOfNAlertRule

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
SCHEMA_VERSION = "1.0"


def persistence_scores(scores: Sequence[float], k: int, n: int) -> np.ndarray:
    """k-th largest score in the window of the last n frames, for each frame (online)."""
    if not 1 <= k <= n:
        raise ValueError("require 1 <= k <= n")
    values = np.asarray(scores, dtype=float)
    padded = np.concatenate([np.zeros(n - 1), values])
    windows = np.lib.stride_tricks.sliding_window_view(padded, n)  # one window per frame
    return np.sort(windows, axis=1)[:, n - k]


def add_persistence(
    frames: pd.DataFrame, k: int, n: int, column: str = "persistence_score"
) -> pd.DataFrame:
    """Add the persistence score of every frame, sequence by sequence, in time order."""
    out = frames.sort_values(["sequence_id", "timestamp"], ignore_index=True)
    out[column] = (
        np.concatenate(
            [persistence_scores(g["score"].to_numpy(), k, n) for _, g in out.groupby("sequence_id")]
        )
        if len(out)
        else np.array([], dtype=float)
    )
    return out


def best_f1_threshold(labels: np.ndarray, scores: np.ndarray) -> tuple[float, float]:
    """Threshold (among the positive score values) with the highest F1; returns (tau, f1).

    Ties keep the highest threshold (fewer alarms for the same F1).
    """
    labels = np.asarray(labels, dtype=int)
    scores = np.asarray(scores, dtype=float)
    n_pos = int(labels.sum())
    order = np.argsort(-scores, kind="stable")
    s, y = scores[order], labels[order]
    tp, fp = np.cumsum(y), np.cumsum(1 - y)
    last = np.r_[s[1:] != s[:-1], True]  # last index of each distinct score value
    valid = last & (s > 0)
    if n_pos == 0 or not valid.any():
        return 1.0, 0.0
    f1 = 2 * tp / (tp + fp + n_pos)
    f1 = np.where(valid, f1, -1.0)
    best = int(np.flatnonzero(f1 == f1.max())[0])
    return float(s[best]), float(f1[best])


def average_precision(labels: np.ndarray, scores: np.ndarray) -> float:
    """Area under the precision-recall curve (step interpolation, as scikit-learn)."""
    labels = np.asarray(labels, dtype=int)
    scores = np.asarray(scores, dtype=float)
    if labels.sum() == 0:
        return float("nan")
    order = np.argsort(-scores, kind="stable")
    s, y = scores[order], labels[order]
    last = np.r_[s[1:] != s[:-1], True]
    tp, fp = np.cumsum(y)[last], np.cumsum(1 - y)[last]
    precision, recall = tp / (tp + fp), tp / labels.sum()
    return float(np.sum(np.diff(np.r_[0.0, recall]) * precision))


@dataclass(frozen=True)
class Selection:
    k: int
    n: int
    threshold: float
    val_f1: float

    def as_dict(self) -> dict:
        return asdict(self)


def best_in_grid(grid: pd.DataFrame, min_k: int = 1) -> Selection:
    """Best row of a val grid among rules with k >= min_k.

    Ties keep the smallest n, then the smallest k (the simplest, fastest rule).
    """
    candidates = grid[grid["k"] >= min_k]
    if candidates.empty:
        raise ValueError(f"no rule with k >= {min_k} in the grid")
    best = candidates.sort_values(["val_f1", "n", "k"], ascending=[False, True, True]).iloc[0]
    return Selection(int(best.k), int(best.n), float(best.threshold), float(best.val_f1))


def select_on_val(
    val: pd.DataFrame,
    max_n: int = 5,
    pairs: Iterable[tuple[int, int]] | None = None,
    min_k: int = 1,
) -> tuple[Selection, pd.DataFrame]:
    """Grid over (k, n) and the threshold, by frame-level F1 on val; returns the best and the grid.

    The grid holds every pair; the best is taken among rules with k >= min_k (see best_in_grid).
    """
    pairs = list(pairs or [(k, n) for n in range(1, max_n + 1) for k in range(1, n + 1)])
    rows = []
    for k, n in pairs:
        scored = add_persistence(val, k, n)
        tau, f1 = best_f1_threshold(scored["label"].to_numpy(), scored["persistence_score"])
        rows.append({"k": k, "n": n, "threshold": tau, "val_f1": f1})
    grid = pd.DataFrame(rows)
    return best_in_grid(grid, min_k), grid


def frame_metrics(labels: np.ndarray, decisions: np.ndarray) -> dict:
    """Frame-level precision, recall, F1 and counts."""
    y = np.asarray(labels, dtype=bool)
    d = np.asarray(decisions, dtype=bool)
    tp, fp = int((y & d).sum()), int((~y & d).sum())
    fn, tn = int((y & ~d).sum()), int((~y & ~d).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "n_frames": int(len(y)),
    }


def _alerts(scores: np.ndarray, k: int, n: int, threshold: float) -> list[int]:
    rule = KOfNAlertRule(k=k, n=n, threshold=threshold)
    return [i for i, score in enumerate(scores) if rule.update(float(score))]


def sequence_metrics(frames: pd.DataFrame, k: int, n: int, threshold: float) -> dict:
    """Sequence metrics with the shared `KOfNAlertRule`, in the protocol of M3's evaluation.

    As in member 1's `temporal_detection.evaluate` (so that M2 and M3 numbers compare), the
    rule runs on the single-frame scores separately before ignition (offset < 0) and from
    ignition on, starting fresh at ignition:

    - an alert before ignition is a false alarm; a sequence with one is a false-alarm sequence;
    - false alarms per camera-day divide the alerts by the camera time observed before
      ignition (span of the negative frames plus one median interval per sequence);
    - a sequence is detected when the rule raises an alert from ignition on; the delay is the
      offset of that frame, in minutes after the labelled ignition (offset 0), which can
      come before the first visible smoke.
    """
    rows, seconds = [], 0.0
    for _, seq in frames.sort_values(["sequence_id", "timestamp"]).groupby("sequence_id"):
        before, after = seq[seq["offset_s"] < 0], seq[seq["offset_s"] >= 0]
        false_alarms = _alerts(before["score"].to_numpy(), k, n, threshold)
        detections = _alerts(after["score"].to_numpy(), k, n, threshold)
        rows.append(
            {
                "false_alarms": len(false_alarms),
                "detected": bool(detections),
                "delay_min": after["offset_s"].iloc[detections[0]] / 60 if detections else np.nan,
            }
        )
        if len(before):
            times = pd.to_datetime(before["timestamp"], utc=True).sort_values()
            steps = np.diff(times.to_numpy()).astype("timedelta64[s]").astype(float)
            span = (times.iloc[-1] - times.iloc[0]).total_seconds()
            seconds += span + (float(np.median(steps)) if len(steps) else 60.0)
    table = pd.DataFrame(rows)
    if table.empty:
        return {
            "n_sequences": 0,
            "false_alarm_rate": 0.0,
            "false_alarms_per_camera_day": 0.0,
            "detection_rate": 0.0,
            "median_delay_min": float("nan"),
        }
    return {
        "n_sequences": int(len(table)),
        "false_alarm_rate": float((table["false_alarms"] > 0).mean()),
        "false_alarms_per_camera_day": float(table["false_alarms"].sum() / (seconds / 86400))
        if seconds
        else float("nan"),
        "detection_rate": float(table["detected"].mean()),
        "median_delay_min": float(table["delay_min"].median())
        if table["detected"].any()
        else float("nan"),
    }


def evaluate(frames: pd.DataFrame, k: int, n: int, threshold: float) -> dict:
    """Frame metrics of the online decision `persistence score >= threshold`, and sequence
    metrics of the k-of-n rule (`sequence_metrics`). k = n = 1 is the single-frame detector."""
    scored = add_persistence(frames, k, n)
    labels = scored["label"].to_numpy()
    scores = scored["persistence_score"].to_numpy()
    return {
        **frame_metrics(labels, scores >= threshold),
        "average_precision": average_precision(labels, scores),
        **sequence_metrics(scored, k, n, threshold),
    }


def to_i4(frames: pd.DataFrame, model_version: str) -> pd.DataFrame:
    """I4 rows (contracts/README.md): one per frame, `score` = persistence score."""
    out = frames.sort_values(["sequence_id", "timestamp"], ignore_index=True)
    out = out.assign(
        schema_version=SCHEMA_VERSION,
        model_version=model_version,
        score=out["persistence_score"].round(4),
    )
    if not out["score"].between(0, 1).all():
        raise ValueError("I4 scores must be in [0, 1]")
    if not (out["label"] == (out["offset_s"] >= 0).astype(int)).all():
        raise ValueError("I4 label must be 1 exactly when offset_s >= 0")
    return out[list(I4_COLUMNS)]
