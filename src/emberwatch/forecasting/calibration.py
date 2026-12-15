"""Probability calibration and reliability metrics (temperature scaling, ECE, Brier score).

Temperature scaling divides the logits by one positive number T fitted on validation pixels by
minimising the log loss. It never changes the ranking of the pixels, so AP is unchanged; it
only changes the probabilities (and therefore the F1 threshold expressed as a probability).
A single T cannot undo a constant shift of the logits, which is what a loss with a large fire
weight (`pos_weight`) produces: `fit_affine_counts` also fits a bias, sigmoid(z / T + b).

Every metric has an array form (`target` follows the evaluation protocol: > 0 fire, 0 no fire,
-1 uncertain and ignored) and a count form: `values` are distinct logits or probabilities, with
the number of fire (`positive`) and no-fire (`negative`) pixels at each value. The count form
works on the score histograms used for the 250 million pixels of a full-image test year.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize, minimize_scalar

from emberwatch.forecasting.data.datacube import UNCERTAIN
from emberwatch.forecasting.evaluate import ScoreHistogram

MIN_TEMPERATURE, MAX_TEMPERATURE = 0.01, 100.0


def sigmoid(logits: np.ndarray) -> np.ndarray:
    """Numerically stable logistic function."""
    return 0.5 * (1.0 + np.tanh(0.5 * np.asarray(logits, dtype=np.float64)))


def apply_temperature(logits: np.ndarray, temperature: float) -> np.ndarray:
    """Calibrated fire probabilities from logits."""
    if temperature <= 0:
        raise ValueError("temperature must be positive")
    return sigmoid(np.asarray(logits, dtype=np.float64) / temperature)


def apply_affine(logits: np.ndarray, temperature: float, bias: float) -> np.ndarray:
    """Probabilities sigmoid(logits / temperature + bias)."""
    if temperature <= 0:
        raise ValueError("temperature must be positive")
    return sigmoid(np.asarray(logits, dtype=np.float64) / temperature + bias)


def _counts(values: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One count per valid pixel: values, fire (0/1) and no-fire (0/1) counts."""
    values = np.asarray(values, dtype=np.float64).ravel()
    target = np.asarray(target).ravel()
    if values.shape != target.shape:
        raise ValueError(f"{values.size} predictions for {target.size} labels")
    keep = target != UNCERTAIN
    fire = target[keep] > 0
    return values[keep], fire.astype(np.float64), (~fire).astype(np.float64)


# ------------------------------------------------------------------------------ count forms
def log_loss_counts(
    logits: np.ndarray,
    positive: np.ndarray,
    negative: np.ndarray,
    temperature: float = 1.0,
    bias: float = 0.0,
) -> float:
    """Mean binary cross-entropy of sigmoid(logits / temperature + bias)."""
    scaled = np.asarray(logits, dtype=np.float64) / temperature + bias
    log_p = -np.logaddexp(0.0, -scaled)
    log_not_p = -np.logaddexp(0.0, scaled)
    total = positive.sum() + negative.sum()
    return float(-(positive * log_p + negative * log_not_p).sum() / total)


def fit_temperature_counts(logits: np.ndarray, positive: np.ndarray, negative: np.ndarray) -> float:
    """Temperature minimising the log loss; the loss is convex in 1 / T, so one minimum."""
    positive = np.asarray(positive, dtype=np.float64)
    negative = np.asarray(negative, dtype=np.float64)
    if not positive.sum() or not negative.sum():
        raise ValueError("fitting a temperature needs both fire and no-fire pixels")
    result = minimize_scalar(
        lambda log_t: log_loss_counts(logits, positive, negative, float(np.exp(log_t))),
        bounds=(np.log(MIN_TEMPERATURE), np.log(MAX_TEMPERATURE)),
        method="bounded",
        options={"xatol": 1e-9},
    )
    return float(np.exp(result.x))


def fit_affine_counts(
    logits: np.ndarray, positive: np.ndarray, negative: np.ndarray
) -> tuple[float, float]:
    """Temperature and bias minimising the log loss (Platt scaling with a positive slope)."""
    positive = np.asarray(positive, dtype=np.float64)
    negative = np.asarray(negative, dtype=np.float64)
    if not positive.sum() or not negative.sum():
        raise ValueError("fitting a calibration needs both fire and no-fire pixels")
    start = np.array([np.log(fit_temperature_counts(logits, positive, negative)), 0.0])
    result = minimize(
        lambda p: log_loss_counts(logits, positive, negative, float(np.exp(p[0])), float(p[1])),
        start,
        method="BFGS",
    )
    return float(np.exp(result.x[0])), float(result.x[1])


@dataclass(frozen=True)
class ReliabilityBins:
    """Per probability bin: pixels, mean predicted probability, observed fire frequency."""

    edges: np.ndarray
    count: np.ndarray
    mean_probability: np.ndarray
    frequency: np.ndarray

    @property
    def ece(self) -> float:
        total = self.count.sum()
        used = self.count > 0
        gap = np.abs(self.mean_probability[used] - self.frequency[used])
        return float((self.count[used] / total * gap).sum())


def reliability_counts(
    probability: np.ndarray, positive: np.ndarray, negative: np.ndarray, n_bins: int = 15
) -> ReliabilityBins:
    """Equal-width probability bins on [0, 1]; a probability of 1 falls in the last bin."""
    probability = np.asarray(probability, dtype=np.float64)
    positive = np.asarray(positive, dtype=np.float64)
    negative = np.asarray(negative, dtype=np.float64)
    index = np.minimum((probability * n_bins).astype(np.int64), n_bins - 1)
    weight = positive + negative
    count = np.bincount(index, weights=weight, minlength=n_bins)
    fire = np.bincount(index, weights=positive, minlength=n_bins)
    prob_sum = np.bincount(index, weights=probability * weight, minlength=n_bins)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_probability = np.where(count > 0, prob_sum / count, np.nan)
        frequency = np.where(count > 0, fire / count, np.nan)
    return ReliabilityBins(np.linspace(0.0, 1.0, n_bins + 1), count, mean_probability, frequency)


def ece_counts(
    probability: np.ndarray, positive: np.ndarray, negative: np.ndarray, n_bins: int = 15
) -> float:
    return reliability_counts(probability, positive, negative, n_bins).ece


def brier_counts(probability: np.ndarray, positive: np.ndarray, negative: np.ndarray) -> float:
    """Mean squared error between the probability and the 0 / 1 outcome."""
    probability = np.asarray(probability, dtype=np.float64)
    total = positive.sum() + negative.sum()
    return float((positive * (1 - probability) ** 2 + negative * probability**2).sum() / total)


# ------------------------------------------------------------------------------ array forms
def fit_temperature(logits: np.ndarray, target: np.ndarray) -> float:
    """Temperature scaling fitted on validation pixels (never on the test split)."""
    return fit_temperature_counts(*_counts(logits, target))


def expected_calibration_error(prob: np.ndarray, target: np.ndarray, n_bins: int = 15) -> float:
    """Expected calibration error over fire / no-fire pixels (uncertain pixels ignored)."""
    return ece_counts(*_counts(prob, target), n_bins=n_bins)


def brier_score(prob: np.ndarray, target: np.ndarray) -> float:
    return brier_counts(*_counts(prob, target))


# ------------------------------------------------------------------------ score histograms
def histogram_logits(hist: ScoreHistogram) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Logit at the centre of each used bin, with its fire and no-fire pixel counts."""
    used = np.flatnonzero(hist.positive + hist.negative)
    logits = used * 2 * hist.limit / (hist.n_bins - 1) - hist.limit
    return logits, hist.positive[used].astype(np.float64), hist.negative[used].astype(np.float64)


def rescale_histogram(
    hist: ScoreHistogram, temperature: float, bias: float = 0.0
) -> ScoreHistogram:
    """The histogram the same pixels would give with logits / `temperature` + `bias`."""
    logits, positive, negative = histogram_logits(hist)
    out = ScoreHistogram(hist.n_bins, hist.limit)
    bins = out.bin_of(logits / temperature + bias)
    np.add.at(out.positive, bins, positive.astype(np.int64))
    np.add.at(out.negative, bins, negative.astype(np.int64))
    return out
