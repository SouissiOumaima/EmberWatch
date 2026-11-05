import csv

import numpy as np
import pytest

from emberwatch.forecasting.evaluate import (
    average_precision,
    best_f1_threshold,
    spread_metrics,
    write_rows,
)


def test_average_precision_by_hand():
    # Ranking: 0.9 (fire), 0.8 (no fire), 0.7 (fire), 0.1 (no fire)
    # Recall steps 0.5 at precision 1 and 0.5 at precision 2/3.
    scores = np.array([0.1, 0.7, 0.8, 0.9])
    labels = np.array([0, 1, 0, 1])
    assert average_precision(scores, labels) == pytest.approx(0.5 * 1 + 0.5 * 2 / 3)


def test_average_precision_of_binary_predictions():
    # Persistence-like scores: precision 0.5 and recall 0.5 at score 1, then base rate 0.4.
    scores = np.array([1, 1, 0, 0, 0, 0, 0, 0, 0, 0])
    labels = np.array([1, 0, 1, 1, 0, 0, 0, 0, 0, 1])
    assert average_precision(scores, labels) == pytest.approx(0.25 * 0.5 + 0.75 * 0.4)


def test_average_precision_matches_scikit_learn():
    sklearn_metrics = pytest.importorskip("sklearn.metrics")
    rng = np.random.default_rng(0)
    labels = rng.random(5000) < 0.05
    scores = np.round(rng.random(5000) + labels * 0.3, 2)  # rounding creates ties
    expected = sklearn_metrics.average_precision_score(labels, scores)
    assert average_precision(scores, labels) == pytest.approx(expected)


def test_average_precision_without_positives_is_nan():
    assert np.isnan(average_precision(np.array([0.3, 0.2]), np.array([0, 0])))


def test_spread_metrics_ignore_uncertain_labels():
    prob = np.array([[0.9, 0.9], [0.1, 0.9]])
    target = np.array([[1, 0], [0, -1]])
    m = spread_metrics(prob, target, threshold=0.5)
    # Valid pixels: (0.9, fire), (0.9, no fire), (0.1, no fire)
    assert (m["precision"], m["recall"]) == (pytest.approx(0.5), pytest.approx(1.0))
    assert m["f1"] == pytest.approx(2 / 3)
    assert m["n_pixels"] == 3 and m["fire_fraction"] == pytest.approx(1 / 3)


def test_spread_metrics_with_no_predicted_fire():
    m = spread_metrics(np.zeros((2, 2)), np.array([[1, 0], [0, 0]]))
    assert (m["precision"], m["recall"], m["f1"]) == (0.0, 0.0, 0.0)


def test_spread_metrics_shape_mismatch():
    with pytest.raises(ValueError):
        spread_metrics(np.zeros(3), np.zeros(4))


def test_best_f1_threshold():
    prob = np.array([0.95, 0.9, 0.6, 0.4, 0.2, 0.1, 0.8])
    target = np.array([1, 1, 1, 0, 0, 0, -1])  # the 0.8 pixel is uncertain
    threshold, f1 = best_f1_threshold(prob, target)
    assert threshold == pytest.approx(0.6) and f1 == pytest.approx(1.0)
    assert spread_metrics(prob, target, threshold)["f1"] == pytest.approx(1.0)


def test_write_rows(tmp_path):
    row = {"model": "persistence", "split": "test", "ap": 0.123456, "precision": 0.5,
           "recall": 0.25, "f1": 1 / 3, "threshold": 0.5, "n_pixels": 10,
           "fire_fraction": 0.1, "border": 1, "neighbourhood": 1}  # fmt: skip
    path = tmp_path / "reports" / "baselines.csv"
    write_rows([row], path)
    (read,) = csv.DictReader(open(path, encoding="utf-8"))
    assert read["model"] == "persistence" and read["ap"] == "0.1235"
