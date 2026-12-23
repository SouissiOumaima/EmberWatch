"""Evaluation of per-frame smoke scores: frame metrics and sequence metrics with the alert rule.

Every FIgLib sequence holds a fire: frames before the first visible smoke (offset < 0) are
negatives, frames from it on (offset >= 0) are positives. At sequence level:

- the alert rule (k of the last n scores >= threshold) runs separately on the negative part
  and on the positive part of each sequence, starting fresh at ignition;
- an alert in the negative part is a false alarm; a sequence with at least one is a
  false-positive sequence;
- the sequence is detected when the rule raises an alert in the positive part; the time to
  detection is the offset of that frame, in minutes after the first visible smoke.

With `continuous=True` one rule runs over the whole sequence, as it does live (and in the
replay worker): a rule still latched by a false alarm at ignition delays the detection.

`rule` replaces the plain k-of-n rule by any object with `update(score) -> bool` (a fresh one
per call of the factory), for instance the calibrated rule with hysteresis of
`alert_rule.AlertRuleConfig.build`.

Predictions use the I4 format (`contracts/m3_predictions.example.csv`): one row per frame with
`sequence_id`, `camera_id`, `timestamp`, `offset_s`, `label` and `score`.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

from emberwatch.temporal_detection.alert_rule import KOfNAlertRule


def frame_metrics(labels, scores, threshold: float = 0.5) -> dict[str, float]:
    """Accuracy, precision, recall, F1 at `threshold`, and ROC AUC (rank based)."""
    labels = np.asarray(labels).astype(int)
    scores = np.asarray(scores, dtype=float)
    predicted = scores >= threshold
    tp = int((predicted & (labels == 1)).sum())
    fp = int((predicted & (labels == 0)).sum())
    fn = int((~predicted & (labels == 1)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    n_pos, n_neg = int((labels == 1).sum()), int((labels == 0).sum())
    if n_pos and n_neg:  # Mann-Whitney U, ties counted as half
        ranks = pd.Series(scores).rank(method="average").to_numpy()
        auc = (ranks[labels == 1].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)
    else:
        auc = float("nan")
    return {
        "accuracy": float((predicted == (labels == 1)).mean()) if len(labels) else float("nan"),
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "auc": float(auc),
    }


RuleFactory = Callable[[], object]


def _alerts(scores: np.ndarray, make_rule: RuleFactory) -> list[int]:
    rule = make_rule()
    return [i for i, score in enumerate(scores) if rule.update(float(score))]


def _factory(k: int, n: int, threshold: float, rule: RuleFactory | None) -> RuleFactory:
    return rule if rule is not None else (lambda: KOfNAlertRule(k=k, n=n, threshold=threshold))


def sequence_table(
    predictions: pd.DataFrame,
    k: int = 2,
    n: int = 3,
    threshold: float = 0.5,
    rule: RuleFactory | None = None,
    continuous: bool = False,
) -> pd.DataFrame:
    """One row per sequence: false alarms before ignition, detection and its delay (minutes)."""
    make_rule = _factory(k, n, threshold, rule)
    rows = []
    ordered = predictions.sort_values(["sequence_id", "timestamp"])
    for sequence_id, seq in ordered.groupby("sequence_id", sort=True):
        before = seq[seq["offset_s"] < 0]
        after = seq[seq["offset_s"] >= 0]
        if continuous:
            alerts = np.array(_alerts(seq["score"].to_numpy(), make_rule), dtype=int)
            false_alarms = alerts[alerts < len(before)].tolist()
            detections = (alerts[alerts >= len(before)] - len(before)).tolist()
        else:
            false_alarms = _alerts(before["score"].to_numpy(), make_rule)
            detections = _alerts(after["score"].to_numpy(), make_rule)
        delay = after["offset_s"].iloc[detections[0]] / 60 if detections else np.nan
        rows.append(
            {
                "sequence_id": sequence_id,
                "camera_id": seq["camera_id"].iloc[0] if "camera_id" in seq else "",
                "false_alarms": len(false_alarms),
                "detected": bool(detections),
                "time_to_detection_min": delay,
            }
        )
    return pd.DataFrame(rows)


def time_to_detection(alert_offsets_s: pd.Series) -> pd.Series:
    """Minutes from the first visible smoke to the first alert (NaN when missed)."""
    return alert_offsets_s.astype(float) / 60


def negative_camera_days(predictions: pd.DataFrame) -> float:
    """Camera time observed before ignition, in days (the false-alarm exposure).

    The observed time of a sequence is the span of its negative frames plus one usual
    interval (the time the last negative frame stands for).
    """
    seconds = 0.0
    for _, seq in predictions[predictions["offset_s"] < 0].groupby("sequence_id"):
        times = (
            pd.to_datetime(seq["timestamp"], utc=True, format="ISO8601")
            .sort_values()
            .map(lambda t: t.timestamp())
        )
        steps = np.diff(times.to_numpy())
        seconds += float(times.iloc[-1] - times.iloc[0]) + (
            float(np.median(steps)) if len(steps) else 60.0
        )
    return seconds / 86400


def false_alarms_per_camera_day(predictions: pd.DataFrame, **rule) -> float:
    """Alerts raised before ignition, per day of camera time observed before ignition."""
    alarms = sequence_table(predictions, **rule)["false_alarms"].sum()
    days = negative_camera_days(predictions)
    return float(alarms / days) if days else float("nan")


def metrics_from_table(table: pd.DataFrame, camera_days: float) -> dict[str, float]:
    """Sequence metrics of a `sequence_table` (see `sequence_metrics`)."""
    tp = int(table["detected"].sum())
    fp = int((table["false_alarms"] > 0).sum())
    recall = tp / len(table) if len(table) else 0.0
    precision = tp / (tp + fp) if tp + fp else 0.0
    delays = table["time_to_detection_min"].dropna()
    alarms = int(table["false_alarms"].sum())
    return {
        "sequences": float(len(table)),
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "false_alarm_sequences": float(fp),
        "false_alarms": float(alarms),
        "mean_time_to_detection_min": float(delays.mean()) if len(delays) else float("nan"),
        "median_time_to_detection_min": float(delays.median()) if len(delays) else float("nan"),
        "false_alarms_per_camera_day": alarms / camera_days if camera_days else float("nan"),
    }


def sequence_metrics(
    predictions: pd.DataFrame,
    k: int = 2,
    n: int = 3,
    threshold: float = 0.5,
    rule: RuleFactory | None = None,
    continuous: bool = False,
) -> dict[str, float]:
    """Sequence precision, recall, F1, time to detection and false alarms per camera-day.

    Recall is the share of sequences detected; precision counts a detected sequence as a
    true positive and a sequence with a false alarm before ignition as a false positive.
    """
    table = sequence_table(predictions, k, n, threshold, rule=rule, continuous=continuous)
    return metrics_from_table(table, negative_camera_days(predictions))
