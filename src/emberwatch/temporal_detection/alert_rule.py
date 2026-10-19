"""Temporal persistence rule turning per-frame scores into alerts."""

from __future__ import annotations

from collections import deque


class KOfNAlertRule:
    """Fire when at least `k` of the last `n` scores are >= `threshold`.

    After firing, the rule stays latched (no repeated alert for the same plume) until
    `reset()` is called or `n` consecutive scores fall below the threshold.
    """

    def __init__(self, k: int = 2, n: int = 3, threshold: float = 0.5) -> None:
        if not 1 <= k <= n:
            raise ValueError("require 1 <= k <= n")
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold must be in [0, 1]")
        self.k = k
        self.n = n
        self.threshold = threshold
        self._hits: deque[bool] = deque(maxlen=n)
        self._latched = False

    def update(self, score: float) -> bool:
        """Add the score of the newest frame; return True only on the step that raises an alert."""
        self._hits.append(score >= self.threshold)
        positives = sum(self._hits)
        if self._latched:
            if len(self._hits) == self.n and positives == 0:
                self._latched = False
            return False
        if positives >= self.k:
            self._latched = True
            return True
        return False

    def reset(self) -> None:
        self._hits.clear()
        self._latched = False

    @property
    def active(self) -> bool:
        return self._latched


def first_alert_index(
    scores: list[float], k: int = 2, n: int = 3, threshold: float = 0.5
) -> int | None:
    """Index of the first frame that raises an alert, or None."""
    rule = KOfNAlertRule(k=k, n=n, threshold=threshold)
    for i, s in enumerate(scores):
        if rule.update(s):
            return i
    return None
