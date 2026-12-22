"""Alarm rules applied after YOLO + SAHI, without retraining (protocol: docs/m2_regles_alarme.md).

A rule only reads the boxes (position, confidence) and the time of the frames up to the current
frame. It never reads the labelled ignition, the offset, the label or a future frame:

a. hysteresis: ``tau_on`` to raise an alarm (k of the last n frames hit), ``tau_off`` <= tau_on
   to hold it; the alarm re-arms after n frames without a box >= tau_off;
b. k-of-n persistence;
c. spatial coherence: the frames counted must have boxes that overlap;
d. fixed detections: a box is ignored when, between 30 and 10 minutes before the current frame,
   at least a share ``fixed_presence`` of the frames had a box at the same place.

With ``tau_off == tau_on``, no spatial coherence and no suppression, the alarms are exactly those
of the shared ``KOfNAlertRule`` and the frame decisions those of the persistence score
(``persistence_baseline``); tests check both.
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

SPATIAL_OVERLAP = 0.10  # intersection / area of the smaller box, for spatial coherence
FIXED_OVERLAP = 0.50  # same, for "same place" in the memory of fixed detections
FIXED_FROM_S = 30 * 60  # memory of fixed detections: from 30 min before the frame...
FIXED_TO_S = 10 * 60  # ...to 10 min before it ("well before")
FIXED_MIN_FRAMES = 10  # fewer frames in that memory: nothing is suppressed

EMPTY = np.zeros((0, 5))


@dataclass(frozen=True)
class AlarmRule:
    tau_on: float
    tau_off: float
    k: int
    n: int
    spatial: bool = False
    fixed_presence: float | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.k <= self.n:
            raise ValueError("require 1 <= k <= n")
        if not 0.0 <= self.tau_off <= self.tau_on <= 1.0:
            raise ValueError("require 0 <= tau_off <= tau_on <= 1")
        if self.fixed_presence is not None and not 0.0 < self.fixed_presence <= 1.0:
            raise ValueError("fixed_presence must be in (0, 1]")

    @property
    def components(self) -> int:
        """Number of active components among hysteresis, spatial coherence, fixed suppression."""
        return (
            int(self.tau_off < self.tau_on)
            + int(self.spatial)
            + int(self.fixed_presence is not None)
        )

    def as_dict(self) -> dict:
        return asdict(self)


def parse_boxes(cell: str | float | None) -> np.ndarray:
    """Boxes of one cache row, ``[[x1, y1, x2, y2, conf], ...]``, as an (m, 5) array."""
    if not isinstance(cell, str) or not cell.strip():
        return EMPTY
    values = np.asarray(json.loads(cell), dtype=float)
    return values.reshape(-1, 5) if values.size else EMPTY


def overlap_min(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Intersection over the area of the smaller box, for every pair: (len(a), len(b))."""
    if not len(a) or not len(b):
        return np.zeros((len(a), len(b)))
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    smaller = np.minimum(area_a[:, None], area_b[None, :])
    return np.divide(inter, smaller, out=np.zeros_like(inter), where=smaller > 0)


def suppress_fixed(
    times_s: Sequence[float], boxes: Sequence[np.ndarray], presence: float
) -> list[np.ndarray]:
    """Drop the boxes seen at the same place in the camera's memory (30 to 10 min before).

    Online: the frame at time t only looks at frames with time in [t - 30 min, t - 10 min]
    (the raw boxes, before suppression).
    """
    times = np.asarray(times_s, dtype=float)
    kept = []
    for i, current in enumerate(boxes):
        memory = np.flatnonzero(
            (times >= times[i] - FIXED_FROM_S) & (times <= times[i] - FIXED_TO_S)
        )
        memory = memory[memory < i]
        if len(current) == 0 or len(memory) < FIXED_MIN_FRAMES:
            kept.append(current)
            continue
        seen = np.zeros(len(current))
        for j in memory:
            if len(boxes[j]):
                seen += (overlap_min(current[:, :4], boxes[j][:, :4]) >= FIXED_OVERLAP).any(axis=1)
        kept.append(current[seen / len(memory) < presence])
    return kept


def window_count(window: Sequence[np.ndarray], threshold: float, spatial: bool) -> int:
    """Frames of the window hit at ``threshold``; with ``spatial``, only frames whose boxes
    overlap a common box (the best anchor box of the window)."""
    hits = [b[b[:, 4] >= threshold] for b in window]
    if not spatial:
        return sum(1 for h in hits if len(h))
    best = 0
    for anchors in hits:
        for anchor in anchors:
            count = sum(
                1
                for h in hits
                if len(h) and (overlap_min(anchor[None, :4], h[:, :4]) >= SPATIAL_OVERLAP).any()
            )
            best = max(best, count)
    return best


def frame_decisions(boxes: Sequence[np.ndarray], rule: AlarmRule) -> np.ndarray:
    """Online decision of every frame: k of the last n frames hit at tau_on, or, for a frame
    that follows a frame in alarm, k of the last n frames hit at tau_off."""
    window: deque[np.ndarray] = deque(maxlen=rule.n)
    out, previous = [], False
    for b in boxes:
        window.append(b)
        decision = window_count(window, rule.tau_on, rule.spatial) >= rule.k or (
            previous and window_count(window, rule.tau_off, rule.spatial) >= rule.k
        )
        out.append(decision)
        previous = decision
    return np.asarray(out, dtype=bool)


class AlarmState:
    """Alarm raising, as ``KOfNAlertRule``: True only on the step that raises an alarm; latched
    until n consecutive frames without a box >= tau_off."""

    def __init__(self, rule: AlarmRule) -> None:
        self.rule = rule
        self._window: deque[np.ndarray] = deque(maxlen=rule.n)
        self._latched = False

    def update(self, boxes: np.ndarray) -> bool:
        self._window.append(boxes)
        if self._latched:
            held = window_count(self._window, self.rule.tau_off, spatial=False)
            if len(self._window) == self.rule.n and held == 0:
                self._latched = False
            return False
        if window_count(self._window, self.rule.tau_on, self.rule.spatial) >= self.rule.k:
            self._latched = True
            return True
        return False


def alarms(boxes: Sequence[np.ndarray], rule: AlarmRule) -> list[int]:
    """Indices of the frames that raise an alarm."""
    state = AlarmState(rule)
    return [i for i, b in enumerate(boxes) if state.update(b)]


def prepare(frames: pd.DataFrame) -> list[dict]:
    """Sequences of a detection cache, in time order, with parsed boxes."""
    out = []
    ordered = frames.sort_values(["sequence_id", "timestamp"], ignore_index=True)
    for sequence_id, seq in ordered.groupby("sequence_id", sort=True):
        times = pd.to_datetime(seq["timestamp"], utc=True)
        out.append(
            {
                "sequence_id": sequence_id,
                "times_s": (times - times.iloc[0]).dt.total_seconds().to_numpy(),
                "boxes": [parse_boxes(c) for c in seq["boxes"]],
                "offset_s": seq["offset_s"].to_numpy(dtype=float),
                "label": seq["label"].to_numpy(dtype=int),
            }
        )
    return out


def sequence_records(
    sequences: list[dict], rule: AlarmRule, suppressed: dict[str, list[np.ndarray]] | None = None
) -> pd.DataFrame:
    """One row per sequence: frame counts, false alarms, camera time, detection and delay.

    The evaluation (not the rule) uses the ignition: the alarm state runs separately before
    ignition and from ignition on, fresh at ignition, as ``persistence_baseline.sequence_metrics``.
    ``suppressed`` gives precomputed boxes after fixed-detection suppression, by sequence.
    """
    rows = []
    for seq in sequences:
        boxes = seq["boxes"]
        if rule.fixed_presence is not None:
            boxes = (suppressed or {}).get(seq["sequence_id"]) or suppress_fixed(
                seq["times_s"], seq["boxes"], rule.fixed_presence
            )
        decisions = frame_decisions(boxes, rule)
        labels = seq["label"].astype(bool)
        before = np.flatnonzero(seq["offset_s"] < 0)
        after = np.flatnonzero(seq["offset_s"] >= 0)
        false_alarms = alarms([boxes[i] for i in before], rule)
        detections = alarms([boxes[i] for i in after], rule)
        seconds = 0.0
        if len(before):
            times = np.sort(seq["times_s"][before])
            steps = np.diff(times)
            seconds = float(times[-1] - times[0]) + (
                float(np.median(steps)) if len(steps) else 60.0
            )
        rows.append(
            {
                "sequence_id": seq["sequence_id"],
                "tp": int((labels & decisions).sum()),
                "fp": int((~labels & decisions).sum()),
                "fn": int((labels & ~decisions).sum()),
                "false_alarms": len(false_alarms),
                "camera_seconds": seconds,
                "detected": bool(detections),
                "delay_min": seq["offset_s"][after[detections[0]]] / 60 if detections else np.nan,
            }
        )
    return pd.DataFrame(rows)


def summarize(records: pd.DataFrame) -> dict:
    """Metrics of a set of sequences (pooled frames and camera time, as the report)."""
    tp, fp, fn = records["tp"].sum(), records["fp"].sum(), records["fn"].sum()
    seconds = records["camera_seconds"].sum()
    detected = records["detected"]
    return {
        "false_alarms": int(records["false_alarms"].sum()),
        "camera_days": float(seconds / 86400),
        "false_alarms_per_camera_day": float(records["false_alarms"].sum() / (seconds / 86400))
        if seconds
        else float("nan"),
        "recall": float(tp / (tp + fn)) if tp + fn else 0.0,
        "precision": float(tp / (tp + fp)) if tp + fp else 0.0,
        "detected": int(detected.sum()),
        "n_sequences": int(len(records)),
        "detection_rate": float(detected.mean()) if len(records) else 0.0,
        "median_delay_min": float(records.loc[detected, "delay_min"].median())
        if detected.any()
        else float("nan"),
    }


def bootstrap(before: pd.DataFrame, after: pd.DataFrame, n_boot: int = 2000, seed: int = 0) -> dict:
    """95 % percentile intervals by resampling sequences (the same draws for both rules)."""
    if list(before["sequence_id"]) != list(after["sequence_id"]):
        raise ValueError("both record tables must list the same sequences in the same order")
    rng = np.random.default_rng(seed)
    keys = (
        "false_alarms_per_camera_day",
        "recall",
        "precision",
        "detection_rate",
        "median_delay_min",
    )
    draws: dict[str, list[float]] = {f"{w}_{k}": [] for w in ("before", "after") for k in keys}
    draws["relative_change_false_alarms"] = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(before), len(before))
        b, a = summarize(before.iloc[idx]), summarize(after.iloc[idx])
        for k in keys:
            draws[f"before_{k}"].append(b[k])
            draws[f"after_{k}"].append(a[k])
        base = b["false_alarms_per_camera_day"]
        draws["relative_change_false_alarms"].append(
            a["false_alarms_per_camera_day"] / base - 1 if base else np.nan
        )
    return {
        k: [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))]
        for k, v in draws.items()
    }


def grid(tau_ons, tau_offs, pairs, spatials, presences) -> list[AlarmRule]:
    """Rules of the protocol grid; tau_off values not below tau_on are replaced by tau_on."""
    rules = []
    for tau_on in tau_ons:
        offs = [tau_on] + [t for t in tau_offs if t < tau_on]
        for tau_off in offs:
            for k, n in pairs:
                for spatial in spatials:
                    for presence in presences:
                        rules.append(AlarmRule(tau_on, tau_off, k, n, spatial, presence))
    return rules


def choose(table: pd.DataFrame, baseline: dict) -> pd.Series | None:
    """Selection of the protocol (section 6) on a val table with one row per rule.

    Keeps rules with recall and detected sequences at least the baseline's, then the fewest
    false alarms per camera-day; ties: highest recall, shortest median delay, fewest
    components. None when no kept rule has fewer false alarms than the baseline.
    """
    ok = table[
        (table["recall"] >= baseline["recall"]) & (table["detected"] >= baseline["detected"])
    ]
    ok = ok[ok["false_alarms_per_camera_day"] < baseline["false_alarms_per_camera_day"]]
    if ok.empty:
        return None
    ranked = ok.assign(_delay=ok["median_delay_min"].fillna(np.inf)).sort_values(
        ["false_alarms_per_camera_day", "recall", "_delay", "components"],
        ascending=[True, False, True, True],
        kind="stable",
    )
    return ranked.drop(columns="_delay").iloc[0]
