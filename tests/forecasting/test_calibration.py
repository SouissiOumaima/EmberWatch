import numpy as np
import pytest

from emberwatch.forecasting.calibration import (
    apply_affine,
    apply_temperature,
    brier_score,
    ece_counts,
    expected_calibration_error,
    fit_affine_counts,
    fit_temperature,
    fit_temperature_counts,
    histogram_logits,
    reliability_counts,
    rescale_histogram,
)
from emberwatch.forecasting.evaluate import ScoreHistogram


def _simulate(true_temperature: float, n: int = 200_000, seed: int = 0):
    """Logits whose real fire frequency is sigmoid(logit / true_temperature)."""
    rng = np.random.default_rng(seed)
    logits = rng.normal(-1.0, 2.5, n)
    target = (rng.random(n) < 1 / (1 + np.exp(-logits / true_temperature))).astype(int)
    return logits, target


def test_temperature_recovers_the_overconfidence_of_the_logits():
    logits, target = _simulate(true_temperature=2.5)
    assert fit_temperature(logits, target) == pytest.approx(2.5, rel=0.05)


def test_temperature_of_calibrated_logits_is_one():
    logits, target = _simulate(true_temperature=1.0)
    assert fit_temperature(logits, target) == pytest.approx(1.0, rel=0.05)


def test_temperature_below_one_when_the_model_is_underconfident():
    logits, target = _simulate(true_temperature=0.5)
    assert fit_temperature(logits, target) == pytest.approx(0.5, rel=0.05)


def test_temperature_ignores_uncertain_pixels():
    logits, target = _simulate(true_temperature=2.0, n=100_000)
    clean = fit_temperature(logits, target)
    # Contradictory labels on pixels flagged -1 must not move the fit.
    noisy_logits = np.r_[logits, np.full(50_000, 8.0)]
    noisy_target = np.r_[target, np.full(50_000, -1)]
    assert fit_temperature(noisy_logits, noisy_target) == pytest.approx(clean)


def test_temperature_needs_both_classes():
    with pytest.raises(ValueError):
        fit_temperature(np.array([0.1, 0.2]), np.array([0, 0]))


def test_temperature_scaling_keeps_the_ranking_and_lowers_the_ece():
    logits, target = _simulate(true_temperature=3.0)
    temperature = fit_temperature(logits, target)
    before = apply_temperature(logits, 1.0)
    after = apply_temperature(logits, temperature)
    assert np.array_equal(np.argsort(before, kind="stable"), np.argsort(after, kind="stable"))
    assert expected_calibration_error(after, target) < expected_calibration_error(before, target)
    assert brier_score(after, target) < brier_score(before, target)


def test_fit_on_counts_matches_the_array_fit():
    logits, target = _simulate(true_temperature=2.0, n=50_000)
    values, inverse = np.unique(logits, return_inverse=True)
    positive = np.bincount(inverse, weights=target, minlength=values.size)
    negative = np.bincount(inverse, weights=1 - target, minlength=values.size)
    assert fit_temperature_counts(values, positive, negative) == pytest.approx(
        fit_temperature(logits, target), rel=1e-4
    )


def test_ece_by_hand():
    # Bin of 0.1: 2 pixels, 0 fire -> gap 0.1. Bin of 0.9: 2 pixels, 1 fire -> gap 0.4.
    prob = np.array([0.1, 0.1, 0.9, 0.9])
    target = np.array([0, 0, 1, 0])
    assert expected_calibration_error(prob, target) == pytest.approx(0.5 * 0.1 + 0.5 * 0.4)


def test_ece_of_a_constant_overconfident_prediction():
    prob = np.full(1000, 0.9)
    target = np.r_[np.ones(100), np.zeros(900)]
    assert expected_calibration_error(prob, target) == pytest.approx(0.8)


def test_ece_of_calibrated_probabilities_is_small():
    logits, target = _simulate(true_temperature=1.0, n=400_000, seed=1)
    assert expected_calibration_error(apply_temperature(logits, 1.0), target) < 0.01


def test_ece_ignores_uncertain_pixels_and_keeps_probability_one_in_the_last_bin():
    prob = np.array([1.0, 1.0, 0.5])
    target = np.array([1, 1, -1])
    assert expected_calibration_error(prob, target) == pytest.approx(0.0)


def test_reliability_bins_report_counts_and_frequencies():
    bins = reliability_counts(
        np.array([0.05, 0.05, 0.95]), np.array([0.0, 1.0, 1.0]), np.array([1.0, 0.0, 0.0]), 10
    )
    assert bins.count[0] == 2 and bins.count[9] == 1
    assert bins.frequency[0] == pytest.approx(0.5) and bins.frequency[9] == pytest.approx(1.0)
    assert np.isnan(bins.frequency[5])
    assert ece_counts(
        np.array([0.05, 0.05, 0.95]), np.array([0.0, 1.0, 1.0]), np.array([1.0, 0.0, 0.0]), 10
    ) == pytest.approx(bins.ece)


def test_brier_score_by_hand():
    assert brier_score(np.array([0.1, 0.9]), np.array([0, 1])) == pytest.approx(0.01)
    assert brier_score(np.array([0.5, 0.5]), np.array([0, 1])) == pytest.approx(0.25)


def test_apply_temperature_rejects_non_positive_values():
    with pytest.raises(ValueError):
        apply_temperature(np.zeros(3), 0.0)


def test_rescaled_histogram_gives_the_same_ap_and_the_scaled_logits():
    rng = np.random.default_rng(3)
    logits = rng.normal(0, 3, size=(1, 60, 60))
    target = (rng.random((1, 60, 60)) < 1 / (1 + np.exp(-logits / 2))).astype(np.float32)
    hist = ScoreHistogram()
    hist.update(logits, target)
    scaled = rescale_histogram(hist, 2.0)
    assert scaled.positive.sum() == hist.positive.sum()
    assert scaled.negative.sum() == hist.negative.sum()
    assert scaled.average_precision() == pytest.approx(hist.average_precision(), abs=1e-3)
    direct = ScoreHistogram()
    direct.update(logits / 2.0, target)
    z_scaled, _, _ = histogram_logits(scaled)
    z_direct, _, _ = histogram_logits(direct)
    assert abs(z_scaled.mean() - z_direct.mean()) < 0.01


def test_affine_fit_recovers_a_constant_shift_that_a_temperature_cannot_remove():
    # Logits over-predict fire by a constant (like a loss with a large fire weight).
    rng = np.random.default_rng(4)
    logits = rng.normal(0.0, 3.0, 400_000)
    target = (rng.random(logits.size) < 1 / (1 + np.exp(-(logits / 1.5 - 4.0)))).astype(int)
    values, inverse = np.unique(np.round(logits, 3), return_inverse=True)
    positive = np.bincount(inverse, weights=target, minlength=values.size)
    negative = np.bincount(inverse, weights=1 - target, minlength=values.size)
    temperature, bias = fit_affine_counts(values, positive, negative)
    assert temperature == pytest.approx(1.5, rel=0.05)
    assert bias == pytest.approx(-4.0, abs=0.15)
    scale_only = apply_temperature(logits, fit_temperature(logits, target))
    shifted = apply_affine(logits, temperature, bias)
    assert expected_calibration_error(shifted, target) < 0.005
    assert expected_calibration_error(shifted, target) < expected_calibration_error(
        scale_only, target
    )
    assert brier_score(shifted, target) < brier_score(scale_only, target)


def test_affine_with_no_bias_is_the_temperature():
    z = np.array([-2.0, 0.0, 3.0])
    np.testing.assert_allclose(apply_affine(z, 2.0, 0.0), apply_temperature(z, 2.0))
