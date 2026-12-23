"""Alert rule of the temporal detector (M3) and its calibration (work package 1.7).

The k-of-n persistence rule is shared with the frame-detector baseline and lives in
`emberwatch.common.persistence`; it is re-exported here so existing imports keep working.

Work package 1.7 adds two pieces on top of it:

- `PlattCalibrator`: a logistic map fitted on the validation frames, so that a score reads
  as a probability of smoke. It is monotonic, so on its own it changes no alert: a threshold
  on calibrated scores is a threshold on raw scores. What it buys is a threshold with a
  meaning, comparable across models (M3 raw scores pile up above 0.99, where a raw grid has
  no resolution).
- `HysteresisAlertRule`: the k-of-n rule with two thresholds. It fires when k of the last n
  scores reach `on_threshold` and re-arms only after `rearm` consecutive scores below
  `off_threshold`. With `off_threshold == on_threshold` and `rearm == n` it is exactly
  `KOfNAlertRule`; a lower `off_threshold` stops a score that hovers around the threshold
  from raising one alert after another for the same plume or cloud.
"""

from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from emberwatch.common.persistence import KOfNAlertRule, first_alert_index

__all__ = [
    "AlertRuleConfig",
    "HysteresisAlertRule",
    "KOfNAlertRule",
    "PlattCalibrator",
    "first_alert_index",
]

_EPS = 1e-6


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(p, dtype=np.float64), _EPS, 1 - _EPS)
    return np.log(p / (1 - p))


def _sigmoid(z):
    """Overflow-free logistic function (scalar or array)."""
    z = np.asarray(z, dtype=np.float64)
    out = np.exp(-np.logaddexp(0.0, -z))
    return float(out) if out.ndim == 0 else out


def _nll(a: float, b: float, x: np.ndarray, y: np.ndarray, l2: float) -> float:
    z = a * x + b
    # -log sigmoid(z) = logaddexp(0, -z); -log(1 - sigmoid(z)) = logaddexp(0, z)
    return float((y * np.logaddexp(0, -z) + (1 - y) * np.logaddexp(0, z)).sum() + l2 * a * a / 2)


@dataclass(frozen=True)
class PlattCalibrator:
    """p = sigmoid(a * logit(score) + b), fitted by maximum likelihood.

    Damped Newton steps (halved until the likelihood improves), so saturated scores (M3 puts
    many frames at 0.999+) cannot make the fit diverge.
    """

    a: float = 1.0
    b: float = 0.0

    @classmethod
    def fit(cls, scores, labels, iterations: int = 100, l2: float = 1e-6) -> PlattCalibrator:
        x = _logit(scores)
        y = np.asarray(labels, dtype=np.float64)
        if y.min() == y.max():
            raise ValueError("calibration needs both positive and negative frames")
        a, b = 1.0, 0.0
        loss = _nll(a, b, x, y, l2)
        for _ in range(iterations):
            p = _sigmoid(a * x + b)
            w = p * (1 - p)
            grad = np.array([((p - y) * x).sum() + l2 * a, (p - y).sum()])
            hess = np.array(
                [[(w * x * x).sum() + l2, (w * x).sum()], [(w * x).sum(), w.sum() + 1e-9]]
            )
            step = np.linalg.solve(hess, grad)
            scale = 1.0
            while scale > 1e-6:
                new_loss = _nll(a - scale * step[0], b - scale * step[1], x, y, l2)
                if new_loss <= loss:
                    break
                scale /= 2
            else:
                break
            a, b, loss = a - scale * step[0], b - scale * step[1], new_loss
            if np.abs(scale * step).max() < 1e-9:
                break
        return cls(float(a), float(b))

    def __call__(self, scores):
        return _sigmoid(self.a * _logit(scores) + self.b)

    def raw_threshold(self, probability: float) -> float:
        """Raw score that maps to `probability` (to run a calibrated rule on raw scores)."""
        p = min(max(probability, _EPS), 1 - _EPS)
        return _sigmoid((math.log(p / (1 - p)) - self.b) / self.a)


class HysteresisAlertRule:
    """k of the last n scores >= `on_threshold` fires; re-armed by `rearm` scores < `off`."""

    def __init__(
        self,
        k: int = 2,
        n: int = 3,
        on_threshold: float = 0.5,
        off_threshold: float | None = None,
        rearm: int | None = None,
    ) -> None:
        off_threshold = on_threshold if off_threshold is None else off_threshold
        if not 1 <= k <= n:
            raise ValueError("require 1 <= k <= n")
        if not 0.0 <= off_threshold <= on_threshold <= 1.0:
            raise ValueError("require 0 <= off_threshold <= on_threshold <= 1")
        self.k, self.n = k, n
        self.on_threshold, self.off_threshold = on_threshold, off_threshold
        self.rearm = n if rearm is None else rearm
        if self.rearm < 1:
            raise ValueError("rearm must be at least 1")
        self._hits: deque[bool] = deque(maxlen=n)
        self._latched = False
        self._quiet = 0

    def update(self, score: float) -> bool:
        """Add the newest score; return True only on the step that raises an alert."""
        self._hits.append(score >= self.on_threshold)
        if self._latched:
            self._quiet = self._quiet + 1 if score < self.off_threshold else 0
            if self._quiet >= self.rearm:
                self._latched = False
                self._hits.clear()
            return False
        if sum(self._hits) >= self.k:
            self._latched, self._quiet = True, 0
            return True
        return False

    def reset(self) -> None:
        self._hits.clear()
        self._latched, self._quiet = False, 0

    @property
    def active(self) -> bool:
        return self._latched


@dataclass(frozen=True)
class AlertRuleConfig:
    """A calibrated alert rule as chosen on validation, ready to save and to run."""

    k: int = 2
    n: int = 3
    on_probability: float = 0.5
    off_probability: float | None = None
    rearm: int | None = None
    calibration_a: float = 1.0
    calibration_b: float = 0.0

    @property
    def calibrator(self) -> PlattCalibrator:
        return PlattCalibrator(self.calibration_a, self.calibration_b)

    def build(self) -> HysteresisAlertRule:
        """Rule on raw scores: the probabilities are mapped back through the calibrator."""
        cal = self.calibrator
        on = cal.raw_threshold(self.on_probability)
        off = on if self.off_probability is None else cal.raw_threshold(self.off_probability)
        return HysteresisAlertRule(self.k, self.n, on, min(off, on), self.rearm)

    def to_json(self, path: str | Path) -> Path:
        path = Path(path)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        return path

    @classmethod
    def from_json(cls, path: str | Path) -> AlertRuleConfig:
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))
