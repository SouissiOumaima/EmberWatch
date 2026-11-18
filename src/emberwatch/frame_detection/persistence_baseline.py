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


def select_on_val(
    val: pd.DataFrame, max_n: int = 5, pairs: Iterable[tuple[int, int]] | None = None
) -> tuple[Selection, pd.DataFrame]:
    """Grid over (k, n) and the threshold, by frame-level F1 on val; returns the best and the grid.

    Ties keep the smallest n, then the smallest k (the simplest, fastest rule).
    """
    pairs = list(pairs or [(k, n) for n in range(1, max_n + 1) for k in range(1, n + 1)])
    rows = []
    for k, n in pairs:
        scored = add_persistence(val, k, n)
        tau, f1 = best_f1_threshold(scored["label"].to_numpy(), scored["persistence_score"])
        rows.append({"k": k, "n": n, "threshold": tau, "val_f1": f1})
    grid = pd.DataFrame(rows)
    best = grid.sort_values(["val_f1", "n", "k"], ascending=[False, True, True]).iloc[0]
    return Selection(int(best.k), int(best.n), float(best.threshold), float(best.val_f1)), grid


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


def sequence_metrics(frames: pd.DataFrame, score_column: str, threshold: float) -> dict:
    """Per-sequence view of the decisions `score >= threshold`.

    - false alarm: the rule fires on at least one frame before ignition (offset < 0);
    - detected: it fires on at least one frame at or after ignition;
    - delay: offset (minutes) of the first firing frame at or after ignition.
    """
    rows = []
    for _, g in frames.groupby("sequence_id"):
        fire = g[score_column].to_numpy() >= threshold
        after = g["offset_s"].to_numpy() >= 0
        hits = g["offset_s"].to_numpy()[fire & after]
        rows.append(
            {
                "false_alarm": bool((fire & ~after).any()),
                "detected": bool(len(hits)),
                "delay_min": hits.min() / 60 if len(hits) else np.nan,
            }
        )
    per_seq = pd.DataFrame(rows)
    return {
        "n_sequences": int(len(per_seq)),
        "false_alarm_rate": float(per_seq["false_alarm"].mean()) if len(per_seq) else 0.0,
        "detection_rate": float(per_seq["detected"].mean()) if len(per_seq) else 0.0,
        "median_delay_min": float(per_seq["delay_min"].median())
        if per_seq["detected"].any()
        else float("nan"),
    }


def evaluate(frames: pd.DataFrame, score_column: str, threshold: float) -> dict:
    labels = frames["label"].to_numpy()
    scores = frames[score_column].to_numpy()
    return {
        **frame_metrics(labels, scores >= threshold),
        "average_precision": average_precision(labels, scores),
        **sequence_metrics(frames, score_column, threshold),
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
